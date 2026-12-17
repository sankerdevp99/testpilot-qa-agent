"""Hand-written reference suite for the orders spec.

Used only to validate the benchmark (it must pass on the reference and detect every seeded bug) and as a
human-written comparison row in the results. The agent never sees it.
"""
from datetime import date, timedelta

import pytest

from orders import (InvalidStateError, NotFoundError, OrderService, Product, ValidationError)

CATALOG = [
    Product("SKU-A", "Pallet wrap", 10.00, "B", "B-02-1"),
    Product("SKU-B", "Box 40x30", 2.50, "A", "A-10-3"),
    Product("SKU-C", "Label roll", 4.00, "A", "A-02-1"),
    Product("SKU-D", "Scanner", 300.00, "C", "C-01-1"),
]
STOCK = {"SKU-A": 100, "SKU-B": 500, "SKU-C": 20, "SKU-D": 3}
D0 = date(2026, 3, 1)


@pytest.fixture
def svc():
    return OrderService(CATALOG, STOCK)


# ---------------------------------------------------------------- US1
def test_ac1_1_new_order_and_sequential_ids(svc):
    o1 = svc.create_order("C1", [("SKU-A", 1)])
    with pytest.raises(ValidationError):
        svc.create_order("C1", [("NOPE", 1)])
    o2 = svc.create_order("C2", [("SKU-B", 1)])
    assert (o1.order_id, o2.order_id) == ("ORD-0001", "ORD-0002")
    assert o1.status == "NEW"


def test_ac1_2_duplicate_skus_merged_in_first_seen_order(svc):
    o = svc.create_order("C1", [("SKU-B", 2), ("SKU-A", 1), ("SKU-B", 3)])
    assert [(ln.sku, ln.qty, ln.unit_price) for ln in o.lines] == [("SKU-B", 5, 2.50), ("SKU-A", 1, 10.00)]


@pytest.mark.parametrize("qty", [0, -1, 1.5, True, "2"])
def test_ac1_3_bad_quantities_rejected(svc, qty):
    with pytest.raises(ValidationError):
        svc.create_order("C1", [("SKU-A", qty)])


def test_ac1_4_line_count_limits():
    cat = [Product(f"S{i}", "x", 1.0, "A", f"A-{i:02d}") for i in range(21)]
    s = OrderService(cat, {})
    assert len(s.create_order("C", [(f"S{i}", 1) for i in range(20)]).lines) == 20
    with pytest.raises(ValidationError):
        s.create_order("C", [(f"S{i}", 1) for i in range(21)])
    with pytest.raises(ValidationError):
        s.create_order("C", [])


@pytest.mark.parametrize("cust", ["", "   ", None])
def test_ac1_5_customer_required(svc, cust):
    with pytest.raises(ValidationError):
        svc.create_order(cust, [("SKU-A", 1)])


def test_ac1_5_customer_stripped(svc):
    assert svc.create_order("  C1 ", [("SKU-A", 1)]).customer_id == "C1"


def test_ac1_6_priority_validated(svc):
    assert svc.create_order("C1", [("SKU-A", 1)], "EXPRESS").priority == "EXPRESS"
    with pytest.raises(ValidationError):
        svc.create_order("C1", [("SKU-A", 1)], "URGENT")


def test_ac1_7_create_reserves_nothing(svc):
    svc.create_order("C1", [("SKU-A", 30)])
    assert svc.available("SKU-A") == 100 and svc.on_hand("SKU-A") == 100


def test_stock_unknown_sku(svc):
    with pytest.raises(ValidationError):
        svc.available("NOPE")
    with pytest.raises(ValidationError):
        svc.on_hand("NOPE")


# ---------------------------------------------------------------- US2
def test_ac2_1_get_order(svc):
    o = svc.create_order("C1", [("SKU-A", 2)])
    assert svc.get_order(o.order_id) is o


@pytest.mark.parametrize("call", [
    lambda s: s.get_order("ORD-9999"), lambda s: s.quote("ORD-9999"), lambda s: s.allocate("ORD-9999"),
    lambda s: s.cancel("ORD-9999"), lambda s: s.ship("ORD-9999", D0), lambda s: s.pick_list("ORD-9999"),
    lambda s: s.return_items("ORD-9999", "SKU-A", 1, D0)])
