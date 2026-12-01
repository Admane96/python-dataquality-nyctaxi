# Test Cases Explained

This document describes every automated check of this project: **what** it checks, **how**, and **why** it matters.

**In numbers:** 114 automated checks (93 pytest tests + 21 dbt tests) on 1,369,765 real taxi trips;
30 data quality rules, 15 of which find real defects in the official data.

---

## 1. What "data quality testing" means here

Software tests check that code behaves as expected. **Data quality tests** check that *data* is fit for use: a
dashboard built on wrong data is wrong, however good the code. The project follows the six usual dimensions:

| Dimension | Question | Example in this project |
|---|---|---|
| Completeness | Is the data there? | Every trip has a pick-up time |
| Validity | Is each value allowed? | Payment type is between 1 and 6 |
| Consistency | Do values agree with each other? | Drop-off is not before pick-up; the total equals the sum of its parts |
| Uniqueness | Is anything counted twice? | No duplicated trip |
| Timeliness | Is it the expected period and volume? | The January file only contains January trips |
| Referential integrity | Do references point to something real? | Every zone id exists in the zone list |

**The data** – the official NYC Taxi & Limousine Commission trip records for January 2021: 1,369,765 trips and the
list of 265 taxi zones. It is real, public and imperfect, which is exactly what makes it interesting.

**The pipeline** – `dq/pipeline.py` downloads the files, verifies them and loads them **as they are** into DuckDB
(an analytical database that runs inside Python, no server needed). dbt then builds the clean layer:
- `staging.stg_trips` types and renames the columns, harmonises the two vendors, and gives each trip its
  **rejection reason** (or none);
- `marts.fct_trips` keeps the clean trips, `marts.quarantine_trips` the rejected ones with their reason;
- `marts.dim_zones` and `marts.daily_revenue_by_borough` serve the business report.

---

## 2. Source files (`tests/test_source_files.py`, 4 tests)

**Checksums of the two files** – the SHA-256 fingerprint of each file must match the one recorded in `dq/config.py`.
*Why:* if the provider replaces or corrupts a file, the tests stop instead of silently testing other data. It also
makes every run reproducible.

**The trip file has the columns of the data dictionary** – same 18 columns, same order. *Why:* a renamed or removed
column (schema drift) is one of the most common causes of broken pipelines.

**The columns have the expected types** – dates are timestamps, amounts are decimals.

## 3. Rules on the raw data (`tests/test_raw_data_rules.py`, 30 tests)

One pytest test per rule of `rules/raw_trips.yml` (26 rules) and `rules/raw_zones.yml` (4 rules). A rule looks like this:

```yaml
- id: DQ-K01
  name: Drop-off is not before pick-up
  dimension: consistency
  check: expression
  condition: tpep_dropoff_datetime >= tpep_pickup_datetime
  severity: critical
  max_failure_rate: 0.005
  finding: 5,642 trips (0.41 %) end before they start.
```

The engine (`dq/rules.py`) turns it into one SQL query that counts the rows breaking the rule, and the test passes
when the failure rate is within `max_failure_rate`. Seven kinds of checks exist: `not_null`, `accepted_values`,
`between`, `expression`, `unique`, `relationship` and `row_count_between`.

**Thresholds** – rules that must never be broken (keys, references, file volume, mandatory times and amounts) have a
0 % threshold. Rules that the source breaks by nature have a threshold equal to the observed baseline plus a
margin: the test documents the known level and fails if quality gets worse.

| Rule | Dimension | What it checks | Observed |
|---|---|---|---:|
| DQ-C01 | Completeness | Vendor filled in | 7.18 % missing |
| DQ-C02 | Completeness | Passenger count filled in | 7.18 % missing |
| DQ-C03 / C04 / C05 | Completeness | Times, zones and amounts filled in | 0 |
| DQ-C06 | Completeness | The missing fields always go together | 0 |
| DQ-V01 / V02 / V04 | Validity | Vendor, payment type, store-and-forward flag in their lists | 0 |
| DQ-V03 | Validity | Rate code in the dictionary | 36 trips |
| DQ-V05 | Validity | 1 to 6 passengers | 1.95 % |
| DQ-V06 | Validity | Distance between 0.01 and 100 miles | 1.46 % |
| DQ-V07 / V08 | Validity | Fare and total not negative | 0.49 % |
| DQ-V09 | Validity | Pick-up zone not "Unknown" | 1.49 % |
| DQ-K01 | Consistency | Drop-off not before pick-up | 0.41 % |
| DQ-K02 | Consistency | Trip shorter than 24 hours | 5 trips |
| DQ-K03 | Consistency | Total = sum of components | 0.11 % |
| DQ-K04 | Consistency | No tip recorded on cash trips | 33 trips |
| DQ-K05 | Consistency | Negative fare → total not positive | 106 trips |
| DQ-K06 | Consistency | Both vendors record the congestion surcharge the same way | 26.7 % |
| DQ-U01 | Uniqueness | No duplicated trip | 0 |
| DQ-T01 | Timeliness | Pick-up in January 2021 | 24 trips |
| DQ-T02 | Timeliness | 1 to 2 million trips in the file | OK |
| DQ-R01 / R02 | Referential integrity | Pick-up and drop-off zones exist | 0 |
| DQ-Z01 – Z04 | Zones list | Ids filled in and unique, known boroughs, 265 zones | 0 |

