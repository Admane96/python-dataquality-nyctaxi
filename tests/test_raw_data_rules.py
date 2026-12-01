"""One test per YAML rule (rules/*.yml) on the raw data, as received from the NYC TLC."""

import pytest
from conftest import record

from dq.config import RULES_DIR
from dq.rules import evaluate, load_rules

RULES = load_rules(RULES_DIR / "raw_trips.yml") + load_rules(RULES_DIR / "raw_zones.yml")


@pytest.mark.parametrize("rule", RULES, ids=[f"{r.id} {r.name}" for r in RULES])
def test_raw_data_rule(warehouse, rule):
    result = evaluate(warehouse, rule)
    record(result.as_dict())
    assert result.passed, result.message()
