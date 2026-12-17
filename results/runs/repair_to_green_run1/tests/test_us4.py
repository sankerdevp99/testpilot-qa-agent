from datetime import date, timedelta
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def catalog() -> list[Product]:
    return [
        Product(sku="SKU1", name="Widget", unit_price=10.0, zone="B", bin="02"),
        Product(sku="SKU2", name="Gadget", unit_price=20.0, zone="A", bin="01"),
        Product(sku="SKU3", name="Doohickey", unit_price=15.0, zone="A", bin="03"),
        Product(sku="BULK1", name="BulkItem", unit_price=12.0, zone="C", bin="01"),
    ]


@pytest.fixture
def stock_dict() -> dict[str, int]:
    return {
        "SKU1": 10,
        "SKU2": 15,
        "SKU3": 5,
        "BULK1": 100,
    }


@pytest.fixture
def service(catalog: list[Product], stock_dict: dict[str, int]) -> OrderService:
    return OrderService(catalog=catalog, stock=stock_dict)


# --- US1 - Create an order ---

def test_ac1_1_create_order_returns_new_status_and_sequential_id(service: OrderService):
    order1 = service.create_order("CUST1", [("SKU1", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"

    order2 = service.create_order("CUST2", [("SKU2", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_failed_create_order_does_not_consume_id(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("INVALID_SKU", 1)])

    order = service.create_order("CUST1", [("SKU1", 2)])
    assert order.order_id == "ORD-0001"


def test_ac1_2_merges_duplicate_skus_preserving_order(service: OrderService):
    lines = [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)]
    order = service.create_order("CUST1", lines)

    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 6
    assert order.lines[0].unit_price == pytest.approx(10.0)
    assert order.lines[1].sku == "SKU2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.0)


def test_ac1_3_qty_must_be_positive_int_rejects_zero(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 0.0)])  # type: ignore


def test_ac1_3_qty_must_be_positive_int_rejects_negative(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", -1)])


def test_ac1_3_qty_rejects_bool(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", True)])  # type: ignore


def test_ac1_4_rejects_sku_not_in_catalog(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("NON_EXISTENT", 1)])


def test_ac1_4_rejects_empty_lines(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [])


def test_ac1_4_allows_exactly_20_distinct_skus():
    cat = [Product(sku=f"S{i}", name=f"P{i}", unit_price=1.0, zone="A", bin="01") for i in range(20)]
    stk = {f"S{i}": 10 for i in range(20)}
    srv = OrderService(catalog=cat, stock=stk)
    lines = [(f"S{i}", 1) for i in range(20)]
    order = srv.create_order("CUST1", lines)
    assert len(order.lines) == 20


def test_ac1_4_rejects_more_than_20_distinct_skus():
    cat = [Product(sku=f"S{i}", name=f"P{i}", unit_price=1.0, zone="A", bin="01") for i in range(21)]
    stk = {f"S{i}": 10 for i in range(21)}
    srv = OrderService(catalog=cat, stock=stk)
    lines = [(f"S{i}", 1) for i in range(21)]
    with pytest.raises(ValidationError):
        srv.create_order("CUST1", lines)


def test_ac1_5_customer_id_strips_whitespace(service: OrderService):
    order = service.create_order("  C1  ", [("SKU1", 1)])
    assert order.customer_id == "C1"


def test_ac1_5_rejects_empty_or_whitespace_customer_id(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])
    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])


def test_ac1_6_valid_priorities_standard_and_express(service: OrderService):
    order1 = service.create_order("CUST1", [("SKU1", 1)], priority="STANDARD")
    assert order1.priority == "STANDARD"

    order2 = service.create_order("CUST1", [("SKU1", 1)], priority="EXPRESS")
    assert order2.priority == "EXPRESS"


def test_ac1_6_rejects_invalid_priority(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 1)], priority="URGENT")


def test_ac1_7_create_order_does_not_affect_stock(service: OrderService):
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10

    service.create_order("CUST1", [("SKU1", 5)])

    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10


def test_ac1_7_unknown_sku_on_hand_and_available_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN")
    with pytest.raises(ValidationError):
        service.available("UNKNOWN")


# --- US2 - Look up an order ---

