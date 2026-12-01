"""A small data quality rule engine.

Rules are written in YAML (rules/*.yml), so a data analyst can add or tune a rule without touching
Python. Each rule is turned into one SQL query run by DuckDB, which counts the rows that break it.
A rule passes when its failure rate is not above its threshold (max_failure_rate).

Supported checks:
    not_null           column must be filled in
    accepted_values    column must be one of `values` (empty values are left to not_null)
    between            column must be within [min, max] (empty values are left to not_null)
    expression         `condition` (SQL) must be true for every row
    unique             the combination of `columns` must not repeat
    relationship       column must exist in `to_table`.`to_column` (referential integrity)
    row_count_between  the table must have between `min` and `max` rows
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import yaml

DIMENSIONS = (
    "completeness",
    "validity",
    "consistency",
    "uniqueness",
    "timeliness",
    "referential integrity",
)
SEVERITIES = ("critical", "major", "minor")


class RuleDefinitionError(ValueError):
    """A rule in a YAML file is incomplete or uses an unknown check."""


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    dimension: str
    check: str
    table: str
    severity: str = "major"
    max_failure_rate: float = 0.0
    params: dict[str, Any] = field(default_factory=dict)
    finding: str | None = None

    def violation_condition(self) -> str:
        """SQL condition that is TRUE for a row breaking the rule (row-level checks only)."""
        p = self.params
        if self.check == "not_null":
            return f"{p['column']} IS NULL"
        if self.check == "accepted_values":
            values = ", ".join(_sql_literal(v) for v in p["values"])
            return f"{p['column']} IS NOT NULL AND {p['column']} NOT IN ({values})"
        if self.check == "between":
            return f"{p['column']} IS NOT NULL AND NOT ({p['column']} BETWEEN {p['min']} AND {p['max']})"
        if self.check == "expression":
            return f"NOT COALESCE(({p['condition']}), FALSE)"
        raise RuleDefinitionError(f"{self.id}: check '{self.check}' has no row-level condition")

    def count_sql(self) -> str:
        """SQL returning (failures, total) for this rule."""
        p = self.params
        if self.check in ("not_null", "accepted_values", "between", "expression"):
            return f"SELECT COUNT(*) FILTER (WHERE {self.violation_condition()}), COUNT(*) FROM {self.table}"
        if self.check == "unique":
            columns = ", ".join(p["columns"])
            return (
                f"SELECT COALESCE(SUM(n - 1), 0), (SELECT COUNT(*) FROM {self.table}) "
                f"FROM (SELECT COUNT(*) AS n FROM {self.table} GROUP BY {columns} HAVING COUNT(*) > 1)"
            )
        if self.check == "relationship":
            return (
                f"SELECT COUNT(*) FILTER (WHERE child.{p['column']} IS NOT NULL AND parent.{p['to_column']} IS NULL), "
                f"COUNT(*) FROM {self.table} AS child "
                f"LEFT JOIN (SELECT DISTINCT {p['to_column']} FROM {p['to_table']}) AS parent "
                f"ON child.{p['column']} = parent.{p['to_column']}"
            )
        if self.check == "row_count_between":
            return f"SELECT CASE WHEN COUNT(*) BETWEEN {p['min']} AND {p['max']} THEN 0 ELSE 1 END, 1 FROM {self.table}"
        raise RuleDefinitionError(f"{self.id}: unknown check '{self.check}'")

    def sample_sql(self, limit: int = 5) -> str | None:
        """SQL returning a few failing rows, to show in the report (row-level checks only)."""
        if self.check in ("not_null", "accepted_values", "between", "expression"):
            return f"SELECT * FROM {self.table} WHERE {self.violation_condition()} LIMIT {limit}"
        return None


@dataclass
class RuleResult:
    rule: Rule
    failures: int
    total: int
    sample: list[dict[str, Any]] = field(default_factory=list)

    @property
    def failure_rate(self) -> float:
        return self.failures / self.total if self.total else 0.0

    @property
    def passed(self) -> bool:
        return self.failure_rate <= self.rule.max_failure_rate

    def message(self) -> str:
        return (
            f"{self.rule.id} {self.rule.name}: {self.failures:,} of {self.total:,} rows "
            f"({self.failure_rate:.3%}) break the rule, threshold {self.rule.max_failure_rate:.3%}"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.rule.id,
            "name": self.rule.name,
            "dimension": self.rule.dimension,
            "severity": self.rule.severity,
            "table": self.rule.table,
            "check": self.rule.check,
            "failures": self.failures,
            "total": self.total,
            "failure_rate": self.failure_rate,
            "max_failure_rate": self.rule.max_failure_rate,
            "passed": self.passed,
            "finding": self.rule.finding,
            "sample": self.sample,
        }


_RULE_KEYS = {"id", "name", "dimension", "check", "severity", "max_failure_rate", "finding"}
_REQUIRED_PARAMS = {
    "not_null": {"column"},
    "accepted_values": {"column", "values"},
    "between": {"column", "min", "max"},
    "expression": {"condition"},
    "unique": {"columns"},
    "relationship": {"column", "to_table", "to_column"},
    "row_count_between": {"min", "max"},
}


def load_rules(path: Path, table: str | None = None) -> list[Rule]:
    """Read a YAML rule file. `table` can replace the file's table (same rules, other table)."""
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    target = table or document["table"]
    rules = []
    for entry in document["rules"]:
        missing = {"id", "name", "dimension", "check"} - entry.keys()
        if missing:
            raise RuleDefinitionError(f"{path.name}: rule {entry.get('id', '?')} lacks {sorted(missing)}")
        check = entry["check"]
        if check not in _REQUIRED_PARAMS:
            raise RuleDefinitionError(f"{entry['id']}: unknown check '{check}'")
        params = {k: v for k, v in entry.items() if k not in _RULE_KEYS}
        lacking = _REQUIRED_PARAMS[check] - params.keys()
        if lacking:
            raise RuleDefinitionError(f"{entry['id']}: check '{check}' needs {sorted(lacking)}")
        if entry["dimension"] not in DIMENSIONS:
            raise RuleDefinitionError(f"{entry['id']}: unknown dimension '{entry['dimension']}'")
        severity = entry.get("severity", "major")
        if severity not in SEVERITIES:
            raise RuleDefinitionError(f"{entry['id']}: unknown severity '{severity}'")
        rules.append(
            Rule(
                id=entry["id"],
                name=entry["name"],
                dimension=entry["dimension"],
                check=check,
                table=target,
                severity=severity,
                max_failure_rate=float(entry.get("max_failure_rate", 0.0)),
                params=params,
                finding=entry.get("finding"),
            )
        )
    ids = [r.id for r in rules]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise RuleDefinitionError(f"{path.name}: duplicated rule ids {sorted(duplicates)}")
    return rules


def evaluate(con: duckdb.DuckDBPyConnection, rule: Rule, with_sample: bool = True) -> RuleResult:
    failures, total = con.execute(rule.count_sql()).fetchone()
    sample: list[dict[str, Any]] = []
    sample_sql = rule.sample_sql()
    if with_sample and failures and sample_sql:
        cursor = con.execute(sample_sql)
        columns = [d[0] for d in cursor.description]
        sample = [dict(zip(columns, map(_jsonable, row), strict=True)) for row in cursor.fetchall()]
    return RuleResult(rule=rule, failures=int(failures), total=int(total), sample=sample)


def _sql_literal(value: Any) -> str:
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    return str(value)


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, str, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    return str(value)  # timestamps and other types: readable text in the report
