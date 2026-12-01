# NYC Taxi – Data Quality Testing with Python, DuckDB, dbt and Pandera

[![Data Quality](../../actions/workflows/data-quality.yml/badge.svg)](../../actions/workflows/data-quality.yml)

Automated **data quality testing** of a real public dataset: **1.37 million New York yellow taxi trips**
(NYC TLC open data, January 2021). The data goes through a small ELT pipeline (DuckDB + dbt), and every layer is tested:
the raw files, the raw tables, the cleaning, the clean data contract and the business report.
**15 of the rules find real defects in the official data.**

> Portfolio project by **Amine Admane** – QA / Test Automation.
> Live reports: [amineadmane.fr/python-dataquality-nyctaxi](http://amineadmane.fr/python-dataquality-nyctaxi/)

---

## What this project demonstrates

| Skill | Where to look |
|---|---|
| **Data quality dimensions** | 30 rules on completeness, validity, consistency, uniqueness, timeliness and referential integrity |
| **Rules as configuration** | [`rules/*.yml`](rules/raw_trips.yml): rules written in YAML with a threshold and a severity, no code needed to add one |
| **Rule engine in Python** | [`dq/rules.py`](dq/rules.py): each YAML rule becomes one SQL query run by DuckDB |
| **SQL** | Aggregations with `FILTER`, `GROUP BY`/`HAVING`, `LEFT JOIN` anti-joins, `CASE`, window-free deduplication, three-valued logic handled with `COALESCE` |
| **dbt** | Staging and mart models, 21 dbt tests (generic, singular, a custom generic test), documentation and lineage graph |
| **Data contract** | [`dq/schemas.py`](dq/schemas.py): Pandera schema of the clean table, zero tolerance, strict columns |
| **Reconciliation (ETL testing)** | Raw = clean + quarantine, money never created or lost, report totals = detailed data |
| **Quarantine pattern** | Rejected rows are kept with their reason instead of being silently deleted |
| **Mutation testing for data** | 19 tests inject a known defect into clean data and prove the right check catches it |
| **Source integrity** | SHA-256 checksums of the files and a schema drift check against the data dictionary |
| **Reporting** | A one-page data quality scorecard, a pytest-html report, dbt docs, a summary on the CI run page |
| **CI/CD** | [GitHub Actions](.github/workflows/data-quality.yml): lint, unit tests, pipeline, dbt, tests, reports on GitHub Pages |
| **Documentation** | [`docs/TEST_CASES_EXPLAINED.md`](docs/TEST_CASES_EXPLAINED.md) – every test explained, findings, problems solved |

## The pipeline and where it is tested

```
NYC TLC files (GitHub mirror)
   │  checksum + column contract ............................ test_source_files.py (4)
   ▼
raw.yellow_trips / raw.taxi_zones   (DuckDB, loaded as is)
   │  30 YAML rules with thresholds .......................... test_raw_data_rules.py (30)
   ▼
dbt: staging.stg_trips  ── typed, renamed, vendors harmonised, rejection reason
   ├──► marts.fct_trips          clean trips ....... Pandera contract + 21 dbt tests
   ├──► marts.quarantine_trips   rejected trips + reason
   ├──► marts.dim_zones
   └──► marts.daily_revenue_by_borough  ............. reconciliation tests (test_clean_data.py, 19)

Do the checks really work?  defects injected into clean data .. test_anomaly_injection.py (21)
Does the rule engine work?  tiny hand-made tables ............. test_rule_engine.py (19)
```

**114 automated checks**: 93 pytest tests and 21 dbt tests.

## Findings in the official data

The rules run on the data as published. Some are broken by the source itself; their threshold is the observed
baseline plus a margin, so the build fails if the quality gets worse. The main findings:

| Finding | Trips |
|---|---:|
| Records with no vendor, passenger count, rate code and payment type (always together) | 98,352 (7.2 %) |
| Vendor 1 counts the $2.50 congestion surcharge twice (in `extra` and in `congestion_surcharge`) | 365,780 |
| Trips with 0 passengers, or 7 to 8 | 26,733 (2.0 %) |
| Pick-up zone "Unknown" (264 / 265) | 20,462 (1.5 %) |
| Distance of 0 or less, or more than 100 miles | 20,007 (1.5 %) |
| Negative fare (refunds or cancellations) | 6,769 (0.5 %) |
| Drop-off before pick-up | 5,642 (0.4 %) |
| Total that does not match its components | 1,441 (0.1 %) |
| Negative fare with a positive total | 106 |
| Rate code 99, not in the data dictionary | 36 |
| Cash trips with a tip (cash tips are not recorded, per the dictionary) | 33 |
| Pick-up outside January 2021 (from 31 December 2008) | 24 |
| Trips longer than 24 hours | 5 |

After cleaning, **1,219,810 trips** pass every check and **149,955** are kept in quarantine with their reason.

## Project structure

```
dq/                      Python package
├── pipeline.py          Extract (download + checksum) and load the raw tables
├── rules.py             Rule engine: YAML rule -> SQL -> result
├── schemas.py           Pandera data contract of the clean trips
├── report.py            HTML data quality scorecard
└── summary.py           Markdown summary for the CI run page
rules/                   Data quality rules (YAML)
dbt/                     dbt project: models, schema tests, singular tests, custom generic test
tests/                   pytest suites
templates/               Report template (Jinja2)
```

## Run it locally

Requirements: Python 3.11+.

```bash
pip install -r requirements.txt
python -m dq.pipeline                                # download, check and load (about 10 s)
dbt build --project-dir dbt --profiles-dir dbt       # models + dbt tests
pytest --html=reports/pytest_report.html --self-contained-html
# open reports/dq_report.html (scorecard) and reports/pytest_report.html
dbt docs generate --static --project-dir dbt --profiles-dir dbt   # dbt/target/static_index.html
ruff check . && ruff format --check .
```

## Design decisions

- **Thresholds instead of zero tolerance on raw data.** Real sources are never perfect. A rule that always fails is
  ignored; a threshold set on the known baseline turns the rule into an alarm that rings when quality degrades.
  Rules that must never be broken (keys, references, volume) keep a 0 % threshold.
- **Zero tolerance after cleaning.** The clean table is a contract for its users: Pandera and dbt allow no defect at all.
- **Rules in YAML.** The people who know the data are not always developers. A rule is six lines, reviewed like code.
- **Quarantine, not deletion.** Rejected trips stay available with their reason, so nothing disappears silently and the
  totals can be reconciled to the cent.
- **Checks that are tested themselves.** A rule that never fails proves nothing. Injecting known defects into clean data
  shows that each rule finds exactly the damaged rows.
- **Fixed, verified input.** The checksums guarantee the tests always run on the same files, so a result change always
  comes from the code, never from the data moving underneath.
