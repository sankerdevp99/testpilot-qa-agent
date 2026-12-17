"""Test suite for Warehouse Order Service (US1 - US8)."""

from datetime import date
import pytest

from orders import (
    OrderService,
    Product,
    ValidationError,
    NotFoundError,
    InvalidStateError,
)


@pytest.fixture
def catalog():
    return [
        Product(sku="SKU-1", name="Widget A", unit_price=10.00, zone="B", bin="02"),
        Product(sku="SKU-2", name="Widget B", unit_price=20.00, zone="A", bin="01"),
        Product(sku="SKU-3", name="Widget C", unit_price=100.00, zone="A", bin="05"),
        Product(sku="SKU-4", name="Widget D", unit_price=5.00, zone="C", bin="03"),
        Product(sku="SKU-5", name="Widget E", unit_price=12.00, zone="B", bin="01"),
    ]


@pytest.fixture
def stock():
    return {
        "SKU-1": 100,
        "SKU-2": 50,
        "SKU-3": 10,
        "SKU-4": 5,
    }


@pytest.fixture
def service(catalog, stock):
    return OrderService(catalog=catalog, stock=stock)


# ============================================================================
# US1 - Create an order
# ============================================================================


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service):
    order1 = service.create_order("CUST-1", [("SKU-1", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"
    assert order1.customer_id == "CUST-1"
    assert order1.priority == "STANDARD"

    order2 = service.create_order("CUST-2", [("SKU-2", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_consume_id(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("INVALID-SKU", 1)])

    order = service.create_order("CUST-1", [("SKU-1", 1)])
    assert order.order_id == "ORD-0001"


def test_ac1_2_merge_duplicate_skus_and_preserve_order(service):
    lines_req = [("SKU-1", 2), ("SKU-2", 3), ("SKU-1", 5)]
    order = service.create_order("CUST-1", lines_req)

    assert len(order.lines) == 2

    assert order.lines[0].sku == "SKU-1"
    assert order.lines[0].qty == 7
    assert order.lines[0].unit_price == pytest.approx(10.00)

    assert order.lines[1].sku == "SKU-2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.00)


def test_ac1_3_qty_must_be_int_gte_1(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-1", 0)])

    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-1", -5)])

    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-1", 2.5)])  # float invalid


def test_ac1_3_bool_qty_rejected(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-1", True)])

    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-1", False)])


def test_ac1_4_sku_not_in_catalog_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-999", 1)])


def test_ac1_4_empty_lines_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [])


def test_ac1_4_exactly_20_distinct_skus_allowed():
    cat = [
        Product(
            sku=f"SKU-{i:02d}",
            name=f"P{i}",
            unit_price=1.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 22)
    ]
    stk = {f"SKU-{i:02d}": 10 for i in range(1, 22)}
    svc = OrderService(catalog=cat, stock=stk)

    twenty_lines = [(f"SKU-{i:02d}", 1) for i in range(1, 21)]
    order = svc.create_order("CUST-1", twenty_lines)
    assert len(order.lines) == 20


def test_ac1_4_more_than_20_distinct_skus_raises_validation_error():
    cat = [
        Product(
            sku=f"SKU-{i:02d}",
            name=f"P{i}",
            unit_price=1.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 22)
    ]
    stk = {f"SKU-{i:02d}": 10 for i in range(1, 22)}
    svc = OrderService(catalog=cat, stock=stk)

    twenty_one_lines = [(f"SKU-{i:02d}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("CUST-1", twenty_one_lines)


def test_ac1_5_customer_id_stripped(service):
    order = service.create_order("  CUST-100  ", [("SKU-1", 1)])
    assert order.customer_id == "CUST-100"


def test_ac1_5_empty_customer_id_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-1", 1)])


def test_ac1_6_valid_priorities(service):
    o1 = service.create_order("C1", [("SKU-1", 1)], priority="STANDARD")
    assert o1.priority == "STANDARD"

    o2 = service.create_order("C1", [("SKU-1", 1)], priority="EXPRESS")
    assert o2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-1", 1)], priority="OVERNIGHT")


def test_ac1_7_create_order_does_not_reserve_stock(service):
    assert service.on_hand("SKU-1") == 100
    assert service.available("SKU-1") == 100

    service.create_order("C1", [("SKU-1", 50)])

    assert service.on_hand("SKU-1") == 100
    assert service.available("SKU-1") == 100


def test_ac1_7_on_hand_and_available_unknown_sku_raises_validation(service):
    with pytest.raises(ValidationError):
        service.on_hand("SKU-UNKNOWN")

    with pytest.raises(ValidationError):
        service.available("SKU-UNKNOWN")


def test_ac1_7_on_hand_and_available_catalog_sku_missing_from_stock(service):
    assert service.on_hand("SKU-5") == 0
    assert service.available("SKU-5") == 0


# ============================================================================
# US2 - Look up an order
# ============================================================================


def test_ac2_1_get_order_returns_created_order(service):
    created = service.create_order("CUST-1", [("SKU-1", 2)], priority="EXPRESS")
    retrieved = service.get_order(created.order_id)

    assert retrieved.order_id == "ORD-0001"
    assert retrieved.customer_id == "CUST-1"
    assert retrieved.priority == "EXPRESS"
    assert retrieved.status == "NEW"
    assert len(retrieved.lines) == 1
    assert retrieved.lines[0].sku == "SKU-1"
    assert retrieved.lines[0].qty == 2


def test_ac2_2_get_order_unknown_id_raises_not_found(service):
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")


def test_ac2_2_all_methods_raise_not_found_for_unknown_order(service):
    bad_id = "ORD-9999"
    with pytest.raises(NotFoundError):
        service.quote(bad_id)

    with pytest.raises(NotFoundError):
        service.allocate(bad_id)

    with pytest.raises(NotFoundError):
        service.cancel(bad_id)

    with pytest.raises(NotFoundError):
        service.ship(bad_id, date(2023, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(bad_id)

    with pytest.raises(NotFoundError):
        service.return_items(bad_id, "SKU-1", 1, date(2023, 1, 1))


# ============================================================================
# US3 - Price quote
# ============================================================================


def test_ac3_1_quote_subtotal_calculation(service):
    # SKU-1: qty 10 @ 10.00 = 100.00
    # SKU-2: qty 5 @ 20.00 = 100.00
    order = service.create_order("C1", [("SKU-1", 10), ("SKU-2", 5)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(200.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(209.99)


def test_ac3_2_bulk_discount_qty_49_no_discount(service):
    # SKU-1: qty 49 @ 10.00 = 490.00 -> no bulk discount
    order = service.create_order("C1", [("SKU-1", 49)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(490.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(499.99)


def test_ac3_2_bulk_discount_qty_50_qualifies(service):
    # SKU-1: qty 50 @ 10.00 = 500.00 -> 10% discount = 50.00
    order = service.create_order("C1", [("SKU-1", 50)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(50.00)
    # subtotal - discount = 450.00 (< 500.00), so shipping = 9.99
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(459.99)


def test_ac3_3_shipping_free_at_500_after_discount(service):
    # SKU-3: qty 5 @ 100.00 = 500.00 subtotal, discount 0.00
    # subtotal - discount = 500.00 >= 500.00 -> free shipping
    order = service.create_order("C1", [("SKU-3", 5)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(0.00)
    assert q["total"] == pytest.approx(500.00)


def test_ac3_3_shipping_threshold_uses_amount_after_discount(service):
    # SKU-1: qty 50 @ 10.00 = 500.00 subtotal. Discount 10% = 50.00.
    # Amount after discount = 450.00 < 500.00 -> shipping is 9.99 (not free)
    order = service.create_order("C1", [("SKU-1", 50)])
    q = service.quote(order.order_id)

    assert q["subtotal"] - q["discount"] == pytest.approx(450.00)
    assert q["shipping"] == pytest.approx(9.99)


def test_ac3_4_express_shipping_surcharge(service):
    # Standard shipping would be 9.99, EXPRESS adds 15.00 -> 24.99
    # SKU-1: qty 10 @ 10.00 = 100.00
    order = service.create_order("C1", [("SKU-1", 10)], priority="EXPRESS")
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(100.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(24.99)
    assert q["total"] == pytest.approx(124.99)


def test_ac3_4_express_shipping_surcharge_when_free_shipping(service):
    # Subtotal >= 500.00, standard free shipping = 0.00. EXPRESS adds 15.00 -> 15.00
    # SKU-3: qty 6 @ 100.00 = 600.00
    order = service.create_order("C1", [("SKU-3", 6)], priority="EXPRESS")
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(600.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(15.00)
    assert q["total"] == pytest.approx(615.00)


def test_ac3_5_total_calculation_and_rounding(service):
    # Verify exact values and 2-decimal accuracy
    order = service.create_order("C1", [("SKU-1", 10)])
    q = service.quote(order.order_id)

    assert q == {
        "subtotal": 100.00,
        "discount": 0.00,
        "shipping": 9.99,
        "total": 109.99,
    }


def test_ac3_6_quote_does_not_mutate_order_or_stock(service):
    order = service.create_order("C1", [("SKU-1", 10)])
    service.quote(order.order_id)

    fetched = service.get_order(order.order_id)
    assert fetched.status == "NEW"
    assert service.available("SKU-1") == 100
    assert service.on_hand("SKU-1") == 100


# ============================================================================
# US4 - Allocate stock
# ============================================================================


def test_ac4_1_allocate_allowed_only_for_new_and_backordered(service):
    order = service.create_order("C1", [("SKU-1", 10)])
    service.allocate(order.order_id)  # becomes ALLOCATED
    service.ship(order.order_id, date(2023, 1, 1))  # becomes SHIPPED

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_allocate_full_stock_reserves_all_and_updates_status(service):
    order = service.create_order("C1", [("SKU-1", 10), ("SKU-2", 5)])
    res = service.allocate(order.order_id)

    assert res.status == "ALLOCATED"
    assert service.available("SKU-1") == 90
    assert service.on_hand("SKU-1") == 100
    assert service.available("SKU-2") == 45
    assert service.on_hand("SKU-2") == 50


def test_ac4_3_allocate_partial_false_insufficient_stock_backorders(service):
    # SKU-3 stock is 10. Order requests 15.
    order = service.create_order("C1", [("SKU-3", 15)])
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 0
    assert service.available("SKU-3") == 10
    assert service.on_hand("SKU-3") == 10


def test_ac4_3_allocate_express_partial_false_backorders_without_reserving(
    service,
):
    # EXPRESS priority still yields BACKORDERED and reserves nothing when allow_partial=False
    order = service.create_order("C1", [("SKU-3", 15)], priority="EXPRESS")
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 0
    assert service.available("SKU-3") == 10


def test_ac4_4_allocate_partial_true_reserves_available_units(service):
    # SKU-3 available stock is 10. Order requests 15.
    order = service.create_order("C1", [("SKU-3", 15), ("SKU-2", 5)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    assert res.lines[0].sku == "SKU-3"
    assert res.lines[0].reserved == 10
    assert res.lines[1].sku == "SKU-2"
    assert res.lines[1].reserved == 5

    assert service.available("SKU-3") == 0
    assert service.available("SKU-2") == 45


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(service):
    # Order A takes 5 units of SKU-3 -> available becomes 5
    order_a = service.create_order("C1", [("SKU-3", 5)])
    service.allocate(order_a.order_id)
    assert service.available("SKU-3") == 5

    # Order B requests 10 units of SKU-3 with partial allocation -> reserves 5, backordered
    order_b = service.create_order("C2", [("SKU-3", 10)])
    res_b = service.allocate(order_b.order_id, allow_partial=True)
    assert res_b.status == "BACKORDERED"
    assert res_b.lines[0].reserved == 5
    assert service.available("SKU-3") == 0

    # Cancel Order A -> releases 5 units back to available
    service.cancel(order_a.order_id)
    assert service.available("SKU-3") == 5

    # Re-allocate Order B -> reserves remaining 5 outstanding units -> becomes ALLOCATED
    res_b_again = service.allocate(order_b.order_id)
    assert res_b_again.status == "ALLOCATED"
    assert res_b_again.lines[0].reserved == 10
    assert service.available("SKU-3") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service):
    order = service.create_order("C1", [("SKU-1", 20)])
    assert order.lines[0].reserved == 0

    allocated = service.allocate(order.order_id)
    assert allocated.lines[0].reserved == 20


# ============================================================================
# US5 - Cancel an order
# ============================================================================


def test_ac5_1_cancel_new_allocated_and_backordered_orders(service):
    # 1. Cancel NEW
    o1 = service.create_order("C1", [("SKU-1", 5)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    # 2. Cancel ALLOCATED
    o2 = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    # 3. Cancel BACKORDERED
    o3 = service.create_order("C1", [("SKU-3", 50)])
    service.allocate(o3.order_id, allow_partial=False)
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(service):
    order = service.create_order("C1", [("SKU-1", 30)])
    service.allocate(order.order_id)
    assert service.available("SKU-1") == 70

    cancelled = service.cancel(order.order_id)
    assert cancelled.lines[0].reserved == 0
    assert service.available("SKU-1") == 100
    assert service.on_hand("SKU-1") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(service):
    # Already cancelled
    o1 = service.create_order("C1", [("SKU-1", 5)])
    service.cancel(o1.order_id)
    with pytest.raises(InvalidStateError):
        service.cancel(o1.order_id)

    # Shipped
    o2 = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(o2.order_id)
    service.ship(o2.order_id, date(2023, 1, 1))
    with pytest.raises(InvalidStateError):
        service.cancel(o2.order_id)


# ============================================================================
# US6 - Ship an order
# ============================================================================


def test_ac6_1_ship_allowed_only_for_allocated_orders(service):
    # NEW order
    o1 = service.create_order("C1", [("SKU-1", 5)])
    with pytest.raises(InvalidStateError):
        service.ship(o1.order_id, date(2023, 1, 1))

    # BACKORDERED order
    o2 = service.create_order("C1", [("SKU-3", 50)])
    service.allocate(o2.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(o2.order_id, date(2023, 1, 1))


def test_ac6_2_ship_reduces_on_hand_releases_reservations_sets_shipped_on(
    service,
):
    order = service.create_order("C1", [("SKU-1", 10)])
    service.allocate(order.order_id)

    assert service.available("SKU-1") == 90
    assert service.on_hand("SKU-1") == 100

    ship_date = date(2023, 5, 10)
    shipped_order = service.ship(order.order_id, ship_date)

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == ship_date
    assert shipped_order.lines[0].reserved == 0

    assert service.on_hand("SKU-1") == 90
    assert service.available("SKU-1") == 90


# ============================================================================
# US7 - Pick list
# ============================================================================


def test_ac7_1_pick_list_allowed_only_for_allocated_orders(service):
    order = service.create_order("C1", [("SKU-1", 5)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service):
    # Catalog details:
    # SKU-1: Zone B, Bin 02
    # SKU-2: Zone A, Bin 01
    # SKU-3: Zone A, Bin 05
    # SKU-5: Zone B, Bin 01
    order = service.create_order(
        "C1", [("SKU-1", 1), ("SKU-2", 2), ("SKU-3", 3), ("SKU-5", 4)]
    )
    service.allocate(order.order_id)

    picklist = service.pick_list(order.order_id)

    assert picklist == [
        {"sku": "SKU-2", "zone": "A", "bin": "01", "qty": 2},
        {"sku": "SKU-3", "zone": "A", "bin": "05", "qty": 3},
        {"sku": "SKU-5", "zone": "B", "bin": "01", "qty": 4},
        {"sku": "SKU-1", "zone": "B", "bin": "02", "qty": 1},
    ]


# ============================================================================
# US8 - Returns
# ============================================================================


def test_ac8_1_return_items_allowed_only_for_shipped_orders(service):
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-1", 1, date(2023, 1, 2))


def test_ac8_2_return_within_30_days_boundary(service):
    ship_d = date(2023, 5, 1)
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_d)

    # Day 30 after shipping -> accepted (May 31)
    refund = service.return_items(
        order.order_id, "SKU-1", 1, return_date=date(2023, 5, 31)
    )
    assert refund == pytest.approx(10.00)

    # Day 31 after shipping -> InvalidStateError (June 1)
    with pytest.raises(InvalidStateError):
        service.return_items(
            order.order_id, "SKU-1", 1, return_date=date(2023, 6, 1)
        )


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(service):
    ship_d = date(2023, 5, 10)
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_d)

    with pytest.raises(ValidationError):
        service.return_items(
            order.order_id, "SKU-1", 1, return_date=date(2023, 5, 9)
        )


def test_ac8_3_return_sku_not_on_order_raises_validation_error(service):
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-2", 1, date(2023, 1, 2))


def test_ac8_3_return_invalid_qty_raises_validation_error(service):
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    # qty <= 0
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 0, date(2023, 1, 2))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", -1, date(2023, 1, 2))

    # bool qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", True, date(2023, 1, 2))

    # qty > shipped
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 6, date(2023, 1, 2))


def test_ac8_3_multiple_partial_returns_allowed(service):
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    r1 = service.return_items(order.order_id, "SKU-1", 2, date(2023, 1, 2))
    assert r1 == pytest.approx(20.00)

    r2 = service.return_items(order.order_id, "SKU-1", 3, date(2023, 1, 3))
    assert r2 == pytest.approx(30.00)

    # Returning 1 more fails because all 5 were returned
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 1, date(2023, 1, 4))


def test_ac8_4_returned_units_restock_on_hand_and_available(service):
    order = service.create_order("C1", [("SKU-1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    assert service.on_hand("SKU-1") == 90
    assert service.available("SKU-1") == 90

    service.return_items(order.order_id, "SKU-1", 4, date(2023, 1, 5))

    assert service.on_hand("SKU-1") == 94
    assert service.available("SKU-1") == 94


def test_ac8_5_return_refund_without_bulk_discount(service):
    # SKU-2 unit price = 20.00, qty 10 (< 50)
    order = service.create_order("C1", [("SKU-2", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    refund = service.return_items(order.order_id, "SKU-2", 3, date(2023, 1, 5))
    # Refund = 3 * 20.00 = 60.00
    assert refund == pytest.approx(60.00)


def test_ac8_5_return_refund_with_bulk_discount(service):
    # SKU-1 unit price = 10.00, line qty = 50 (qualifies for 10% discount)
    order = service.create_order("C1", [("SKU-1", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    refund = service.return_items(
        order.order_id, "SKU-1", 10, date(2023, 1, 5)
    )
    # Refund = 10 * 10.00 * 0.90 = 90.00 (discount preserved, shipping not refunded)
    assert refund == pytest.approx(90.00)


def test_ac8_6_check_order_of_precedence(service):
    # 1. Status check (InvalidStateError) before date check (ValidationError)
    order1 = service.create_order("C1", [("SKU-1", 5)])
    # Status is NEW (not SHIPPED), date is bad, SKU is bad, qty is bad
    with pytest.raises(InvalidStateError):
        service.return_items(
            order1.order_id, "BAD-SKU", -10, date(2020, 1, 1)
        )

    # 2. Date check (ValidationError) before SKU check
    order2 = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order2.order_id)
    service.ship(order2.order_id, date(2023, 5, 10))

    # Status SHIPPED, but date is before shipped_on + bad SKU
    with pytest.raises(ValidationError):
        service.return_items(
            order2.order_id, "BAD-SKU", -10, date(2023, 5, 1)
        )

    # 3. SKU check (ValidationError) before Quantity check
    # Status SHIPPED, date valid, but bad SKU + bad qty
    with pytest.raises(ValidationError):
        service.return_items(
            order2.order_id, "BAD-SKU", -10, date(2023, 5, 15)
        )

    # 4. Quantity check (ValidationError) last
    with pytest.raises(ValidationError):
        service.return_items(
            order2.order_id, "SKU-1", -10, date(2023, 5, 15)
        )
