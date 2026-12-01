"""Builds reports/dq_report.html: a one-page data quality scorecard for people who do not read test logs."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import duckdb
from jinja2 import Environment, FileSystemLoader, select_autoescape

from dq.config import DBT_DIR, REPORTS_DIR, TEMPLATES_DIR, WAREHOUSE
from dq.rules import DIMENSIONS


def _quarantine_breakdown() -> tuple[list[dict], dict]:
    if not Path(WAREHOUSE).exists():
        return [], {}
    with duckdb.connect(str(WAREHOUSE), read_only=True) as con:
        try:
            rows = con.execute(
                "SELECT rejection_reason, COUNT(*) AS trips, ROUND(SUM(total_amount), 2) AS amount "
                "FROM marts.quarantine_trips GROUP BY 1 ORDER BY 2 DESC"
            ).fetchall()
            raw, clean = con.execute(
                "SELECT (SELECT COUNT(*) FROM raw.yellow_trips), (SELECT COUNT(*) FROM marts.fct_trips)"
            ).fetchone()
        except duckdb.CatalogException:
            return [], {}
    breakdown = [{"reason": r.replace("_", " "), "trips": t, "amount": a} for r, t, a in rows]
    return breakdown, {"raw": raw, "clean": clean, "rejected": raw - clean}


def _dbt_results() -> dict:
    """Results of the last `dbt build`.

    Careful: every dbt command rewrites target/run_results.json. After `dbt docs generate`,
    the file only says that the tests were compiled ("success"), not that they passed.
    So the build results are copied to reports/dbt_build_results.json right after `dbt build`,
    and a run_results.json written by another command is ignored.
    """
    for path in (REPORTS_DIR / "dbt_build_results.json", DBT_DIR / "target" / "run_results.json"):
        if path.exists():
            content = json.loads(path.read_text(encoding="utf-8"))
            if content.get("args", {}).get("which") == "build":
                break
    else:
        return {}
    results = content["results"]
    tests = [r for r in results if r["unique_id"].startswith("test.")]
    models = [r for r in results if r["unique_id"].startswith("model.")]
    return {
        "tests": len(tests),
        "tests_passed": sum(r["status"] == "pass" for r in tests),
        "models": len(models),
        "models_ok": sum(r["status"] == "success" for r in models),
        "failed": [r["unique_id"].split(".")[2] for r in tests if r["status"] != "pass"],
    }


def build_report(results: list[dict], output: Path | None = None) -> Path:
    output = output or REPORTS_DIR / "dq_report.html"
    by_dimension: dict[str, list[dict]] = defaultdict(list)
    for result in results:
        by_dimension[result["dimension"]].append(result)

    dimensions = []
    for name in DIMENSIONS:
        rules = by_dimension.get(name, [])
        if not rules:
            continue
        clean_share = (
            1 - max(r["failure_rate"] for r in rules if r["check"] != "row_count_between")
            if any(r["check"] != "row_count_between" for r in rules)
            else 1.0
        )
        dimensions.append(
            {
                "name": name,
                "rules": rules,
                "passed": sum(r["passed"] for r in rules),
                "worst_clean_share": clean_share,
            }
        )

    breakdown, totals = _quarantine_breakdown()
    env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["html"]))
    html = env.get_template("dq_report.html.j2").render(
        generated_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        total_rules=len(results),
        passed_rules=sum(r["passed"] for r in results),
        rules_with_findings=sum(1 for r in results if r["failures"] > 0),
        dimensions=dimensions,
        findings=[r for r in results if r["failures"] > 0 and r["finding"]],
        breakdown=breakdown,
        totals=totals,
        dbt=_dbt_results(),
    )
    output.parent.mkdir(exist_ok=True)
    output.write_text(html, encoding="utf-8")
    return output
