"""Shared fixtures, and the data quality report written at the end of every test run."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from dq.config import REPORTS_DIR, WAREHOUSE
from dq.report import build_report

# Rule results collected while the tests run, turned into reports/dq_report.html at the end.
RESULTS: list[dict] = []


@pytest.fixture(scope="session")
def warehouse() -> duckdb.DuckDBPyConnection:
    """Read-only connection to the warehouse built by `python -m dq.pipeline` and `dbt build`."""
    if not Path(WAREHOUSE).exists():
        pytest.exit(
            "No warehouse found: run `python -m dq.pipeline` then `dbt build --project-dir dbt "
            "--profiles-dir dbt` first.",
            returncode=4,
        )
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    yield con
    con.close()


@pytest.fixture(scope="session")
def scalar(warehouse):
    """Run a query that returns one value."""

    def run(sql: str, *params):
        return warehouse.execute(sql, list(params)).fetchone()[0]

    return run


def record(result_dict: dict) -> None:
    RESULTS.append(result_dict)


def pytest_sessionfinish(session, exitstatus):
    if not RESULTS:
        return
    REPORTS_DIR.mkdir(exist_ok=True)
    results_file = REPORTS_DIR / "dq_results.json"
    results_file.write_text(json.dumps(RESULTS, indent=2, default=str), encoding="utf-8")
    report = build_report(RESULTS)
    print(f"\nData quality report: {report}")
