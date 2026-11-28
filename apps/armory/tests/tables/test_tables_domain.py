"""Tests for the table tools' domain logic, over a small sales table."""

from __future__ import annotations

import pytest

from src.capabilities.tables import domain
from src.capabilities.tables.contract import Condition, Measure
from src.capabilities.tables.utils.table_loader import load_table
from src.capabilities.tables.utils.tables import TableRegistry

CSV = (
    b"region,product,units,price,sold\n"
    b"EU,A,10,2.5,2026-01-01\n"
    b"EU,B,5,4,2026-01-02\n"
    b"US,A,20,2.5,2026-01-03\n"
    b"US,B,,4,2026-01-04\n"
    b"APAC,A,7,2.5,2026-02-01\n"
)


@pytest.fixture
def registry() -> TableRegistry:
    return TableRegistry()


@pytest.fixture
def table_id(registry) -> str:
    return registry.add("alice", "sales.csv", load_table("sales.csv", CSV), len(CSV)).id


def cond(column, op, value=None) -> Condition:
    return Condition(column=column, op=op, value=value)


def test_list_tables_shows_only_the_callers_tables(registry, table_id):
    registry.add("bob", "other.csv", load_table("other.csv", CSV), 1)

    result = domain.TableDesk(registry, "alice").list_tables()

    assert [(t.table_id, t.filename, t.rows, t.columns) for t in result.tables] == [(table_id, "sales.csv", 5, 5)]
    assert result.tables[0].minutes_left in (29, 30)
    assert domain.TableDesk(registry, "nobody").list_tables().tables == []


def test_describe_summarises_each_column(registry, table_id):
    result = domain.TableDesk(registry, "alice").describe(table_id)

    by_name = {c.name: c for c in result.columns}
    assert result.rows == 5 and result.sheet is None
    assert by_name["units"].kind == "number" and by_name["units"].nulls == 1 and by_name["units"].non_null == 4
    assert (by_name["units"].min, by_name["units"].max, by_name["units"].mean) == (5, 20, 10.5)
    assert by_name["sold"].kind == "date" and by_name["sold"].min == "2026-01-01" and by_name["sold"].max == "2026-02-01"
    assert by_name["region"].distinct == 3 and by_name["region"].top_values[0] == "EU (2)"


def test_head_returns_the_first_rows_capped(registry, table_id):
    result = domain.TableDesk(registry, "alice").head(table_id, limit=2)

    assert result.columns == ["region", "product", "units", "price", "sold"]
    assert result.rows == [["EU", "A", 10, 2.5, "2026-01-01"], ["EU", "B", 5, 4, "2026-01-02"]]
    assert (result.total_matches, result.shown) == (5, 2)
    with pytest.raises(ValueError, match="between 1 and 50"):
        domain.TableDesk(registry, "alice").head(table_id, limit=51)


def test_rows_with_nothing_else_are_the_first_rows(registry, table_id):
    assert domain.TableDesk(registry, "alice").rows(table_id, limit=2) == domain.TableDesk(registry, "alice").head(table_id, 2)
    assert domain.TableDesk(registry, "alice").rows(table_id).shown == 5
    assert domain.TableDesk(registry, "alice").rows(table_id, conditions=[], sort_by="  ") == domain.TableDesk(registry, "alice").head(table_id, 10)


def test_rows_with_conditions_are_the_filtered_rows(registry, table_id):
    conditions = [cond("region", "=", "EU"), cond("units", ">", 5)]

    assert domain.TableDesk(registry, "alice").rows(table_id, conditions) == domain.TableDesk(registry, "alice").filter_rows(table_id, conditions, 10)


def test_rows_with_sort_by_are_the_highest_or_lowest_rows(registry, table_id):
    top = domain.TableDesk(registry, "alice").rows(table_id, sort_by="units", limit=2)
    bottom = domain.TableDesk(registry, "alice").rows(table_id, sort_by="units", descending=False, limit=2)

    assert top == domain.TableDesk(registry, "alice").top_n(table_id, "units", 2, True, None)
    assert [row[2] for row in top.rows] == [20, 10]
    assert [row[2] for row in bottom.rows] == [5, 7]


