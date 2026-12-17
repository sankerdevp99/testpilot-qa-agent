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
def default_catalog():
    return [
        Product(sku="SKU1", name="Item 1", unit_price=10.0, zone="A", bin="02"),
        Product(sku="SKU2", name="Item 2", unit_price=20.0, zone="A", bin="01"),
        Product(sku="SKU3", name="Item 3", unit_price=15.5, zone="B", bin="01"),
        Product(sku="SKU4", name="Item 4", unit_price=100.0, zone="B", bin="02"),
        Product(sku="SKU5", name="Item 5", unit_price=5.0, zone="C", bin="01"),
    ]


@pytest.fixture
def default_stock():
    return {
        "SKU1": 10,
        "SKU2": 20,
        "SKU3": 5,
        "SKU4": 50,
        "SKU5": 100,
    }


@pytest.fixture
def service(default_catalog, default_stock):
    return OrderService(catalog=default_catalog, stock=default_stock)


# ============================================================================
# US1 - Create an order
# ============================================================================


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service):
    order1 = service.create_order("CUST-1", [("SKU1", 2)], priority="STANDARD")
    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "CUST-1"
    assert order1.priority == "STANDARD"
    assert order1.status == "NEW"

    order2 = service.create_order("CUST-2", [("SKU1", 1)], priority="STANDARD")
    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "CUST-2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_order_does_not_consume_id(service):
    order1 = service.create_order("CUST-1", [("SKU1", 1)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("CUST-2", [("INVALID_SKU", 1)])

    order2 = service.create_order("CUST-3", [("SKU1", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_merge_duplicate_skus_preserve_order_and_price(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)])
    assert len(order.lines) == 2

    line0 = order.lines[0]
    assert line0.sku == "SKU1"
    assert line0.qty == 6
    assert line0.unit_price == pytest.approx(10.0)

    line1 = order.lines[1]
    assert line1.sku == "SKU2"
    assert line1.qty == 3
    assert line1.unit_price == pytest.approx(20.0)


def test_ac1_3_min_valid_qty_one(service):
    order = service.create_order("C1", [("SKU1", 1)])
    assert len(order.lines) == 1
    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 1


def test_ac1_3_zero_qty_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 0)])


def test_ac1_3_negative_qty_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", -1)])


def test_ac1_3_non_int_or_bool_qty_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", True)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", False)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 2.5)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", "2")])


def test_ac1_4_exactly_20_distinct_skus_accepted():
    catalog_20 = [
        Product(sku=f"SKU_{i}", name=f"Product {i}", unit_price=1.0 + i, zone="A", bin=f"{i:02d}")
        for i in range(20)
    ]
    stock_20 = {f"SKU_{i}": 10 for i in range(20)}
    srv = OrderService(catalog=catalog_20, stock=stock_20)

    lines_20 = [(f"SKU_{i}", 1) for i in range(20)]
    order = srv.create_order("C1", lines_20)
    assert len(order.lines) == 20
    assert order.lines[0].sku == "SKU_0"
    assert order.lines[19].sku == "SKU_19"


def test_ac1_4_more_than_20_distinct_skus_raises_validation_error():
    catalog_21 = [
        Product(sku=f"SKU_{i}", name=f"Product {i}", unit_price=1.0 + i, zone="A", bin=f"{i:02d}")
        for i in range(21)
    ]
    stock_21 = {f"SKU_{i}": 10 for i in range(21)}
    srv = OrderService(catalog=catalog_21, stock=stock_21)

    lines_21 = [(f"SKU_{i}", 1) for i in range(21)]
    with pytest.raises(ValidationError):
        srv.create_order("C1", lines_21)


def test_ac1_4_empty_lines_or_uncataloged_sku_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("NON_EXISTENT_SKU", 1)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1), ("NON_EXISTENT_SKU", 2)])


def test_ac1_5_customer_id_whitespace_stripped(service):
    order = service.create_order("  CUST123  ", [("SKU1", 1)])
    assert order.customer_id == "CUST123"


