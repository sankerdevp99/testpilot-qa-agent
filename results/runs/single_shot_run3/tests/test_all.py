"""Pytest test suite for warehouse OrderService specifications (US1 - US8)."""

from datetime import date, timedelta
import pytest

from orders import (
    InvalidStateError,
    NotFoundError,
    OrderError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def catalog() -> list[Product]:
    """Standard sample catalog for testing."""
    return [
        Product(sku="SKU-A", name="Widget A", unit_price=10.0, zone="Z2", bin="B10"),
        Product(sku="SKU-B", name="Widget B", unit_price=20.0, zone="Z1", bin="A05"),
        Product(sku="SKU-C", name="Widget C", unit_price=5.0, zone="Z1", bin="A01"),
        Product(sku="SKU-D", name="Widget D", unit_price=100.0, zone="Z3", bin="C01"),
        Product(sku="SKU-E", name="Widget E", unit_price=49.99, zone="Z1", bin="A02"),
    ]


@pytest.fixture
def stock() -> dict[str, int]:
    """Standard stock mapping for testing."""
    return {
        "SKU-A": 100,
        "SKU-B": 50,
        "SKU-C": 10,
        # SKU-D and SKU-E missing from stock dict -> 0 on hand
    }


@pytest.fixture
def service(catalog: list[Product], stock: dict[str, int]) -> OrderService:
    """Fresh OrderService instance per test."""
    return OrderService(catalog=catalog, stock=stock)


# ---------------------------------------------------------------------------
# Stock queries & Catalog missing stock tests
# ---------------------------------------------------------------------------


def test_stock_queries_unknown_sku_raises_validation_error(service: OrderService):

    with pytest.raises(ValidationError):
        service.on_hand("SKU-UNKNOWN")

    with pytest.raises(ValidationError):
        service.available("SKU-UNKNOWN")


def test_stock_queries_missing_from_stock_dict_defaults_to_zero(service: OrderService):

    assert service.on_hand("SKU-D") == 0
    assert service.available("SKU-D") == 0


# ---------------------------------------------------------------------------
# US1 - Create an order
# ---------------------------------------------------------------------------


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service: OrderService):

    order1 = service.create_order("C1", [("SKU-A", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "C1"
    assert order1.status == "NEW"

    order2 = service.create_order("C2", [("SKU-B", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_rejected_order_does_not_consume_id(service: OrderService):

    order1 = service.create_order("C1", [("SKU-A", 1)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-A", 1)])  # invalid customer

    order2 = service.create_order("C2", [("SKU-B", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_lines_merged_and_ordered_and_prices_copied(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 2), ("SKU-B", 3), ("SKU-A", 5)])

    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU-A"
    assert order.lines[0].qty == 7
    assert order.lines[0].unit_price == pytest.approx(10.0)
    assert order.lines[0].reserved == 0

    assert order.lines[1].sku == "SKU-B"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.0)
    assert order.lines[1].reserved == 0


def test_ac1_3_qty_must_be_positive_int_not_bool(service: OrderService):

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", 0)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", -5)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", True)])  # type: ignore

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", False)])  # type: ignore

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", 2.5)])  # type: ignore


def test_ac1_4_sku_not_in_catalog_raises_validation_error(service: OrderService):

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-NONEXISTENT", 1)])


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService):

    with pytest.raises(ValidationError):
        service.create_order("C1", [])


def test_ac1_4_max_lines_limit_20_allowed_21_raises():

    big_catalog = [
        Product(sku=f"SKU-{i:02d}", name=f"P{i}", unit_price=1.0, zone="Z1", bin="A01")
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=big_catalog, stock={})

    lines_20 = [(f"SKU-{i:02d}", 1) for i in range(1, 21)]
    order_20 = svc.create_order("C1", lines_20)
    assert len(order_20.lines) == 20

    lines_21 = [(f"SKU-{i:02d}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("C1", lines_21)


def test_ac1_5_customer_id_stripped_and_non_empty(service: OrderService):

    order = service.create_order("   C100   ", [("SKU-A", 1)])
    assert order.customer_id == "C100"


def test_ac1_5_invalid_customer_id_types_and_whitespace_raise_validation_error(
    service: OrderService,
):

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-A", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-A", 1)])

    with pytest.raises(ValidationError):
        service.create_order(12345, [("SKU-A", 1)])  # type: ignore


def test_ac1_6_priority_values_standard_and_express(service: OrderService):

    o1 = service.create_order("C1", [("SKU-A", 1)], priority="STANDARD")
    assert o1.priority == "STANDARD"

    o2 = service.create_order("C1", [("SKU-A", 1)], priority="EXPRESS")
    assert o2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service: OrderService):

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", 1)], priority="OVERNIGHT")

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-A", 1)], priority="standard")


def test_ac1_7_create_order_does_not_change_stock(service: OrderService):

    avail_before = service.available("SKU-A")
    on_hand_before = service.on_hand("SKU-A")

    service.create_order("C1", [("SKU-A", 10)])

    assert service.available("SKU-A") == avail_before
    assert service.on_hand("SKU-A") == on_hand_before


# ---------------------------------------------------------------------------
# US2 - Look up an order
# ---------------------------------------------------------------------------


def test_ac2_1_get_order_returns_created_order(service: OrderService):

    created = service.create_order("C1", [("SKU-A", 3)], priority="EXPRESS")
    retrieved = service.get_order("ORD-0001")

    assert retrieved.order_id == "ORD-0001"
    assert retrieved.customer_id == "C1"
    assert retrieved.priority == "EXPRESS"
    assert retrieved.status == "NEW"
    assert len(retrieved.lines) == 1
    assert retrieved.lines[0].sku == "SKU-A"
    assert retrieved.lines[0].qty == 3


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService):

    unknown = "ORD-9999"
    with pytest.raises(NotFoundError):
        service.get_order(unknown)

    with pytest.raises(NotFoundError):
        service.quote(unknown)

    with pytest.raises(NotFoundError):
        service.allocate(unknown)

    with pytest.raises(NotFoundError):
        service.cancel(unknown)

    with pytest.raises(NotFoundError):
        service.ship(unknown, date(2023, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(unknown)

    with pytest.raises(NotFoundError):
        service.return_items(unknown, "SKU-A", 1, date(2023, 1, 1))


# ---------------------------------------------------------------------------
# US3 - Price quote
# ---------------------------------------------------------------------------


def test_ac3_1_quote_subtotal_calculation(service: OrderService):

    # SKU-A unit_price 10.0 x 2 = 20.0, SKU-B unit_price 20.0 x 3 = 60.0
    order = service.create_order("C1", [("SKU-A", 2), ("SKU-B", 3)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(80.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(89.99)


def test_ac3_2_bulk_discount_qty_49_vs_50(service: OrderService):

    # Qty 49: subtotal 490.00, discount 0.00
    o1 = service.create_order("C1", [("SKU-A", 49)])
    q1 = service.quote(o1.order_id)
    assert q1["subtotal"] == pytest.approx(490.00)
    assert q1["discount"] == pytest.approx(0.00)

    # Qty 50: subtotal 500.00, discount 50.00 (10% of 500.00)
    o2 = service.create_order("C1", [("SKU-A", 50)])
    q2 = service.quote(o2.order_id)
    assert q2["subtotal"] == pytest.approx(500.00)
    assert q2["discount"] == pytest.approx(50.00)


def test_ac3_3_free_shipping_threshold_499_99_vs_500_00():

    catalog = [
        Product("SKU-499", "P499", 499.99, "Z1", "A01"),
        Product("SKU-500", "P500", 500.00, "Z1", "A02"),
    ]
    svc = OrderService(catalog=catalog, stock={})

    # Net 499.99 -> shipping 9.99
    o1 = svc.create_order("C1", [("SKU-499", 1)])
    q1 = svc.quote(o1.order_id)
    assert q1["subtotal"] == pytest.approx(499.99)
    assert q1["discount"] == pytest.approx(0.00)
    assert q1["shipping"] == pytest.approx(9.99)
    assert q1["total"] == pytest.approx(509.98)

    # Net 500.00 -> free shipping 0.00
    o2 = svc.create_order("C1", [("SKU-500", 1)])
    q2 = svc.quote(o2.order_id)
    assert q2["subtotal"] == pytest.approx(500.00)
    assert q2["discount"] == pytest.approx(0.00)
    assert q2["shipping"] == pytest.approx(0.00)
    assert q2["total"] == pytest.approx(500.00)


def test_ac3_3_bulk_discount_affects_free_shipping_threshold(service: OrderService):

    # Qty 50 of SKU-A (10.0 each): subtotal 500.00, discount 50.00 -> net 450.00 (< 500.00)
    order = service.create_order("C1", [("SKU-A", 50)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(50.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(459.99)


def test_ac3_4_express_shipping_surcharge_under_and_over_threshold():

    catalog = [
        Product("SKU-LOW", "PLOW", 100.0, "Z1", "A01"),
        Product("SKU-HIGH", "PHIGH", 500.0, "Z1", "A02"),
    ]
    svc = OrderService(catalog=catalog, stock={})

    # EXPRESS under 500 -> 9.99 + 15.00 = 24.99
    o1 = svc.create_order("C1", [("SKU-LOW", 1)], priority="EXPRESS")
    q1 = svc.quote(o1.order_id)
    assert q1["shipping"] == pytest.approx(24.99)
    assert q1["total"] == pytest.approx(124.99)

    # EXPRESS at/over 500 -> 0.00 + 15.00 = 15.00
    o2 = svc.create_order("C1", [("SKU-HIGH", 1)], priority="EXPRESS")
    q2 = svc.quote(o2.order_id)
    assert q2["shipping"] == pytest.approx(15.00)
    assert q2["total"] == pytest.approx(515.00)


def test_ac3_5_quote_total_rounding():

    catalog = [Product("SKU-CENT", "PCENT", 10.333, "Z1", "A01")]
    svc = OrderService(catalog=catalog, stock={})

    order = svc.create_order("C1", [("SKU-CENT", 1)])
    q = svc.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(10.33)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(20.32)


def test_ac3_6_quote_allowed_in_any_status_without_side_effects(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10)])

    # NEW status
    q_new = service.quote(order.order_id)
    assert q_new["total"] == pytest.approx(109.99)

    # ALLOCATED status
    service.allocate(order.order_id)
    q_alloc = service.quote(order.order_id)
    assert q_alloc["total"] == pytest.approx(109.99)

    # SHIPPED status
    service.ship(order.order_id, date(2023, 1, 1))
    q_shipped = service.quote(order.order_id)
    assert q_shipped["total"] == pytest.approx(109.99)

    # CANCELLED status on new order
    order2 = service.create_order("C2", [("SKU-B", 1)])
    service.cancel(order2.order_id)
    q_cancelled = service.quote(order2.order_id)
    assert q_cancelled["total"] == pytest.approx(29.99)


# ---------------------------------------------------------------------------
# US4 - Allocate stock
# ---------------------------------------------------------------------------


def test_ac4_1_allocate_status_restrictions(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])

    # Allocate from NEW -> ALLOCATED
    allocated = service.allocate(order.order_id)
    assert allocated.status == "ALLOCATED"

    # Allocating ALLOCATED order -> InvalidStateError
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    # Allocating SHIPPED order -> InvalidStateError
    service.ship(order.order_id, date(2023, 1, 1))
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    # Allocating CANCELLED order -> InvalidStateError
    order2 = service.create_order("C2", [("SKU-B", 1)])
    service.cancel(order2.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order2.order_id)


def test_ac4_2_full_allocation_reserves_stock_and_updates_status(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10), ("SKU-B", 5)])
    res = service.allocate(order.order_id)

    assert res.status == "ALLOCATED"
    assert res.lines[0].reserved == 10
    assert res.lines[1].reserved == 5

    assert service.on_hand("SKU-A") == 100
    assert service.available("SKU-A") == 90
    assert service.on_hand("SKU-B") == 50
    assert service.available("SKU-B") == 45


def test_ac4_3_allocate_allow_partial_false_reserves_nothing(service: OrderService):

    # Stock SKU-C is 10. Order requests 15.
    order = service.create_order("C1", [("SKU-A", 5), ("SKU-C", 15)])
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 0
    assert res.lines[1].reserved == 0

    assert service.available("SKU-A") == 100
    assert service.available("SKU-C") == 10


def test_ac4_4_allocate_allow_partial_true_reserves_available_stock(
    service: OrderService,
):

    # Stock SKU-C is 10. Order requests 15.
    order = service.create_order("C1", [("SKU-A", 5), ("SKU-C", 15)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 5
    assert res.lines[1].reserved == 10

    assert service.available("SKU-A") == 95
    assert service.available("SKU-C") == 0


def test_ac4_5_reallocate_backordered_reserves_outstanding_qty(service: OrderService):

    # Stock SKU-C is 10.
    # Order 1 reserves all 10 SKU-C
    o1 = service.create_order("C1", [("SKU-C", 10)])
    service.allocate(o1.order_id)
    assert service.available("SKU-C") == 0

    # Order 2 tries to reserve 5 SKU-C (partially -> 0 reserved, BACKORDERED)
    o2 = service.create_order("C2", [("SKU-C", 5)])
    service.allocate(o2.order_id, allow_partial=True)
    assert o2.status == "BACKORDERED"
    assert o2.lines[0].reserved == 0

    # Cancel Order 1 -> frees 10 SKU-C
    service.cancel(o1.order_id)
    assert service.available("SKU-C") == 10

    # Re-allocate Order 2 -> now fully reserves 5 units and becomes ALLOCATED
    o2_realloc = service.allocate(o2.order_id)
    assert o2_realloc.status == "ALLOCATED"
    assert o2_realloc.lines[0].reserved == 5
    assert service.available("SKU-C") == 5


def test_ac4_6_line_reserved_reflects_reserved_units(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 20)])
    assert order.lines[0].reserved == 0

    service.allocate(order.order_id)
    assert service.get_order(order.order_id).lines[0].reserved == 20


# ---------------------------------------------------------------------------
# US5 - Cancel an order
# ---------------------------------------------------------------------------


def test_ac5_1_cancel_allowed_statuses(service: OrderService):

    # Cancel NEW order
    o1 = service.create_order("C1", [("SKU-A", 5)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    # Cancel ALLOCATED order
    o2 = service.create_order("C2", [("SKU-A", 5)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    # Cancel BACKORDERED order
    o3 = service.create_order("C3", [("SKU-C", 20)])
    service.allocate(o3.order_id, allow_partial=True)
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10)])
    service.allocate(order.order_id)
    assert service.available("SKU-A") == 90

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.available("SKU-A") == 100
    assert service.on_hand("SKU-A") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])
    service.cancel(order.order_id)

    # Cancel already CANCELLED order -> InvalidStateError
    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)

    # Cancel SHIPPED order -> InvalidStateError
    order2 = service.create_order("C2", [("SKU-A", 5)])
    service.allocate(order2.order_id)
    service.ship(order2.order_id, date(2023, 1, 1))
    with pytest.raises(InvalidStateError):
        service.cancel(order2.order_id)


# ---------------------------------------------------------------------------
# US6 - Ship an order
# ---------------------------------------------------------------------------


def test_ac6_1_ship_only_allowed_in_allocated_status(service: OrderService):

    # NEW status
    o1 = service.create_order("C1", [("SKU-A", 5)])
    with pytest.raises(InvalidStateError):
        service.ship(o1.order_id, date(2023, 1, 1))

    # BACKORDERED status
    o2 = service.create_order("C2", [("SKU-C", 20)])
    service.allocate(o2.order_id, allow_partial=True)
    with pytest.raises(InvalidStateError):
        service.ship(o2.order_id, date(2023, 1, 1))

    # CANCELLED status
    service.cancel(o1.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(o1.order_id, date(2023, 1, 1))


def test_ac6_2_ship_reduces_on_hand_and_releases_reservations(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU-A") == 100
    assert service.available("SKU-A") == 90

    ship_date = date(2023, 5, 15)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0

    assert service.on_hand("SKU-A") == 90
    assert service.available("SKU-A") == 90


# ---------------------------------------------------------------------------
# US7 - Pick list
# ---------------------------------------------------------------------------


def test_ac7_1_pick_list_only_allowed_in_allocated_status(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 1)])

    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService):

    # Catalog zones/bins:
    # SKU-A: zone "Z2", bin "B10"
    # SKU-B: zone "Z1", bin "A05"
    # SKU-C: zone "Z1", bin "A01"
    order = service.create_order("C1", [("SKU-A", 2), ("SKU-B", 3), ("SKU-C", 1)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    assert len(plist) == 3
    # Z1, A01 -> SKU-C
    assert plist[0] == {"sku": "SKU-C", "zone": "Z1", "bin": "A01", "qty": 1}
    # Z1, A05 -> SKU-B
    assert plist[1] == {"sku": "SKU-B", "zone": "Z1", "bin": "A05", "qty": 3}
    # Z2, B10 -> SKU-A
    assert plist[2] == {"sku": "SKU-A", "zone": "Z2", "bin": "B10", "qty": 2}


# ---------------------------------------------------------------------------
# US8 - Returns
# ---------------------------------------------------------------------------


def test_ac8_1_return_items_only_allowed_in_shipped_status(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-A", 1, date(2023, 1, 1))

    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-A", 1, date(2023, 1, 1))


def test_ac8_2_return_window_30_days_accepted_31_days_rejected(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10)])
    service.allocate(order.order_id)
    ship_d = date(2023, 1, 1)
    service.ship(order.order_id, ship_d)

    # Exactly 30 days after shipped_on -> date(2023, 1, 31) -> accepted
    refund = service.return_items(
        order.order_id, "SKU-A", 1, ship_d + timedelta(days=30)
    )
    assert refund == pytest.approx(10.00)

    # 31 days after shipped_on -> date(2023, 2, 1) -> InvalidStateError
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-A", 1, ship_d + timedelta(days=31))


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(
    service: OrderService,
):

    order = service.create_order("C1", [("SKU-A", 5)])
    service.allocate(order.order_id)
    ship_d = date(2023, 5, 10)
    service.ship(order.order_id, ship_d)

    with pytest.raises(ValidationError):
        service.return_items(
            order.order_id, "SKU-A", 1, date(2023, 5, 9)
        )  # 1 day before


def test_ac8_3_return_invalid_sku_raises_validation_error(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-B", 1, date(2023, 1, 2))


def test_ac8_3_return_invalid_qty_raises_validation_error(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # Qty 0 -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-A", 0, date(2023, 1, 2))

    # Qty negative -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-A", -1, date(2023, 1, 2))

    # Qty bool -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-A", True, date(2023, 1, 2))  # type: ignore

    # Qty > shipped -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-A", 6, date(2023, 1, 2))


def test_ac8_3_multiple_partial_returns_up_to_shipped_qty(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # 1st return: 2 units
    ref1 = service.return_items(order.order_id, "SKU-A", 2, date(2023, 1, 5))
    assert ref1 == pytest.approx(20.00)
    assert service.get_order(order.order_id).lines[0].returned == 2

    # 2nd return: 3 units
    ref2 = service.return_items(order.order_id, "SKU-A", 3, date(2023, 1, 10))
    assert ref2 == pytest.approx(30.00)
    assert service.get_order(order.order_id).lines[0].returned == 5

    # 3rd return: 1 unit (exceeds remaining 0) -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-A", 1, date(2023, 1, 15))


def test_ac8_4_returned_units_restocked(service: OrderService):

    order = service.create_order("C1", [("SKU-A", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # On hand and available after shipping are 90
    assert service.on_hand("SKU-A") == 90
    assert service.available("SKU-A") == 90

    service.return_items(order.order_id, "SKU-A", 4, date(2023, 1, 5))

    assert service.on_hand("SKU-A") == 94
    assert service.available("SKU-A") == 94


def test_ac8_5_return_refund_calculation_with_and_without_bulk_discount(
    service: OrderService,
):

    # Line 1: SKU-A qty 49 (no bulk discount, price 10.0)
    # Line 2: SKU-B qty 50 (10% bulk discount applies, price 20.0)
    order = service.create_order("C1", [("SKU-A", 49), ("SKU-B", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # Return 2 units of SKU-A -> 2 * 10.0 = 20.00 (no discount)
    ref_a = service.return_items(order.order_id, "SKU-A", 2, date(2023, 1, 5))
    assert ref_a == pytest.approx(20.00)

    # Return 5 units of SKU-B -> 5 * 20.0 * 0.90 = 90.00 (10% bulk discount)
    ref_b = service.return_items(order.order_id, "SKU-B", 5, date(2023, 1, 5))
    assert ref_b == pytest.approx(90.00)


def test_ac8_6_check_order_precedence(service: OrderService):

    # 1. Non-SHIPPED status check comes before date/SKU/qty check
    order_new = service.create_order("C1", [("SKU-A", 5)])
    with pytest.raises(InvalidStateError):
        # Even with invalid date, invalid SKU, invalid qty -> status check fails first (InvalidStateError)
        service.return_items(order_new.order_id, "SKU-INVALID", 0, date(2000, 1, 1))

    # 2. Date check comes before SKU/qty check
    order_shipped = service.create_order("C2", [("SKU-A", 5)])
    service.allocate(order_shipped.order_id)
    ship_d = date(2023, 5, 10)
    service.ship(order_shipped.order_id, ship_d)

    # Date before shipped_on -> ValidationError (before checking invalid SKU)
    with pytest.raises(ValidationError):
        service.return_items(
            order_shipped.order_id, "SKU-INVALID", 0, date(2023, 5, 9)
        )

    # Date > 30 days after -> InvalidStateError (before checking invalid SKU)
    with pytest.raises(InvalidStateError):
        service.return_items(
            order_shipped.order_id, "SKU-INVALID", 0, date(2023, 6, 11)
        )

    # 3. SKU check comes before quantity check
    # Valid date, but SKU not on order -> ValidationError (before checking qty=0)
    with pytest.raises(ValidationError):
        service.return_items(
            order_shipped.order_id, "SKU-NOT-ON-ORDER", 0, date(2023, 5, 15)
        )