def test_rows_filter_before_they_rank(registry, table_id):
    result = domain.TableDesk(registry, "alice").rows(table_id, [cond("region", "=", "US")], sort_by="units", limit=5)

    assert [row[2] for row in result.rows] == [20]
    assert result.total_matches == 1


def test_rows_keep_the_rules_of_the_function_they_call(registry, table_id):
    with pytest.raises(ValueError, match="Rank by a number or date column"):
        domain.TableDesk(registry, "alice").rows(table_id, sort_by="region")
    with pytest.raises(ValueError):
        domain.TableDesk(registry, "alice").rows(table_id, limit=0)


def test_filter_combines_conditions_with_and(registry, table_id):
    result = domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", ">=", 7), cond("region", "=", "eu")])

    assert result.total_matches == 1 and result.rows[0][:3] == ["EU", "A", 10]


def test_filter_text_contains_dates_and_nulls(registry, table_id):
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("product", "contains", "a")]).total_matches == 3
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("sold", ">", "2026-01-03")]).total_matches == 2
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", "is_null")]).total_matches == 1
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", "not_null")]).total_matches == 4
    # empty cells never match a comparison
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", "!=", 10)]).total_matches == 3


def test_filter_reports_a_capped_result(registry, table_id):
    result = domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("price", ">", 0)], limit=2)

    assert (result.total_matches, result.shown) == (5, 2) and "first 2" in result.message


def test_filter_errors_name_the_valid_choices(registry, table_id):
    with pytest.raises(ValueError, match="No column 'nope'.*'region'"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("nope", "=", 1)])
    with pytest.raises(ValueError, match="works on text columns"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", "contains", "1")])
    with pytest.raises(ValueError, match="not a number"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", ">", "lots")])
    with pytest.raises(ValueError, match="needs a value"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", ">")])
    with pytest.raises(ValueError, match="at least one condition"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [])
    with pytest.raises(ValueError, match="at most 5"):
        domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("units", "not_null")] * 6)


def test_column_names_match_case_insensitively(registry, table_id):
    assert domain.TableDesk(registry, "alice").filter_rows(table_id, [cond("REGION", "=", "US")]).total_matches == 2


def test_computed_aggregate_ranks_orders_and_reports_skipped_rows(registry):
    csv = b"id,units,price\na,2,4\nb,3,5\nc,2,0\nd,,5\ne,1,2\n"
    table_id = registry.add("alice", "orders.csv", load_table("orders.csv", csv), len(csv)).id
    result = domain.TableDesk(registry, "alice").aggregate(
        table_id,
        [Measure(column="units", fn="sum", operator="*", second_column="price"),
         Measure(column="units", fn="mean", operator="/", second_column="price")],
        group_by=["id"], sort_by="sum(units*price)", limit=2,
    )
    assert result.measures == ["sum(units*price)", "mean(units/price)"]
    assert [(g.keys, g.values) for g in result.groups] == [(["b"], [15, 0.6]), (["a"], [8, 0.5])]
    assert "Skipped 2 rows" in result.message


@pytest.mark.parametrize("fields", [{"operator": "*"}, {"second_column": "price"}])
def test_computed_measure_requires_both_fields(fields):
    with pytest.raises(ValueError, match="given together"):
        Measure(column="units", fn="sum", **fields)


def test_computed_measure_requires_numeric_columns(registry, table_id):
    desk = domain.TableDesk(registry, "alice")
    for left, right in [("region", "units"), ("units", "sold")]:
        with pytest.raises(ValueError, match="needs two number columns"):
            desk.aggregate(table_id, [Measure(column=left, fn="count", operator="+", second_column=right)])


def test_aggregate_groups_and_sorts_descending_by_the_first_measure(registry, table_id):
    result = domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="sum")], group_by=["region"])

    assert result.measures == ["sum(units)"]
    assert [(g.keys, g.values) for g in result.groups] == [(["US"], [20]), (["EU"], [15]), (["APAC"], [7])]
    assert (result.total_groups, result.shown) == (3, 3)