For every rule with failures, the report shows **example rows**, so an analyst can see the problem immediately.

## 4. The clean layer (`tests/test_clean_data.py`, 19 tests)

**Data contract (Pandera)** – the 1,219,810 clean trips are loaded into a pandas DataFrame and validated against
`dq/schemas.py`: type of each column, allowed values and ranges, unique 32-character trip id, drop-off after pick-up,
total equal to its components, and `strict=True` (an unexpected column fails). Zero tolerance: one bad row fails the test.

**Reconciliation source → target** (the core of ETL testing):
- raw trips = clean trips + quarantined trips (nothing lost, nothing duplicated);
- no trip is both clean and quarantined;
- raw revenue = clean revenue + quarantined revenue (money is never created or lost);
- the daily revenue report adds up to the clean trips, in trips and in dollars (the join with the zones loses nothing);
- the report covers the 31 days of January;
- vendor 1 no longer counts the congestion surcharge twice after cleaning.

**Quarantine** – for each of the 9 rejection reasons, every quarantined trip must really break that rule
(no false rejection), and each reason must still be used. Only known reasons may appear, and the quarantine rate
must stay below 15 % (today 10.9 %): above, the source has a new problem.

## 5. dbt tests (21, run by `dbt build`)

- **Generic tests** in `dbt/models/marts/schema.yml`: `unique` and `not_null` on keys, `accepted_values` on vendor,
  payment type, rate code and rejection reason, `relationships` from trips to zones.
- **Source tests**: zone ids not null and unique in the raw zone list.
- **Custom generic test** `unique_combination_of_columns` (one row per day and borough in the report), written in
  Jinja + SQL instead of adding an external package.
- **Singular tests** (`dbt/tests/*.sql`): no trip lost between raw and marts, revenue report reconciles with the
  trips, no clean trip breaks a business rule.

*Why both dbt and pytest?* dbt tests live next to the models and run at every build: they protect the
transformations. The pytest suite covers what dbt does not: the source files, thresholds on raw data, the data
contract, the reporting, and the mutation tests below.

## 6. Do the checks really work? (`tests/test_anomaly_injection.py`, 21 tests)

A check that never fails proves nothing. These tests apply **mutation testing** to data:

1. A sample of 2,000 real trips that break no rule is copied into an in-memory database
   (`test_sample_starts_clean` proves that every rule finds 0 rows in it).
2. One known defect is injected into a few rows: a missing vendor, an unknown payment type, 9 passengers, a 500-mile
   trip, a negative fare, a drop-off before the pick-up, a two-day trip, a total $10 too high, a tip on a cash trip,
   a trip from 2019, a zone that does not exist, duplicated trips… (13 defects).
3. The matching rule must find **exactly** the number of damaged rows: not zero (the check would be blind), not more
   (it would raise false alarms).

The same idea is applied to the **Pandera contract** (6 defects: negative fare, 8 passengers, total off by $5,
drop-off before pick-up, duplicated trip id, unexpected column).

A last test is a **guard**: every critical rule must have its injection test, so a new critical rule cannot be added
without proving it works.

## 7. Rule engine unit tests (`tests/test_rule_engine.py`, 19 tests)

Small hand-made tables of four rows check each of the seven checks, the threshold limits (25 % passes with a 25 %
threshold, fails with 24 %), the example rows, an empty table (no division by zero), the NULL handling of
expressions, and six kinds of broken YAML files that must be rejected with a clear message. They need no data and run
in CI before anything else.

---

## 8. Findings in the official data

| Finding | Trips | Rule |
|---|---:|---|
| Incomplete records: no vendor, passenger count, rate code, payment type or flag – always the same rows | 98,352 | DQ-C01, C06 |
| **Vendor 1 counts the congestion surcharge twice** (in `extra` and in `congestion_surcharge`) | 365,780 | DQ-K06 |
| 0 passengers (26,726) or 7–8 passengers (7) | 26,733 | DQ-V05 |
| Pick-up zone "Unknown" | 20,462 | DQ-V09 |
| Distance 0 or less (19,952) or over 100 miles (55) | 20,007 | DQ-V06 |
| Negative fare | 6,769 | DQ-V07 |
| Drop-off before pick-up | 5,642 | DQ-K01 |
| Total different from the sum of its components | 1,441 | DQ-K03 |
| Negative fare but positive total | 106 | DQ-K05 |
| Rate code 99, not in the data dictionary | 36 | DQ-V03 |
| Cash trips with a tip | 33 | DQ-K04 |
| Pick-up outside January 2021 (oldest: 31 December 2008) | 24 | DQ-T01 |
| Trips longer than 24 hours | 5 | DQ-K02 |