def test_ac2_1_get_order_returns_created_order(service: OrderService):
    created = service.create_order("CUST1", [("SKU1", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == created.order_id
    assert fetched.customer_id == "CUST1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU1"
    assert fetched.lines[0].qty == 2


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", ship_date=date(2023, 1, 1))
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "SKU1", 1, return_date=date(2023, 1, 1))


# --- US3 - Price quote ---

def test_ac3_1_quote_subtotal_calculation(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 1)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(40.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(49.99)


def test_ac3_2_bulk_discount_at_qty_49_no_discount(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 49)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(490.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(499.99)


def test_ac3_2_bulk_discount_at_qty_50_applies_discount():
    cat = [Product(sku="LOW1", name="LowPrice", unit_price=2.0, zone="A", bin="01")]
    srv = OrderService(catalog=cat, stock={"LOW1": 100})
    order = srv.create_order("CUST1", [("LOW1", 50)])
    q = srv.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(100.0)
    assert q["discount"] == pytest.approx(10.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(99.99)


def test_ac3_3_standard_shipping_below_500_threshold():
    cat = [Product(sku="PRICED", name="Item", unit_price=499.99, zone="A", bin="01")]
    srv = OrderService(catalog=cat, stock={"PRICED": 10})
    order = srv.create_order("CUST1", [("PRICED", 1)])

    q = srv.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(499.99)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(509.98)


def test_ac3_3_standard_shipping_at_500_threshold_is_free():
    cat = [Product(sku="PRICED", name="Item", unit_price=20.0, zone="A", bin="01")]
    srv = OrderService(catalog=cat, stock={"PRICED": 50})
    order = srv.create_order("CUST1", [("PRICED", 25)])

    q = srv.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(0.0)
    assert q["total"] == pytest.approx(500.0)


def test_ac3_4_express_shipping_surcharge_below_threshold(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 1)], priority="EXPRESS")
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(10.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(24.99)
    assert q["total"] == pytest.approx(34.99)


def test_ac3_4_express_shipping_surcharge_at_threshold():
    cat = [Product(sku="PRICED", name="Item", unit_price=20.0, zone="A", bin="01")]
    srv = OrderService(catalog=cat, stock={"PRICED": 50})
    order = srv.create_order("CUST1", [("PRICED", 25)], priority="EXPRESS")

    q = srv.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(15.0)
    assert q["total"] == pytest.approx(515.0)


def test_ac3_5_total_calculation_and_rounding(service: OrderService):
    order = service.create_order("CUST1", [("BULK1", 60)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(720.0)
    assert q["discount"] == pytest.approx(72.0)
    assert q["shipping"] == pytest.approx(0.0)
    assert q["total"] == pytest.approx(648.0)


def test_ac3_6_quote_does_not_mutate_order_or_stock(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    service.quote(order.order_id)

    assert order.status == "NEW"
    assert service.available("SKU1") == 10
    assert service.on_hand("SKU1") == 10


# --- US4 - Allocate stock ---

def test_ac4_1_allocate_shipped_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_cancelled_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_already_allocated_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_success_reserves_stock_status_allocated(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    allocated_order = service.allocate(order.order_id)

    assert allocated_order.status == "ALLOCATED"
    assert allocated_order.lines[0].reserved == 4
    assert service.available("SKU1") == 6
    assert service.on_hand("SKU1") == 10


def test_ac4_3_allow_partial_false_insufficient_stock_reserves_nothing(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 20)])

    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU1") == 10


def test_ac4_4_allow_partial_true_reserves_partial_stock_sets_backordered(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 20)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 10
    assert service.available("SKU1") == 0


def test_ac4_4_allow_partial_true_with_zero_available_stock():
    cat = [Product(sku="SKU1", name="W", unit_price=10.0, zone="A", bin="01")]
    srv = OrderService(catalog=cat, stock={"SKU1": 0})
    order = srv.create_order("CUST1", [("SKU1", 5)])

    result = srv.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert srv.available("SKU1") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(service: OrderService):
    order1 = service.create_order("CUST1", [("SKU1", 8)])
    service.allocate(order1.order_id)

    order2 = service.create_order("CUST2", [("SKU1", 5)])
    partially_allocated = service.allocate(order2.order_id, allow_partial=True)

    assert partially_allocated.status == "BACKORDERED"
    assert partially_allocated.lines[0].reserved == 2
    assert service.available("SKU1") == 0

    service.ship(order1.order_id, ship_date=date(2023, 5, 1))
    service.return_items(order1.order_id, "SKU1", 3, return_date=date(2023, 5, 2))
    assert service.available("SKU1") == 3

    reallocated = service.allocate(order2.order_id)
    assert reallocated.status == "ALLOCATED"
    assert reallocated.lines[0].reserved == 5
    assert service.available("SKU1") == 0


def test_ac4_6_line_reserved_reflects_current_reservations(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4), ("SKU2", 7)])
    allocated_order = service.allocate(order.order_id)

    assert len(allocated_order.lines) == 2
    assert allocated_order.lines[0].sku == "SKU1"
    assert allocated_order.lines[0].reserved == 4
    assert allocated_order.lines[1].sku == "SKU2"
    assert allocated_order.lines[1].reserved == 7


# --- US5 - Cancel an order ---

def test_ac5_1_cancel_new_allocated_backordered_orders(service: OrderService):
    ord_new = service.create_order("C1", [("SKU1", 1)])
    c_new = service.cancel(ord_new.order_id)
    assert c_new.status == "CANCELLED"

    ord_alloc = service.create_order("C2", [("SKU1", 1)])
    service.allocate(ord_alloc.order_id)
    c_alloc = service.cancel(ord_alloc.order_id)
    assert c_alloc.status == "CANCELLED"

    ord_back = service.create_order("C3", [("SKU1", 20)])
    service.allocate(ord_back.order_id, allow_partial=True)
    c_back = service.cancel(ord_back.order_id)
    assert c_back.status == "CANCELLED"


def test_ac5_2_cancel_releases_reserved_stock(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    service.allocate(order.order_id)

    assert service.available("SKU1") == 6

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 6


def test_ac5_3_cancel_shipped_or_cancelled_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)

    order2 = service.create_order("CUST2", [("SKU1", 1)])
    service.cancel(order2.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(order2.order_id)


# --- US6 - Ship an order ---

def test_ac6_1_ship_allowed_only_for_allocated_orders(service: OrderService):
    order_new = service.create_order("CUST1", [("SKU1", 2)])

    with pytest.raises(InvalidStateError):
        service.ship(order_new.order_id, ship_date=date(2023, 5, 1))

    order_back = service.create_order("CUST2", [("SKU1", 20)])
    service.allocate(order_back.order_id, allow_partial=True)

    with pytest.raises(InvalidStateError):
        service.ship(order_back.order_id, ship_date=date(2023, 5, 1))


def test_ac6_2_ship_reduces_on_hand_and_releases_reservations(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 6

    ship_dt = date(2023, 5, 10)
    shipped_order = service.ship(order.order_id, ship_date=ship_dt)

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == ship_dt
    assert shipped_order.lines[0].reserved == 0
    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6


# --- US7 - Pick list ---

def test_ac7_1_pick_list_allowed_only_for_allocated_orders(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])

    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 3), ("SKU3", 1)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    assert plist == [
        {"sku": "SKU2", "zone": "A", "bin": "01", "qty": 3},
        {"sku": "SKU3", "zone": "A", "bin": "03", "qty": 1},
        {"sku": "SKU1", "zone": "B", "bin": "02", "qty": 2},
    ]


# --- US8 - Returns ---

def test_ac8_1_return_items_allowed_only_for_shipped_orders(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, return_date=date(2023, 5, 15))


def test_ac8_2_return_window_day_30_accepted(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    ship_dt = date(2023, 5, 1)
    service.ship(order.order_id, ship_date=ship_dt)

    ret_dt_30 = ship_dt + timedelta(days=29)
    refund = service.return_items(order.order_id, "SKU1", 1, return_date=ret_dt_30)
    assert refund == pytest.approx(10.0)


def test_ac8_2_return_window_day_31_rejected(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    ship_dt = date(2023, 5, 1)
    service.ship(order.order_id, ship_date=ship_dt)

    ret_dt_31 = ship_dt + timedelta(days=31)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, return_date=ret_dt_31)


def test_ac8_2_return_date_before_shipped_on_rejected(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    ship_dt = date(2023, 5, 10)
    service.ship(order.order_id, ship_date=ship_dt)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, return_date=date(2023, 5, 9))


def test_ac8_3_return_items_sku_not_on_order_rejected(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, return_date=date(2023, 5, 2))


def test_ac8_3_return_items_qty_zero_or_negative_rejected(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, return_date=date(2023, 5, 2))
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, return_date=date(2023, 5, 2))


def test_ac8_3_return_items_qty_exceeds_shipped_rejected(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, return_date=date(2023, 5, 2))


def test_ac8_3_return_items_multiple_partial_returns_allowed(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    refund1 = service.return_items(order.order_id, "SKU1", 2, return_date=date(2023, 5, 2))
    assert refund1 == pytest.approx(20.0)

    refund2 = service.return_items(order.order_id, "SKU1", 3, return_date=date(2023, 5, 3))
    assert refund2 == pytest.approx(30.0)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, return_date=date(2023, 5, 4))


def test_ac8_4_return_items_increases_on_hand_and_available(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6

    service.return_items(order.order_id, "SKU1", 2, return_date=date(2023, 5, 5))

    assert service.on_hand("SKU1") == 8
    assert service.available("SKU1") == 8


def test_ac8_5_return_refund_calculation_with_bulk_discount(service: OrderService):
    order = service.create_order("CUST1", [("BULK1", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    refund = service.return_items(order.order_id, "BULK1", 10, return_date=date(2023, 5, 5))
    assert refund == pytest.approx(108.0)


def test_ac8_6_return_items_check_order_precedence(service: OrderService):
    order_new = service.create_order("CUST1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(order_new.order_id, "SKU2", 99, return_date=date(2020, 1, 1))

    order_shipped = service.create_order("CUST2", [("SKU1", 2)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "SKU1", 1, return_date=date(2023, 4, 30))

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "SKU_INVALID", 999, return_date=date(2023, 5, 5))
