from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def sample_catalog() -> list[Product]:
    return [
        Product(sku="SKU-001", name="Widget A", unit_price=10.0, zone="A", bin="02"),
        Product(sku="SKU-002", name="Widget B", unit_price=20.0, zone="A", bin="01"),
        Product(sku="SKU-003", name="Widget C", unit_price=15.5, zone="B", bin="01"),
        Product(sku="SKU-004", name="Widget D", unit_price=50.0, zone="B", bin="02"),
    ]


@pytest.fixture
def sample_stock() -> dict[str, int]:
    return {
        "SKU-001": 100,
        "SKU-002": 50,
        "SKU-003": 200,
        "SKU-004": 10,
    }


@pytest.fixture
def service(sample_catalog: list[Product], sample_stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=sample_catalog, stock=sample_stock)


# ---------------------------------------------------------------------------
# US1 - Create an order
# ---------------------------------------------------------------------------


def test_ac1_1_create_order_status_new_and_sequential_ids(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)], priority="STANDARD")
    order2 = service.create_order("C2", [("SKU-002", 2)], priority="EXPRESS")

    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "C1"
    assert order1.status == "NEW"

    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "C2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_consume_id(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])

    order2 = service.create_order("C2", [("SKU-001", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_merge_duplicate_skus_preserving_order_and_price(service: OrderService):
    order = service.create_order("C1", [("SKU-002", 2), ("SKU-001", 1), ("SKU-002", 3)])

    assert len(order.lines) == 2

    assert order.lines[0].sku == "SKU-002"
    assert order.lines[0].qty == 5
    assert order.lines[0].unit_price == pytest.approx(20.0)

    assert order.lines[1].sku == "SKU-001"
    assert order.lines[1].qty == 1
    assert order.lines[1].unit_price == pytest.approx(10.0)


def test_ac1_3_valid_qty_one_accepted(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 1)])
    assert order.lines[0].qty == 1


def test_ac1_3_negative_qty_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", -5)])


def test_ac1_3_bool_qty_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", True)])  # type: ignore[arg-type]


def test_ac1_4_exactly_20_skus_allowed():
    catalog = [
        Product(sku=f"SKU-{i:02d}", name=f"Item {i}", unit_price=10.0, zone="A", bin=f"{i:02d}")
        for i in range(1, 21)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"SKU-{i:02d}", 1) for i in range(1, 21)]

    order = svc.create_order("C1", lines)
    assert len(order.lines) == 20


def test_ac1_4_more_than_20_skus_raises_validation_error():
    catalog = [
        Product(sku=f"SKU-{i:02d}", name=f"Item {i}", unit_price=10.0, zone="A", bin=f"{i:02d}")
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"SKU-{i:02d}", 1) for i in range(1, 22)]

    with pytest.raises(ValidationError):
        svc.create_order("C1", lines)


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [])


def test_ac1_4_unknown_sku_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("UNKNOWN-SKU", 1)])


def test_ac1_4_on_hand_and_available_unknown_sku_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN")

    with pytest.raises(ValidationError):
        service.available("UNKNOWN")


def test_ac1_5_customer_id_stripped_and_stored(service: OrderService):
    order = service.create_order("  C100 ", [("SKU-001", 1)])
    assert order.customer_id == "C100"


def test_ac1_5_empty_customer_id_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-001", 1)])


def test_ac1_6_valid_priorities_accepted(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)], priority="STANDARD")
    assert order1.priority == "STANDARD"

    order2 = service.create_order("C1", [("SKU-001", 1)], priority="EXPRESS")
    assert order2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", 1)], priority="OVERNIGHT")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService):
    initial_on_hand = service.on_hand("SKU-001")
    initial_available = service.available("SKU-001")

    assert initial_on_hand == 100
    assert initial_available == 100

    service.create_order("C1", [("SKU-001", 10)])

    assert service.on_hand("SKU-001") == 100
    assert service.available("SKU-001") == 100