**The most instructive one – the congestion surcharge.** The first version of the rule "total = sum of components"
failed for 367,221 trips (27 %). Grouping the gaps showed almost all of them were exactly −$2.50, and all from
vendor 1. Vendor 1 puts the New York congestion surcharge both in the `extra` column and in the
`congestion_surcharge` column, while vendor 2 puts it only in the second. The total is right; the columns overlap.
Anyone summing the columns to compute revenue would overstate it by $2.50 on 365,780 trips (about $914,000).
→ DQ-K06 documents the difference, DQ-K03 takes it into account, and dbt removes the double count in the clean layer.

---

## 9. Test reports

Published on GitHub Pages after every run on `main`:

- **Data quality scorecard** (`dq_report.html`) – for non-technical readers: rules passed, findings in plain words,
  every rule by dimension with failing rows, rate, threshold and example rows, quarantine breakdown with the amounts,
  dbt results. Generated from the test results by `dq/report.py` with a Jinja2 template.
- **pytest-html** (`pytest_report.html`) – every test with its duration and, when it fails, the message.
- **dbt documentation** (`dbt-docs/`) – every model and test, the SQL, and the **lineage graph** from raw tables to marts.
- **JUnit XML** and **dq_results.json** – machine-readable results.
- **Run summary** – a Markdown table of all rules shown directly on the GitHub Actions run page.

---

## 10. Problems met and how they were solved

**The official download site was unreachable from the development sandbox.** → The project uses the copy of the
TLC files kept on GitHub by DataTalksClub (widely used in data engineering courses), and fixes the exact files with
SHA-256 checksums, so the source cannot change silently.

**A rule reported 58,000 defects instead of 33 (three-valued SQL logic).** The rule "no tip on cash trips" was written
`NOT (payment_type = 2 AND tip_amount > 0)`. When the payment type is empty, `payment_type = 2` is not FALSE but
NULL, so the whole expression is NULL, which the engine counts as a failure: the 57,949 trips with no payment type and
a tip were reported as cash trips with a tip. → `NOT COALESCE(..., FALSE)`, a comment in the YAML, and a unit test
(`test_expression_treats_null_as_a_failure`) that pins the engine's behaviour.

**27 % of the totals did not add up.** Investigated by grouping the gaps (always −$2.50) and splitting by vendor: the
congestion surcharge double count of vendor 1 (section 8). → A finding, not a test to loosen: the rule became
vendor-aware, a separate rule tracks the difference, and the clean layer harmonises it.

**Choosing thresholds for real data.** Zero tolerance on raw data would make 15 tests red forever, and red tests that
everybody ignores are worse than no test. → Two levels: 0 % for what must never happen, observed baseline + margin
for known defects of the source, and zero tolerance again after cleaning (Pandera, dbt).

**Proving the checks are not blind.** All 30 rules passing could also mean the rules check nothing. → The anomaly
injection suite: each defect injected into clean data must be found exactly.

**The published scorecard said "0 / 21 dbt tests passed" on a green build.** In CI, `dbt docs generate` runs after
`dbt build`, and every dbt command rewrites `target/run_results.json`: the report was reading the results of the
documentation step, where tests are only compiled ("success"), never "pass". Locally the order was different, so the
bug only appeared online. → The build results are copied to `reports/dbt_build_results.json` right after `dbt build`,
and the report ignores a results file written by any other dbt command. Lesson: a report is a deliverable too, and
its numbers must be checked like any other output.

**Example rows could not be shown for some values.** DuckDB returns some numbers as `Decimal`, which JSON cannot
store. → Converted to float for the report (caught by a unit test).

---

## 11. CI/CD

The GitHub Actions workflow (`.github/workflows/data-quality.yml`) runs on every push to `main`, on pull requests,
every weekday morning and on demand. Changes to documentation only (`*.md`, `docs/`) do not start it.

1. **Lint + unit tests** – Ruff checks the code and its formatting, then the rule engine unit tests run (no data).
2. **Pipeline + data quality tests** – the source files are downloaded (cached between runs) and verified, loaded into
   DuckDB, `dbt build` runs the models and the dbt tests, the dbt docs are generated, pytest runs every check, and the
   rules are summarised on the run page.
3. **Publish reports** – the scorecard, the pytest report and the dbt docs are published on GitHub Pages, even when a
   check fails, so the failure can be analysed.
