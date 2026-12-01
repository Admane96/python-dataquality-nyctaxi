"""Prints the rule results as a Markdown table (shown on the GitHub Actions run page).

Run:  python -m dq.summary >> "$GITHUB_STEP_SUMMARY"
"""

import json

from dq.config import REPORTS_DIR


def main() -> None:
    path = REPORTS_DIR / "dq_results.json"
    if not path.exists():
        print("No data quality results found.")
        return
    results = json.loads(path.read_text(encoding="utf-8"))
    passed = sum(r["passed"] for r in results)
    print(f"## Data quality: {passed} / {len(results)} rules within threshold\n")
    print("| Rule | Dimension | Rows failing | Rate | Threshold | Status |")
    print("|---|---|---:|---:|---:|---|")
    for r in results:
        status = "✅" if r["passed"] else "❌"
        print(
            f"| {r['id']} {r['name']} | {r['dimension']} | {r['failures']:,} | "
            f"{r['failure_rate']:.3%} | {r['max_failure_rate']:.3%} | {status} |"
        )


if __name__ == "__main__":
    main()