def test_ac1_5_empty_or_whitespace_customer_id_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("\t\n", [("SKU1", 1)])


def test_ac1_6_valid_priority_standard_and_express(service):
    order_std = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="URGENT")

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="standard")


def test_ac1_7_create_order_does_not_reserve_stock(service):
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10

    service.create_order("C1", [("SKU1", 5)])

    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10


# ============================================================================
# US2 - Look up an order
# ============================================================================


def test_ac2_1_get_order_returns_matching_order(service):
    created = service.create_order("CUST-1", [("SKU1", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "CUST-1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU1"
    assert fetched.lines[0].qty == 2


def test_ac2_2_unknown_order_id_raises_not_found_error(service):
    with pytest.raises(NotFoundError):
        service.get_order("UNKNOWN-ID")

    with pytest.raises(NotFoundError):
        service.quote("UNKNOWN-ID")

    with pytest.raises(NotFoundError):
        service.allocate("UNKNOWN-ID")

    with pytest.raises(NotFoundError):
        service.cancel("UNKNOWN-ID")

    with pytest.raises(NotFoundError):
        service.ship("UNKNOWN-ID", date(2023, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list("UNKNOWN-ID")

    with pytest.raises(NotFoundError):
        service.return_items("UNKNOWN-ID", "SKU1", 1, date(2023, 1, 2))


# ============================================================================
# US3 - Price quote
# ============================================================================


def test_ac3_1_quote_subtotal_calculated_correctly(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(80.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(89.99)


def test_ac3_2_discount_at_qty_49_no_discount(service):
    order = service.create_order("C1", [("SKU1", 49)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(490.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(499.99)


def test_ac3_2_discount_at_qty_50_gets_10_percent_discount(service):
    order = service.create_order("C1", [("SKU5", 50)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(250.00)
    assert res["discount"] == pytest.approx(25.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(234.99)


def test_ac3_3_free_shipping_at_exactly_500_after_discount(service):
    order = service.create_order("C1", [("SKU4", 5)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(0.00)
    assert res["total"] == pytest.approx(500.00)


def test_ac3_3_standard_shipping_below_500_after_discount(service):
    order = service.create_order("C1", [("SKU4", 4), ("SKU2", 4)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(480.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(489.99)


def test_ac3_4_express_shipping_surcharge_below_and_above_free_threshold(service):
    exp1 = service.create_order("C1", [("SKU1", 2)], priority="EXPRESS")
    res1 = service.quote(exp1.order_id)
    assert res1["subtotal"] == pytest.approx(20.00)
    assert res1["discount"] == pytest.approx(0.00)
    assert res1["shipping"] == pytest.approx(24.99)
    assert res1["total"] == pytest.approx(44.99)

    exp2 = service.create_order("C1", [("SKU4", 5)], priority="EXPRESS")
    res2 = service.quote(exp2.order_id)
    assert res2["subtotal"] == pytest.approx(500.00)
    assert res2["discount"] == pytest.approx(0.00)
    assert res2["shipping"] == pytest.approx(15.00)
    assert res2["total"] == pytest.approx(515.00)


def test_ac3_5_total_formula_and_rounding(service):
    order = service.create_order("C1", [("SKU3", 1)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(15.50)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(25.49)


def test_ac3_6_quote_does_not_modify_order_or_stock(service):
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    order_before = service.get_order(order.order_id)

    res = service.quote(order.order_id)
    assert res["total"] == pytest.approx(59.99)

    order_after = service.get_order(order.order_id)
    assert order_after.status == "ALLOCATED"
    assert order_after == order_before
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 5


# ============================================================================
# US4 - Allocate stock
# ============================================================================


def test_ac4_1_allocate_allowed_for_new_and_backordered(service):
    order1 = service.create_order("C1", [("SKU1", 5)])
    res1 = service.allocate(order1.order_id)
    assert res1.status == "ALLOCATED"

    order2 = service.create_order("C2", [("SKU1", 20)])
    res2 = service.allocate(order2.order_id)
    assert res2.status == "BACKORDERED"

    res2_retry = service.allocate(order2.order_id)
    assert res2_retry.status == "BACKORDERED"


def test_ac4_1_allocate_raises_invalid_state_error_for_other_statuses(service):
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_success(service):
    order = service.create_order("C1", [("SKU1", 4), ("SKU2", 5)])
    res = service.allocate(order.order_id)

    assert res.status == "ALLOCATED"
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 6
    assert service.on_hand("SKU2") == 20
    assert service.available("SKU2") == 15


def test_ac4_3_allocate_allow_partial_false_insufficient_stock_reserves_nothing(service):
    blocker = service.create_order("C0", [("SKU3", 5)])
    service.allocate(blocker.order_id)

    order = service.create_order("C1", [("SKU3", 10)], priority="EXPRESS")
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 0
    assert service.available("SKU3") == 0


def test_ac4_4_allocate_allow_partial_true_reserves_partial_stock(service):
    order = service.create_order("C1", [("SKU1", 5), ("SKU3", 10)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 5
    assert res.lines[1].reserved == 5
    assert service.available("SKU1") == 5
    assert service.available("SKU3") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding(service):
    blocker = service.create_order("C0", [("SKU3", 3)])
    service.allocate(blocker.order_id)
    assert service.available("SKU3") == 2

    order = service.create_order("C1", [("SKU3", 5)])
    res1 = service.allocate(order.order_id, allow_partial=True)
    assert res1.status == "BACKORDERED"
    assert res1.lines[0].reserved == 2
    assert service.available("SKU3") == 0

    service.ship(blocker.order_id, date(2023, 1, 1))
    service.return_items(blocker.order_id, "SKU3", 3, date(2023, 1, 2))
    assert service.available("SKU3") == 3

    res2 = service.allocate(order.order_id)
    assert res2.status == "ALLOCATED"
    assert res2.lines[0].reserved == 5
    assert service.available("SKU3") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service):
    order = service.create_order("C1", [("SKU1", 3), ("SKU2", 5)])
    assert order.lines[0].reserved == 0
    assert order.lines[1].reserved == 0

    allocated = service.allocate(order.order_id)
    assert allocated.lines[0].reserved == 3
    assert allocated.lines[1].reserved == 5


# ============================================================================
# US5 - Cancel an order
# ============================================================================


def test_ac5_1_cancel_allowed_statuses(service):
    ord_new = service.create_order("C1", [("SKU1", 1)])
    c1 = service.cancel(ord_new.order_id)
    assert c1.status == "CANCELLED"

    ord_alloc = service.create_order("C2", [("SKU1", 1)])
    service.allocate(ord_alloc.order_id)
    c2 = service.cancel(ord_alloc.order_id)
    assert c2.status == "CANCELLED"

    ord_back = service.create_order("C3", [("SKU1", 50)])
    service.allocate(ord_back.order_id, allow_partial=True)
    c3 = service.cancel(ord_back.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(service):
    order = service.create_order("C1", [("SKU1", 6)])
    cancelled = service.cancel(order.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.available("SKU1") == 10
    assert service.on_hand("SKU1") == 10


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state_error(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)

    ord2 = service.create_order("C2", [("SKU1", 1)])
    service.cancel(ord2.order_id)
    with pytest.raises(InvalidStateError):
        service.cancel(ord2.order_id)


# ============================================================================
# US6 - Ship an order
# ============================================================================


def test_ac6_1_ship_only_allowed_for_allocated_status(service):
    new_ord = service.create_order("C1", [("SKU1", 1)])
    with pytest.raises(InvalidStateError):
        service.ship(new_ord.order_id, date(2023, 1, 1))

    back_ord = service.create_order("C2", [("SKU1", 50)])
    service.allocate(back_ord.order_id, allow_partial=True)
    with pytest.raises(InvalidStateError):
        service.ship(back_ord.order_id, date(2023, 1, 1))


def test_ac6_2_ship_reduces_on_hand_and_updates_order(service):
    order = service.create_order("C1", [("SKU1", 4)])
    service.allocate(order.order_id)
    assert service.available("SKU1") == 6
    assert service.on_hand("SKU1") == 10

    ship_date = date(2023, 5, 10)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6


# ============================================================================
# US7 - Pick list
# ============================================================================


def test_ac7_1_pick_list_only_allowed_for_allocated_status(service):
    order = service.create_order("C1", [("SKU1", 1)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU3", 1)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    assert len(plist) == 3
    assert plist[0] == {"sku": "SKU2", "zone": "A", "bin": "01", "qty": 3}
    assert plist[1] == {"sku": "SKU1", "zone": "A", "bin": "02", "qty": 2}
    assert plist[2] == {"sku": "SKU3", "zone": "B", "bin": "01", "qty": 1}


# ============================================================================
# US8 - Returns
# ============================================================================


def test_ac8_1_return_items_only_allowed_for_shipped_status(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 1, 5))


def test_ac8_2_return_within_30_days_accepted_day_31_raises_invalid_state_error(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    refund_within = service.return_items(order.order_id, "SKU1", 1, date(2023, 1, 30))
    assert refund_within == pytest.approx(10.00)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 1, 31))


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 1, 9))


def test_ac8_3_return_items_validation_sku_not_on_order(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, date(2023, 1, 5))


def test_ac8_3_return_items_validation_qty_zero_negative_or_exceeding(service):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, date(2023, 1, 5))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, date(2023, 1, 5))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, date(2023, 1, 5))


def test_ac8_3_multiple_partial_returns_allowed(service):
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    r1 = service.return_items(order.order_id, "SKU1", 2, date(2023, 1, 5))
    assert r1 == pytest.approx(20.00)

    r2 = service.return_items(order.order_id, "SKU1", 3, date(2023, 1, 10))
    assert r2 == pytest.approx(30.00)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 1, 15))


def test_ac8_4_restocks_on_hand_and_available(service):
    order = service.create_order("C1", [("SKU1", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 1, 1))

    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6

    service.return_items(order.order_id, "SKU1", 2, date(2023, 1, 5))

    assert service.on_hand("SKU1") == 8
    assert service.available("SKU1") == 8


def test_ac8_5_refund_calculation_regular_and_bulk_discount():
    catalog = [
        Product(sku="SKU1", name="Item 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Item 2", unit_price=20.0, zone="A", bin="02"),
    ]
    stock = {"SKU1": 100, "SKU2": 20}
    srv = OrderService(catalog=catalog, stock=stock)

    order = srv.create_order("C1", [("SKU1", 50), ("SKU2", 5)])
    srv.allocate(order.order_id)
    srv.ship(order.order_id, date(2023, 1, 1))

    refund_bulk = srv.return_items(order.order_id, "SKU1", 5, date(2023, 1, 5))
    assert refund_bulk == pytest.approx(45.00)

    refund_regular = srv.return_items(order.order_id, "SKU2", 2, date(2023, 1, 5))
    assert refund_regular == pytest.approx(40.00)


def test_ac8_6_validation_precedence_order(service):
    ord_alloc = service.create_order("C1", [("SKU1", 2)])
    service.allocate(ord_alloc.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(ord_alloc.order_id, "INVALID_SKU", -1, date(2023, 1, 1))

    ord_ship = service.create_order("C2", [("SKU1", 2)])
    service.allocate(ord_ship.order_id)
    service.ship(ord_ship.order_id, date(2023, 1, 10))

    with pytest.raises(InvalidStateError):
        service.return_items(ord_ship.order_id, "INVALID_SKU", -1, date(2023, 2, 20))

    with pytest.raises(ValidationError):
        service.return_items(ord_ship.order_id, "INVALID_SKU", -1, date(2023, 1, 5))

    with pytest.raises(ValidationError):
        service.return_items(ord_ship.order_id, "SKU1", -1, date(2023, 1, 12))