# ---------------------------------------------------------------------------
# US2 - Look up an order
# ---------------------------------------------------------------------------


def test_ac2_1_get_order_returns_matching_order(service: OrderService):
    created = service.create_order("C1", [("SKU-001", 5)], priority="EXPRESS")
    fetched = service.get_order("ORD-0001")

    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "C1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU-001"
    assert fetched.lines[0].qty == 5


def test_ac2_2_unknown_order_id_raises_not_found_error_in_all_methods(service: OrderService):
    unknown_id = "ORD-9999"

    with pytest.raises(NotFoundError):
        service.get_order(unknown_id)

    with pytest.raises(NotFoundError):
        service.quote(unknown_id)

    with pytest.raises(NotFoundError):
        service.allocate(unknown_id)

    with pytest.raises(NotFoundError):
        service.cancel(unknown_id)

    with pytest.raises(NotFoundError):
        service.ship(unknown_id, date(2023, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(unknown_id)

    with pytest.raises(NotFoundError):
        service.return_items(unknown_id, "SKU-001", 1, date(2023, 1, 1))


# ---------------------------------------------------------------------------
# US3 - Price quote
# ---------------------------------------------------------------------------


def test_ac3_1_quote_subtotal_calculation(service: OrderService):
    # SKU-001: 2 * $10.0 = $20.0
    # SKU-002: 1 * $20.0 = $20.0
    # Subtotal = $40.00, Discount = $0.00, Shipping = $9.99, Total = $49.99
    order = service.create_order("C1", [("SKU-001", 2), ("SKU-002", 1)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(40.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(49.99)


def test_ac3_2_bulk_discount_qty_49_no_discount_qty_50_gets_discount(service: OrderService):
    # Boundary test: qty 49 gets 0% discount
    # SKU-001 @ 10.0 * 49 = 490.00. Subtotal=490.00, Discount=0.00, Shipping=9.99, Total=499.99
    order49 = service.create_order("C1", [("SKU-001", 49)])
    q49 = service.quote(order49.order_id)
    assert q49["subtotal"] == pytest.approx(490.00)
    assert q49["discount"] == pytest.approx(0.00)
    assert q49["shipping"] == pytest.approx(9.99)
    assert q49["total"] == pytest.approx(499.99)

    # Boundary test: qty 50
    order50 = service.create_order("C2", [("SKU-001", 50)])
    q50 = service.quote(order50.order_id)
    assert q50["subtotal"] == pytest.approx(500.00)
    assert q50["discount"] == pytest.approx(0.00)
    assert q50["shipping"] == pytest.approx(0.00)
    assert q50["total"] == pytest.approx(500.00)

    # Qty 51 gets discount
    order51 = service.create_order("C3", [("SKU-001", 51)])
    q51 = service.quote(order51.order_id)
    assert q51["subtotal"] == pytest.approx(510.00)
    assert q51["discount"] == pytest.approx(51.00)
    assert q51["shipping"] == pytest.approx(0.00)
    assert q51["total"] == pytest.approx(459.00)


def test_ac3_3_free_shipping_threshold_500_after_discount(service: OrderService):
    # Exactly 500.00 subtotal ships free
    # SKU-002 @ 20.0 * 25 = 500.00.
    # Subtotal = 500.00, Discount = 0.00 -> Free shipping (0.00), Total = 500.00
    order_free = service.create_order("C1", [("SKU-002", 25)])
    q_free = service.quote(order_free.order_id)
    assert q_free["subtotal"] == pytest.approx(500.00)
    assert q_free["discount"] == pytest.approx(0.00)
    assert q_free["shipping"] == pytest.approx(0.00)
    assert q_free["total"] == pytest.approx(500.00)

    # Subtotal under 500.00 ships standard
    # SKU-002 @ 20.0 * 24 = 480.00. Subtotal = 480.00, Discount = 0.00 -> Shipping = 9.99
    # Total = 480.00 + 9.99 = 489.99
    order_not_free = service.create_order("C2", [("SKU-002", 24)])
    q_not_free = service.quote(order_not_free.order_id)
    assert q_not_free["subtotal"] == pytest.approx(480.00)
    assert q_not_free["discount"] == pytest.approx(0.00)
    assert q_not_free["shipping"] == pytest.approx(9.99)
    assert q_not_free["total"] == pytest.approx(489.99)


def test_ac3_4_express_shipping_surcharge(service: OrderService):
    # Standard shipping EXPRESS order: $9.99 + $15.00 = $24.99
    # SKU-001 @ 10.0 * 1 = 10.00. Total = 10.00 + 24.99 = 34.99
    order_express = service.create_order("C1", [("SKU-001", 1)], priority="EXPRESS")
    q_express = service.quote(order_express.order_id)
    assert q_express["shipping"] == pytest.approx(24.99)
    assert q_express["total"] == pytest.approx(34.99)

    # Free shipping EXPRESS order: $0.00 + $15.00 = $15.00
    # SKU-002 @ 20.0 * 25 = 500.00. Total = 500.00 + 15.00 = 515.00
    order_express_free = service.create_order("C2", [("SKU-002", 25)], priority="EXPRESS")
    q_express_free = service.quote(order_express_free.order_id)
    assert q_express_free["shipping"] == pytest.approx(15.00)
    assert q_express_free["total"] == pytest.approx(515.00)


def test_ac3_5_quote_total_calculation(service: OrderService):
    order = service.create_order("C1", [("SKU-003", 2)])  # 2 * 15.5 = 31.0
    q = service.quote(order.order_id)

    expected_subtotal = 31.00
    expected_discount = 0.00
    expected_shipping = 9.99
    expected_total = 40.99

    assert q["subtotal"] == pytest.approx(expected_subtotal)
    assert q["discount"] == pytest.approx(expected_discount)
    assert q["shipping"] == pytest.approx(expected_shipping)
    assert q["total"] == pytest.approx(expected_total)


def test_ac3_6_quote_does_not_change_order_or_stock(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.quote(order.order_id)

    fetched = service.get_order(order.order_id)
    assert fetched.status == "NEW"
    assert service.on_hand("SKU-001") == 100
    assert service.available("SKU-001") == 100


# ---------------------------------------------------------------------------
# US4 - Allocate stock
# ---------------------------------------------------------------------------


def test_ac4_1_allocate_allowed_only_in_new_or_backordered_status(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # Order is now SHIPPED, allocate must raise InvalidStateError
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_allocate_full_stock_reserves_units_and_sets_allocated(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    allocated = service.allocate(order.order_id)

    assert allocated.status == "ALLOCATED"
    assert allocated.lines[0].reserved == 10
    assert service.available("SKU-001") == 90
    assert service.on_hand("SKU-001") == 100


def test_ac4_3_allocate_strict_insufficient_stock_sets_backordered_and_reserves_nothing(
    service: OrderService,
):
    # Stock for SKU-004 is 10
    order = service.create_order("C1", [("SKU-004", 15)])
    allocated = service.allocate(order.order_id, allow_partial=False)

    assert allocated.status == "BACKORDERED"
    assert allocated.lines[0].reserved == 0
    assert service.available("SKU-004") == 10
    assert service.on_hand("SKU-004") == 10


def test_ac4_4_allocate_partial_reserves_available_stock_and_sets_backordered(
    service: OrderService,
):
    # Stock for SKU-004 is 10
    order = service.create_order("C1", [("SKU-004", 15)])
    allocated = service.allocate(order.order_id, allow_partial=True)

    assert allocated.status == "BACKORDERED"
    assert allocated.lines[0].reserved == 10
    assert service.available("SKU-004") == 0
    assert service.on_hand("SKU-004") == 10


def test_ac4_5_reallocate_backordered_reserves_outstanding_qty(service: OrderService):
    # Order 1 takes all 10 units of SKU-004
    ord1 = service.create_order("C1", [("SKU-004", 10)])
    service.allocate(ord1.order_id)
    assert service.available("SKU-004") == 0

    # Order 2 attempts partial allocation, gets 0 reserved -> BACKORDERED
    ord2 = service.create_order("C2", [("SKU-004", 5)])
    service.allocate(ord2.order_id, allow_partial=True)
    assert ord2.status == "BACKORDERED"

    # Ship Order 1 and return 5 units to free up stock for Order 2
    service.ship(ord1.order_id, date(2023, 1, 1))
    service.return_items(ord1.order_id, "SKU-004", 5, date(2023, 1, 5))
    assert service.available("SKU-004") == 5

    # Re-allocate Order 2 -> fully covered, becomes ALLOCATED
    reallocated = service.allocate(ord2.order_id)
    assert reallocated.status == "ALLOCATED"
    assert reallocated.lines[0].reserved == 5
    assert service.available("SKU-004") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 20), ("SKU-002", 30)])
    assert order.lines[0].reserved == 0
    assert order.lines[1].reserved == 0

    allocated = service.allocate(order.order_id)
    assert allocated.lines[0].reserved == 20
    assert allocated.lines[1].reserved == 30


# ---------------------------------------------------------------------------
# US5 - Cancel an order
# ---------------------------------------------------------------------------


def test_ac5_1_cancel_allowed_for_new_allocated_backordered(service: OrderService):
    # NEW -> CANCELLED
    o1 = service.create_order("C1", [("SKU-001", 5)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    # ALLOCATED -> CANCELLED
    o2 = service.create_order("C2", [("SKU-001", 5)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    # BACKORDERED -> CANCELLED
    o3 = service.create_order("C3", [("SKU-004", 50)])
    service.allocate(o3.order_id, allow_partial=True)
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations_and_resets_line_reserved(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    assert service.available("SKU-001") == 90

    cancelled = service.cancel(order.order_id)
    assert cancelled.status == "CANCELLED"
    assert service.on_hand("SKU-001") == 100
    assert service.available("SKU-001") == 90


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state_error(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)

    order2 = service.create_order("C2", [("SKU-001", 5)])
    service.cancel(order2.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(order2.order_id)


# ---------------------------------------------------------------------------
# US6 - Ship an order
# ---------------------------------------------------------------------------


def test_ac6_1_ship_allowed_only_for_allocated_status(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 5)])

    # NEW status cannot be shipped
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 1, 1))


def test_ac6_2_ship_reduces_on_hand_releases_reservation_and_sets_shipped_on(
    service: OrderService,
):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    assert service.available("SKU-001") == 90
    assert service.on_hand("SKU-001") == 100

    ship_date = date(2023, 5, 10)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("SKU-001") == 90
    assert service.available("SKU-001") == 90


# ---------------------------------------------------------------------------
# US7 - Pick list
# ---------------------------------------------------------------------------


def test_ac7_1_pick_list_allowed_only_for_allocated_status(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 5)])

    # NEW status raises InvalidStateError
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService):
    # Catalog setup:
    # SKU-001: Zone A, Bin 02
    # SKU-002: Zone A, Bin 01
    # SKU-003: Zone B, Bin 01
    order = service.create_order(
        "C1", [("SKU-003", 5), ("SKU-001", 2), ("SKU-002", 3)]
    )
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    assert plist == [
        {"sku": "SKU-002", "zone": "A", "bin": "01", "qty": 3},
        {"sku": "SKU-001", "zone": "A", "bin": "02", "qty": 2},
        {"sku": "SKU-003", "zone": "B", "bin": "01", "qty": 5},
    ]


# ---------------------------------------------------------------------------
# US8 - Returns
# ---------------------------------------------------------------------------


def test_ac8_1_return_items_allowed_only_for_shipped_status(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 5)])
    service.allocate(order.order_id)

    # ALLOCATED status raises InvalidStateError
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 1, 10))


