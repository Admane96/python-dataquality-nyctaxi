"""Unit tests of the rule engine itself, on tiny hand-made tables (no real data needed)."""

import duckdb
import pytest

from dq.rules import Rule, RuleDefinitionError, evaluate, load_rules


@pytest.fixture
def con():
    con = duckdb.connect()
    con.execute(
        """
        CREATE TABLE trips AS SELECT * FROM (VALUES
            (1, 'Y', 10.0, 1),
            (2, 'N', -5.0, 1),
            (3, NULL, 20.0, 2),
            (3, 'X', 30.0, 9)
        ) AS t(id, flag, fare, zone)
        """
    )
    con.execute("CREATE TABLE zones AS SELECT * FROM (VALUES (1), (2)) AS z(zone_id)")
    yield con
    con.close()


def rule(check, max_failure_rate=0.0, **params):
    return Rule(
        id="T-01",
        name="test rule",
        dimension="validity",
        check=check,
        table="trips",
        max_failure_rate=max_failure_rate,
        params=params,
    )


@pytest.mark.parametrize(
    ("check", "params", "expected_failures"),
    [
        ("not_null", {"column": "flag"}, 1),
        ("accepted_values", {"column": "flag", "values": ["Y", "N"]}, 1),  # NULL is left to not_null
        ("between", {"column": "fare", "min": 0, "max": 25}, 2),
        ("expression", {"condition": "fare >= 0"}, 1),
        ("unique", {"columns": ["id"]}, 1),
        ("relationship", {"column": "zone", "to_table": "zones", "to_column": "zone_id"}, 1),
        ("row_count_between", {"min": 1, "max": 3}, 1),
    ],
)
def test_each_check_counts_the_rows_that_break_it(con, check, params, expected_failures):
    assert evaluate(con, rule(check, **params)).failures == expected_failures


def test_expression_treats_null_as_a_failure(con):
    """Three-valued logic: 'flag = Y' is NULL (not FALSE) when flag is empty. NULL must count as broken."""
    result = evaluate(con, rule("expression", condition="flag IN ('Y', 'N', 'X')"))
    assert result.failures == 1


def test_rule_passes_when_failure_rate_is_within_threshold(con):
    result = evaluate(con, rule("expression", max_failure_rate=0.25, condition="fare >= 0"))
    assert result.failure_rate == 0.25
    assert result.passed


def test_rule_fails_just_above_threshold(con):
    result = evaluate(con, rule("expression", max_failure_rate=0.24, condition="fare >= 0"))
    assert not result.passed


def test_failing_rows_are_sampled_for_the_report(con):
    result = evaluate(con, rule("expression", condition="fare >= 0"))
    assert result.sample == [{"id": 2, "flag": "N", "fare": -5.0, "zone": 1}]


def test_empty_table_does_not_divide_by_zero(con):
    con.execute("CREATE TABLE empty AS SELECT * FROM trips WHERE false")
    empty_rule = Rule(
        id="T-02", name="empty", dimension="validity", check="not_null", table="empty", params={"column": "flag"}
    )
    result = evaluate(con, empty_rule)
    assert result.failure_rate == 0.0


@pytest.mark.parametrize(
    ("yaml_rule", "error"),
    [
        ("- {id: X1, name: n, dimension: validity, check: guess, column: a}", "unknown check"),
        ("- {id: X1, name: n, dimension: validity, check: between, column: a}", "needs"),
        ("- {id: X1, name: n, dimension: beauty, check: not_null, column: a}", "unknown dimension"),
        ("- {id: X1, name: n, dimension: validity, check: not_null, column: a, severity: huge}", "unknown severity"),
        ("- {id: X1, dimension: validity, check: not_null, column: a}", "lacks"),
        (
            "- {id: X1, name: n, dimension: validity, check: not_null, column: a}\n"
            "  - {id: X1, name: m, dimension: validity, check: not_null, column: b}",
            "duplicated",
        ),
    ],
    ids=[
        "unknown check",
        "missing parameter",
        "unknown dimension",
        "unknown severity",
        "missing name",
        "duplicated id",
    ],
)
def test_invalid_rule_files_are_rejected_with_a_clear_message(tmp_path, yaml_rule, error):
    path = tmp_path / "rules.yml"
    path.write_text(f"table: trips\nrules:\n  {yaml_rule}\n", encoding="utf-8")
    with pytest.raises(RuleDefinitionError, match=error):
        load_rules(path)


def test_table_can_be_overridden_to_reuse_rules(tmp_path):
    path = tmp_path / "rules.yml"
    path.write_text(
        "table: trips\nrules:\n  - {id: X1, name: n, dimension: validity, check: not_null, column: a}\n",
        encoding="utf-8",
    )
    assert load_rules(path, table="other")[0].table == "other"