def test_aggregate_several_measures_conditions_and_ascending_sort(registry, table_id):
    result = domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="mean"), Measure(column="product", fn="count")], group_by=["region"], conditions=[cond("product", "=", "A")], sort_by="region", descending=False)

    assert [(g.keys, g.values) for g in result.groups] == [(["APAC"], [7, 1]), (["EU"], [10, 1]), (["US"], [20, 1])]


def test_aggregate_without_group_by_is_one_total_row(registry, table_id):
    result = domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="price", fn="sum"), Measure(column="sold", fn="max")])

    assert [(g.keys, g.values) for g in result.groups] == [([], [15.5, "2026-02-01"])]


def test_aggregate_puts_empty_results_last_and_validates(registry, table_id):
    result = domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="sum")], group_by=["product"], sort_by="sum(units)")
    assert result.groups[0].keys == ["A"]

    with pytest.raises(ValueError, match="needs a number column"):
        domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="region", fn="sum")])
    with pytest.raises(ValueError, match="number or date"):
        domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="region", fn="max")])
    with pytest.raises(ValueError, match="at most 2"):
        domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="sum")], group_by=["region", "product", "sold"])
    with pytest.raises(ValueError, match="Cannot sort by"):
        domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="sum")], group_by=["region"], sort_by="price")


def test_top_n_and_bottom_n_skip_empty_cells(registry, table_id):
    top = domain.TableDesk(registry, "alice").top_n(table_id, "units", n=2)
    bottom = domain.TableDesk(registry, "alice").top_n(table_id, "units", n=1, largest=False)

    assert [row[2] for row in top.rows] == [20, 10] and top.total_matches == 4
    assert [row[2] for row in bottom.rows] == [5]
    with pytest.raises(ValueError, match="number or date"):
        domain.TableDesk(registry, "alice").top_n(table_id, "region")


def test_value_counts(registry, table_id):
    result = domain.TableDesk(registry, "alice").value_counts(table_id, "region")

    assert [(c.value, c.count) for c in result.counts] == [("EU", 2), ("US", 2), ("APAC", 1)]
    assert result.distinct == 3
    assert [c.count for c in domain.TableDesk(registry, "alice").value_counts(table_id, "region", limit=1).counts] == [2]


def test_an_unknown_expired_or_foreign_table_is_not_found(registry, table_id):
    for call in (
        lambda: domain.TableDesk(registry, "alice").describe("nope"),
        lambda: domain.TableDesk(registry, "bob").describe(table_id),
        lambda: domain.TableDesk(registry, "").head(table_id),
    ):
        with pytest.raises(domain.TableNotFound, match="attach the file again"):
            call()


def test_long_cell_text_is_clipped():
    registry = TableRegistry()
    long = b"note\n" + b"x" * 500 + b"\n"
    table_id = registry.add("a", "n.csv", load_table("n.csv", long), len(long)).id

    cell = domain.TableDesk(registry, "a").head(table_id).rows[0][0]

    assert len(cell) == domain.CELL_CHARS + 3 and cell.endswith("...")


def test_aggregate_without_group_by_and_no_matching_rows_is_one_empty_total(registry, table_id):
    result = domain.TableDesk(registry, "alice").aggregate(table_id, [Measure(column="units", fn="count"), Measure(column="units", fn="sum"), Measure(column="sold", fn="max")], conditions=[cond("region", "=", "MARS")])

    assert [(g.keys, g.values) for g in result.groups] == [([], [0, None, None])]
    assert result.total_groups == 1