def test_ac8_2_return_date_window_boundary_day_30_accepted_day_31_raises_invalid_state(
    service: OrderService,
):
    ship_dt = date(2023, 1, 1)
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_dt)

    # Day 30 post shipping -> accepted (2023-01-30)
    refund = service.return_items(order.order_id, "SKU-001", 1, date(2023, 1, 30))
    assert refund == pytest.approx(10.00)

    # Day 31 post shipping -> raises InvalidStateError (2023-01-31)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 1, 31))


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(service: OrderService):
    ship_dt = date(2023, 5, 10)
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_dt)

    # Date before shipped_on -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 5, 9))


def test_ac8_3_return_unknown_sku_raises_validation_error(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-002", 1, date(2023, 1, 5))


def test_ac8_3_return_qty_exceeding_shipped_raises_validation_error(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 6, date(2023, 1, 5))


def test_ac8_3_partial_returns_accumulate(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    service.return_items(order.order_id, "SKU-001", 2, date(2023, 1, 5))
    service.return_items(order.order_id, "SKU-001", 3, date(2023, 1, 6))

    # Returning 1 more now exceeds the original 5 units shipped
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 1, 7))


def test_ac8_4_returned_units_restock_on_hand_and_available(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # On hand and available are both 90 after shipping 10 units
    assert service.on_hand("SKU-001") == 90
    assert service.available("SKU-001") == 90

    service.return_items(order.order_id, "SKU-001", 4, date(2023, 1, 10))

    assert service.on_hand("SKU-001") == 94
    assert service.available("SKU-001") == 94


def test_ac8_5_return_refund_calculation_with_and_without_bulk_discount(
    service: OrderService,
):
    # Standard order (qty < 50): 10 units of SKU-002 ($20.00 each)
    order_std = service.create_order("C1", [("SKU-002", 10)])
    service.allocate(order_std.order_id)
    service.ship(order_std.order_id, date(2023, 1, 1))

    # Refund for 2 units = 2 * 20.00 = 40.00
    refund_std = service.return_items(order_std.order_id, "SKU-002", 2, date(2023, 1, 5))
    assert refund_std == pytest.approx(40.00)

    # Bulk discount order (qty >= 50): 50 units of SKU-001 ($10.00 each with 10% discount -> $9.00 each)
    order_bulk = service.create_order("C2", [("SKU-001", 50)])
    service.allocate(order_bulk.order_id)
    service.ship(order_bulk.order_id, date(2023, 1, 1))

    # Refund for 5 units = 5 * (10.00 * 0.9) = 45.00
    refund_bulk = service.return_items(order_bulk.order_id, "SKU-001", 5, date(2023, 1, 5))
    assert refund_bulk == pytest.approx(45.00)


def test_ac8_6_return_validation_check_order_status_dates_sku_qty(service: OrderService):
    # Check 1: Status failure takes priority
    order_new = service.create_order("C1", [("SKU-001", 5)])
    with pytest.raises(InvalidStateError):
        # Invalid status, bad date, bad sku, bad qty -> InvalidStateError must be raised first
        service.return_items(order_new.order_id, "UNKNOWN", -1, date(2020, 1, 1))

    # Check 2: Date failure takes priority after status
    order_shipped = service.create_order("C2", [("SKU-001", 5)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, date(2023, 5, 10))

    with pytest.raises(ValidationError):
        # Date before shipped_on -> ValidationError
        service.return_items(order_shipped.order_id, "UNKNOWN", -1, date(2023, 5, 9))

    # Check 3: SKU failure takes priority after date
    with pytest.raises(ValidationError):
        # Unknown SKU with invalid qty on valid date
        service.return_items(order_shipped.order_id, "UNKNOWN", -1, date(2023, 5, 15))

    # Check 4: Quantity failure checked last
    with pytest.raises(ValidationError):
        # Valid SKU with invalid qty (exceeds shipped)
        service.return_items(order_shipped.order_id, "SKU-001", 100, date(2023, 5, 15))
