"""SQL parsing, normalisation and divergence logic (unit tests)."""
import pytest
from backend import sqlexpr as sx
from backend.divergence import analyze, compare

COLS = {"order_amount", "refund_amount", "order_id", "order_status", "order_date", "customer_id", "user_id"}

def types(local, canon, lf=None, cf=None, lw=None, cw=None):
    l = analyze("orders", local, lf, lw); c = analyze("orders", canon, cf, cw)
    return sorted(d["type"] for d in compare("orders", l, c))

REV = "SUM(order_amount) - SUM(refund_amount)"

def test_equivalent_forms_have_no_differences():
    assert types("-SUM(refund_amount) + SUM(order_amount)", REV) == []
    assert types("COALESCE(SUM(o.order_amount),0) - COALESCE(SUM(refund_amount),0)", REV) == []
    assert types(REV, REV, "order_status != 'cancelled'", "NOT (order_status = 'cancelled')") == []

def test_scenario1_refund_exclusion():
    assert types("SUM(order_amount)", REV) == ["refund_handling"]

def test_scenario2_window():
    l = analyze("activity", "COUNT(DISTINCT user_id)", None, 7); c = analyze("activity", "COUNT(DISTINCT user_id)", None, 30)
    assert [d["type"] for d in compare("activity", l, c)] == ["time_window"]

def test_scenario3_count_vs_distinct():
    assert types("COUNT(order_id)", "COUNT(DISTINCT order_id)") == ["distinct_count"]

def test_scenario4_date_filter():
    assert types(REV, REV, "order_status <> 'cancelled' AND order_date >= '2026-01-01'", "order_status <> 'cancelled'") == ["date_filter"]

def test_scenario5_aggregation_method():
    t = types("AVG(order_amount)", "SUM(order_amount) / COUNT(DISTINCT order_id)")
    assert "aggregation_function" in t

def test_filter_value_and_missing_filter():
    assert types(REV, REV, "order_status = 'completed'", "order_status <> 'cancelled'") == ["filter_value"]
    assert types(REV, REV, None, "order_status <> 'cancelled'") == ["missing_filter"]

def test_rounding_flagged_separately():
    assert types("ROUND(%s, 2)" % REV, REV) == ["rounding"]

def test_formula_structure():
    assert types("SUM(order_amount) + SUM(refund_amount)", REV) == ["formula_structure"]

@pytest.mark.parametrize("bad", ["SUM(order_amount", "SUM(order_amount); DROP TABLE x", "foo(order_id)", "SUM(nope)",
                                 "order_amount + 1", "SUM(SUM(order_amount))", "", "SUM(order_amount) -- x", "(SELECT 1)"])
def test_malformed_or_unsafe_sql_rejected(bad):
    with pytest.raises(sx.SQLParseError):
        sx.validate_expression(bad, COLS)

def test_filter_rejects_aggregates():
    with pytest.raises(sx.SQLParseError):
        sx.validate_filter("SUM(order_amount) > 1", COLS)