def test_ac2_2_unknown_order(svc, call):
    with pytest.raises(NotFoundError):
        call(svc)


# ---------------------------------------------------------------- US3
def test_ac3_1_subtotal_and_standard_shipping(svc):
    o = svc.create_order("C1", [("SKU-A", 3), ("SKU-B", 4)])
    assert svc.quote(o.order_id) == {"subtotal": 40.0, "discount": 0.0, "shipping": 9.99, "total": 49.99}


@pytest.mark.parametrize("qty,discount", [(49, 0.0), (50, 12.5), (51, 12.75)])
def test_ac3_2_bulk_discount_boundary(svc, qty, discount):
    o = svc.create_order("C1", [("SKU-B", qty)])
    assert svc.quote(o.order_id)["discount"] == pytest.approx(discount)


def test_ac3_3_free_shipping_uses_discounted_amount(svc):
    o = svc.create_order("C1", [("SKU-A", 54)])          # 540.00 - 54.00 = 486.00 < 500
    q = svc.quote(o.order_id)
    assert q["shipping"] == 9.99 and q["total"] == pytest.approx(495.99)


def test_ac3_3_exactly_500_ships_free(svc):
    o = svc.create_order("C1", [("SKU-A", 20), ("SKU-D", 1)])   # 200 + 300 = 500
    assert svc.quote(o.order_id)["shipping"] == 0.0


def test_ac3_4_express_surcharge(svc):
    small = svc.create_order("C1", [("SKU-A", 1)], "EXPRESS")
    big = svc.create_order("C1", [("SKU-D", 2)], "EXPRESS")
    assert svc.quote(small.order_id)["shipping"] == pytest.approx(24.99)
    assert svc.quote(big.order_id)["shipping"] == pytest.approx(15.0)


def test_ac3_6_quote_any_status_no_side_effects(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    svc.cancel(o.order_id)
    assert svc.quote(o.order_id)["total"] == pytest.approx(19.99)
    assert o.status == "CANCELLED"


# ---------------------------------------------------------------- US4
def test_ac4_2_full_allocation(svc):
    o = svc.create_order("C1", [("SKU-A", 10), ("SKU-C", 5)])
    svc.allocate(o.order_id)
    assert o.status == "ALLOCATED"
    assert svc.available("SKU-A") == 90 and svc.on_hand("SKU-A") == 100
    assert [ln.reserved for ln in o.lines] == [10, 5]


@pytest.mark.parametrize("priority", ["STANDARD", "EXPRESS"])
def test_ac4_3_no_partial_reserves_nothing(svc, priority):
    o = svc.create_order("C1", [("SKU-A", 10), ("SKU-C", 25)], priority)
    svc.allocate(o.order_id)
    assert o.status == "BACKORDERED"
    assert [ln.reserved for ln in o.lines] == [0, 0]
    assert svc.available("SKU-A") == 100 and svc.available("SKU-C") == 20


def test_ac4_4_partial_and_ac4_5_reallocation():
    s = OrderService(CATALOG, {"SKU-A": 100, "SKU-C": 20})
    o = s.create_order("C1", [("SKU-A", 10), ("SKU-C", 25)])
    s.allocate(o.order_id, allow_partial=True)
    assert o.status == "BACKORDERED" and [ln.reserved for ln in o.lines] == [10, 20]
    assert s.available("SKU-C") == 0
    s2 = OrderService(CATALOG, {"SKU-A": 100, "SKU-C": 30})
    o2 = s2.create_order("C1", [("SKU-C", 25)])
    blocker = s2.create_order("C2", [("SKU-C", 10)])
    s2.allocate(blocker.order_id)
    s2.allocate(o2.order_id, allow_partial=True)
    assert o2.lines[0].reserved == 20
    s2.cancel(blocker.order_id)
    s2.allocate(o2.order_id)
    assert o2.status == "ALLOCATED" and o2.lines[0].reserved == 25 and s2.available("SKU-C") == 5


def test_ac4_1_cannot_allocate_twice(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    svc.allocate(o.order_id)
    with pytest.raises(InvalidStateError):
        svc.allocate(o.order_id)


# ---------------------------------------------------------------- US5
def test_ac5_2_cancel_allocated_releases_stock(svc):
    o = svc.create_order("C1", [("SKU-A", 10)])
    svc.allocate(o.order_id)
    svc.cancel(o.order_id)
    assert o.status == "CANCELLED" and svc.available("SKU-A") == 100 and o.lines[0].reserved == 0


def test_ac5_2_cancel_partial_backorder_releases_stock(svc):
    o = svc.create_order("C1", [("SKU-C", 25)])
    svc.allocate(o.order_id, allow_partial=True)
    svc.cancel(o.order_id)
    assert svc.available("SKU-C") == 20


def test_ac5_3_cannot_cancel_twice_or_shipped(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    svc.cancel(o.order_id)
    with pytest.raises(InvalidStateError):
        svc.cancel(o.order_id)
    o2 = svc.create_order("C1", [("SKU-A", 1)])
    svc.allocate(o2.order_id)
    svc.ship(o2.order_id, D0)
    with pytest.raises(InvalidStateError):
        svc.cancel(o2.order_id)


# ---------------------------------------------------------------- US6
def test_ac6_2_ship_moves_stock(svc):
    o = svc.create_order("C1", [("SKU-A", 10)])
    svc.allocate(o.order_id)
    svc.ship(o.order_id, D0)
    assert o.status == "SHIPPED" and o.shipped_on == D0
    assert svc.on_hand("SKU-A") == 90 and svc.available("SKU-A") == 90 and o.lines[0].reserved == 0


def test_ac6_1_ship_requires_allocated(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    with pytest.raises(InvalidStateError):
        svc.ship(o.order_id, D0)


# ---------------------------------------------------------------- US7
def test_ac7_2_pick_list_sorted(svc):
    o = svc.create_order("C1", [("SKU-A", 1), ("SKU-B", 2), ("SKU-C", 3)])
    svc.allocate(o.order_id)
    assert [r["sku"] for r in svc.pick_list(o.order_id)] == ["SKU-C", "SKU-B", "SKU-A"]
    assert svc.pick_list(o.order_id)[0] == {"sku": "SKU-C", "zone": "A", "bin": "A-02-1", "qty": 3}


def test_ac7_1_pick_list_requires_allocated(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    with pytest.raises(InvalidStateError):
        svc.pick_list(o.order_id)


# ---------------------------------------------------------------- US8
def _shipped(svc, lines):
    o = svc.create_order("C1", lines)
    svc.allocate(o.order_id)
    svc.ship(o.order_id, D0)
    return o


@pytest.mark.parametrize("days,ok", [(0, True), (30, True), (31, False)])
def test_ac8_2_return_window(svc, days, ok):
    o = _shipped(svc, [("SKU-A", 5)])
    if ok:
        assert svc.return_items(o.order_id, "SKU-A", 1, D0 + timedelta(days=days)) == 10.0
    else:
        with pytest.raises(InvalidStateError):
            svc.return_items(o.order_id, "SKU-A", 1, D0 + timedelta(days=days))


def test_ac8_2_return_before_ship_date(svc):
    o = _shipped(svc, [("SKU-A", 5)])
    with pytest.raises(ValidationError):
        svc.return_items(o.order_id, "SKU-A", 1, D0 - timedelta(days=1))


def test_ac8_3_quantity_limits_and_ac8_4_restock(svc):
    o = _shipped(svc, [("SKU-A", 5)])
    svc.return_items(o.order_id, "SKU-A", 3, D0)
    assert svc.on_hand("SKU-A") == 98 and svc.available("SKU-A") == 98
    with pytest.raises(ValidationError):
        svc.return_items(o.order_id, "SKU-A", 3, D0)
    with pytest.raises(ValidationError):
        svc.return_items(o.order_id, "SKU-B", 1, D0)
    assert svc.return_items(o.order_id, "SKU-A", 2, D0) == 20.0


def test_ac8_5_bulk_refund(svc):
    o = _shipped(svc, [("SKU-B", 60)])
    assert svc.return_items(o.order_id, "SKU-B", 10, D0) == pytest.approx(22.5)


def test_ac8_1_return_requires_shipped(svc):
    o = svc.create_order("C1", [("SKU-A", 1)])
    with pytest.raises(InvalidStateError):
        svc.return_items(o.order_id, "SKU-A", 1, D0)
