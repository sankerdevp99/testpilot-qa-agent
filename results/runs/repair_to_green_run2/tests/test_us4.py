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
        Product(sku="SKU-1", name="Widget A", unit_price=10.0, zone="B", bin="02"),
        Product(sku="SKU-2", name="Widget B", unit_price=20.0, zone="A", bin="01"),
        Product(sku="SKU-3", name="Widget C", unit_price=30.0, zone="A", bin="05"),
        Product(sku="SKU-BULK", name="Bulk Item", unit_price=15.0, zone="C", bin="01"),
    ]


@pytest.fixture
def service(catalog: list[Product]) -> OrderService:
    stock = {"SKU-1": 10, "SKU-2": 5, "SKU-3": 0, "SKU-BULK": 100}
    return OrderService(catalog=catalog, stock=stock)


# --- US1 Tests ---

def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service: OrderService):
    order1 = service.create_order("C1", [("SKU-1", 1)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"

    # A rejected request does not consume an ID
    with pytest.raises(ValidationError):
        service.create_order("C1", [("INVALID-SKU", 1)])

    order2 = service.create_order("C2", [("SKU-2", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_2_merge_duplicate_skus_and_copy_unit_price(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 2), ("SKU-2", 3), ("SKU-1", 4)])
    assert len(order.lines) == 2

    assert order.lines[0].sku == "SKU-1"
    assert order.lines[0].qty == 6
    assert order.lines[0].unit_price == pytest.approx(10.0)

    assert order.lines[1].sku == "SKU-2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.0)


def test_ac1_3_qty_negative_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-1", -5)])


def test_ac1_3_qty_bool_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-1", True)])  # type: ignore

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-1", False)])  # type: ignore


def test_ac1_4_catalog_sku_and_lines_limit_validation():
    products = [
        Product(sku=f"SKU-{i}", name=f"P{i}", unit_price=5.0, zone="Z", bin=f"{i:02d}")
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=products, stock={p.sku: 100 for p in products})

    # Unknown SKU
    with pytest.raises(ValidationError):
        svc.create_order("C1", [("UNKNOWN-SKU", 1)])

    # Empty lines
    with pytest.raises(ValidationError):
        svc.create_order("C1", [])

    # Exactly 20 distinct SKUs allowed
    lines_20 = [(f"SKU-{i}", 1) for i in range(1, 21)]
    order_20 = svc.create_order("C1", lines_20)
    assert len(order_20.lines) == 20

    # More than 20 distinct SKUs raises ValidationError
    lines_21 = [(f"SKU-{i}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("C1", lines_21)


def test_ac1_5_customer_id_stripping_and_validation(service: OrderService):
    order = service.create_order("  C100  ", [("SKU-1", 1)])
    assert order.customer_id == "C100"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-1", 1)])


def test_ac1_6_priority_validation(service: OrderService):
    order_std = service.create_order("C1", [("SKU-1", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU-1", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-1", 1)], priority="URGENT")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService):
    assert service.available("SKU-1") == 10
    assert service.on_hand("SKU-1") == 10

    service.create_order("C1", [("SKU-1", 5)])

    assert service.available("SKU-1") == 10
    assert service.on_hand("SKU-1") == 10


# --- US2 Tests ---

def test_ac2_1_get_order_returns_created_order(service: OrderService):
    created = service.create_order("C1", [("SKU-1", 3)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == created.order_id
    assert fetched.customer_id == "C1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU-1"
    assert fetched.lines[0].qty == 3


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService):
    bad_id = "ORD-9999"

    with pytest.raises(NotFoundError):
        service.get_order(bad_id)

    with pytest.raises(NotFoundError):
        service.quote(bad_id)

    with pytest.raises(NotFoundError):
        service.allocate(bad_id)

    with pytest.raises(NotFoundError):
        service.cancel(bad_id)

    with pytest.raises(NotFoundError):
        service.ship(bad_id, ship_date=date(2025, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(bad_id)

    with pytest.raises(NotFoundError):
        service.return_items(bad_id, "SKU-1", 1, return_date=date(2025, 1, 1))


# --- US3 Tests ---

def test_ac3_1_quote_subtotal_calculation(service: OrderService):
    # SKU-1: 2 * 10.0 = 20.0; SKU-2: 1 * 20.0 = 20.0; subtotal = 40.0
    order = service.create_order("C1", [("SKU-1", 2), ("SKU-2", 1)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(40.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(49.99)


def test_ac3_2_bulk_discount_boundary_49_units(service: OrderService):
    # Qty 49 of SKU-1 ($10.0): subtotal = 490.00, discount = 0.00
    order_49 = service.create_order("C1", [("SKU-1", 49)])
    q_49 = service.quote(order_49.order_id)
    assert q_49["subtotal"] == pytest.approx(490.00)
    assert q_49["discount"] == pytest.approx(0.00)
    assert q_49["shipping"] == pytest.approx(9.99)
    assert q_49["total"] == pytest.approx(499.99)


def test_ac3_2_bulk_discount_at_exactly_50_units(service: OrderService):
    # Qty 50 of SKU-1 ($10.0): subtotal = 500.00, 10% discount = 50.00, net = 450.00 (< 500 -> shipping 9.99)
    order_50 = service.create_order("C1", [("SKU-1", 50)])
    q_50 = service.quote(order_50.order_id)
    assert q_50["subtotal"] == pytest.approx(500.00)
    assert q_50["discount"] == pytest.approx(50.00)
    assert q_50["shipping"] == pytest.approx(9.99)
    assert q_50["total"] == pytest.approx(459.99)


def test_ac3_3_free_shipping_threshold_boundary_below_and_above(service: OrderService):
    # Post-discount = 490.00 < 500 -> shipping = 9.99
    order_a = service.create_order("C1", [("SKU-1", 49)])
    q_a = service.quote(order_a.order_id)
    assert q_a["shipping"] == pytest.approx(9.99)

    # Subtotal = 750.00, Discount = 75.00 -> Post-discount = 675.00 >= 500 -> free shipping
    order_b = service.create_order("C1", [("SKU-BULK", 50)])
    q_b = service.quote(order_b.order_id)
    assert q_b["shipping"] == pytest.approx(0.00)


def test_ac3_3_free_shipping_threshold_exactly_500(service: OrderService):
    # SKU-BULK (15.0) qty 20 (subtotal 300) + SKU-2 (20.0) qty 10 (subtotal 200)
    # subtotal = 500.00, discount = 0.00, post-discount = 500.00 -> free shipping (0.00)
    order = service.create_order("C1", [("SKU-BULK", 20), ("SKU-2", 10)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(0.00)
    assert q["total"] == pytest.approx(500.00)


def test_ac3_4_express_shipping_surcharge(service: OrderService):
    # EXPRESS order with post-discount < 500: 9.99 + 15.00 = 24.99
    order_std = service.create_order("C1", [("SKU-1", 10)], priority="EXPRESS")
    q_std = service.quote(order_std.order_id)
    assert q_std["shipping"] == pytest.approx(24.99)

    # EXPRESS order with post-discount >= 500: 0.00 + 15.00 = 15.00
    order_free = service.create_order("C1", [("SKU-BULK", 50)], priority="EXPRESS")
    q_free = service.quote(order_free.order_id)
    assert q_free["shipping"] == pytest.approx(15.00)


def test_ac3_5_quote_total_and_rounding(service: OrderService):
    # SKU-1 qty 10, EXPRESS:
    # subtotal = 100.00, discount = 0.00, subtotal-discount = 100.00 (<500)
    # shipping = 9.99 + 15.00 = 24.99
    # total = 100.00 - 0.00 + 24.99 = 124.99
    order = service.create_order("C1", [("SKU-1", 10)], priority="EXPRESS")
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(100.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(24.99)
    assert q["total"] == pytest.approx(124.99)


def test_ac3_6_quote_does_not_mutate_order_or_stock(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 5)])
    service.quote(order.order_id)

    assert service.get_order(order.order_id).status == "NEW"
    assert service.available("SKU-1") == 10


# --- US4 Tests ---

def test_ac4_1_allocate_allowed_only_in_new_or_backordered(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    service.ship(order.order_id, ship_date=date(2025, 1, 15))
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_success(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    updated_order = service.allocate(order.order_id)

    assert updated_order.status == "ALLOCATED"
    assert service.available("SKU-1") == 6
    assert service.on_hand("SKU-1") == 10
    assert updated_order.lines[0].reserved == 4


def test_ac4_3_full_allocation_failure_sets_backordered(service: OrderService):
    # Available stock: SKU-1 = 10, SKU-2 = 5
    # Order requires SKU-1 = 15, SKU-2 = 10 -> allow_partial=False means nothing reserved
    order = service.create_order("C1", [("SKU-1", 15), ("SKU-2", 10)], priority="EXPRESS")
    updated_order = service.allocate(order.order_id, allow_partial=False)

    assert updated_order.status == "BACKORDERED"
    assert updated_order.lines[0].sku == "SKU-1"
    assert updated_order.lines[0].reserved == 0
    assert updated_order.lines[1].sku == "SKU-2"
    assert updated_order.lines[1].reserved == 0
    assert service.available("SKU-1") == 10
    assert service.available("SKU-2") == 5


def test_ac4_4_partial_allocation_reserves_min_available_and_outstanding(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 15), ("SKU-2", 10)])
    updated_order = service.allocate(order.order_id, allow_partial=True)

    assert updated_order.status == "BACKORDERED"
    assert updated_order.lines[0].sku == "SKU-1"
    assert updated_order.lines[0].reserved == 10
    assert updated_order.lines[1].sku == "SKU-2"
    assert updated_order.lines[1].reserved == 5
    assert service.available("SKU-1") == 0
    assert service.available("SKU-2") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(catalog: list[Product]):
    svc = OrderService(catalog=catalog, stock={"SKU-1": 10})

    o1 = svc.create_order("C_TEMP", [("SKU-1", 6)])
    svc.allocate(o1.order_id)

    o2 = svc.create_order("C_MAIN", [("SKU-1", 10)])
    svc.allocate(o2.order_id, allow_partial=True)
    assert svc.get_order(o2.order_id).lines[0].reserved == 4

    svc.ship(o1.order_id, ship_date=date(2025, 1, 10))
    svc.return_items(o1.order_id, "SKU-1", 6, return_date=date(2025, 1, 11))
    assert svc.available("SKU-1") == 6

    reallocated_o2 = svc.allocate(o2.order_id)
    assert reallocated_o2.status == "ALLOCATED"
    assert reallocated_o2.lines[0].reserved == 10
    assert svc.available("SKU-1") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 3), ("SKU-2", 10)])
    updated_order = service.allocate(order.order_id, allow_partial=True)

    lines = updated_order.lines
    assert lines[0].sku == "SKU-1"
    assert lines[0].qty == 3
    assert lines[0].reserved == 3

    assert lines[1].sku == "SKU-2"
    assert lines[1].qty == 10
    assert lines[1].reserved == 5


# --- US5 Tests ---

def test_ac5_1_cancel_new_allocated_backordered_orders(service: OrderService):
    # Cancel NEW
    o1 = service.create_order("C1", [("SKU-1", 2)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    # Cancel ALLOCATED
    o2 = service.create_order("C1", [("SKU-1", 2)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    # Cancel BACKORDERED
    o3 = service.create_order("C1", [("SKU-1", 20)])
    service.allocate(o3.order_id, allow_partial=True)
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.on_hand("SKU-1") == 10
    assert service.available("SKU-1") == 10


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state_error(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 10))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)

    order2 = service.create_order("C1", [("SKU-1", 2)])
    service.cancel(order2.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(order2.order_id)


# --- US6 Tests ---

def test_ac6_1_ship_only_allocated_orders(service: OrderService):
    o_new = service.create_order("C1", [("SKU-1", 1)])
    with pytest.raises(InvalidStateError):
        service.ship(o_new.order_id, ship_date=date(2025, 1, 10))

    o_back = service.create_order("C1", [("SKU-1", 100)])
    service.allocate(o_back.order_id, allow_partial=True)
    with pytest.raises(InvalidStateError):
        service.ship(o_back.order_id, ship_date=date(2025, 1, 10))


def test_ac6_2_ship_reduces_on_hand_and_releases_reservations(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    assert service.available("SKU-1") == 6
    assert service.on_hand("SKU-1") == 10

    ship_d = date(2025, 1, 15)
    shipped = service.ship(order.order_id, ship_date=ship_d)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_d
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("SKU-1") == 6
    assert service.available("SKU-1") == 6


# --- US7 Tests ---

def test_ac7_1_pick_list_only_allocated_orders(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 2)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService):
    # Catalog zones/bins: SKU-1 (zone B, bin 02), SKU-2 (zone A, bin 01), SKU-BULK (zone C, bin 01)
    order = service.create_order("C1", [("SKU-1", 2), ("SKU-2", 3), ("SKU-BULK", 1)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert len(plist) == 3

    # Sorted by zone then bin:
    # 1. SKU-2: zone "A", bin "01"
    # 2. SKU-1: zone "B", bin "02"
    # 3. SKU-BULK: zone "C", bin "01"
    assert plist[0] == {"sku": "SKU-2", "zone": "A", "bin": "01", "qty": 3}
    assert plist[1] == {"sku": "SKU-1", "zone": "B", "bin": "02", "qty": 2}
    assert plist[2] == {"sku": "SKU-BULK", "zone": "C", "bin": "01", "qty": 1}


# --- US8 Tests ---

def test_ac8_1_return_items_only_shipped_orders(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 2)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-1", 1, return_date=date(2025, 1, 10))


def test_ac8_2_return_window_boundary_day_30_and_day_31(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 1)
    service.ship(order.order_id, ship_date=ship_d)

    # Date before shipped_on -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 1, return_date=date(2024, 12, 31))

    # Day 30 -> Accepted
    refund = service.return_items(order.order_id, "SKU-1", 1, return_date=ship_d + timedelta(days=30))
    assert refund == pytest.approx(10.00)

    # Day 31 -> Window closed, raises InvalidStateError
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-1", 1, return_date=ship_d + timedelta(days=31))


def test_ac8_3_return_invalid_sku_or_qty(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 1))

    # SKU not on order
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-2", 1, return_date=date(2025, 1, 5))

    # Qty < 1
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 0, return_date=date(2025, 1, 5))

    # Qty > shipped qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 5, return_date=date(2025, 1, 5))

    # Multiple partial returns
    service.return_items(order.order_id, "SKU-1", 2, return_date=date(2025, 1, 5))
    service.return_items(order.order_id, "SKU-1", 2, return_date=date(2025, 1, 6))

    # Exceeding cumulative shipped qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-1", 1, return_date=date(2025, 1, 7))


def test_ac8_4_returned_units_restock_on_hand_and_available(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 1))

    assert service.on_hand("SKU-1") == 6
    assert service.available("SKU-1") == 6

    service.return_items(order.order_id, "SKU-1", 2, return_date=date(2025, 1, 5))

    assert service.on_hand("SKU-1") == 8
    assert service.available("SKU-1") == 8


def test_ac8_5_return_refund_calculation_and_no_shipping(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4), ("SKU-BULK", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 1))

    # Standard item return: 2 * 10.0 = 20.00
    refund1 = service.return_items(order.order_id, "SKU-1", 2, return_date=date(2025, 1, 5))
    assert refund1 == pytest.approx(20.00)

    # Bulk item return (line qty >= 50, 10% bulk discount applied): 10 * 15.0 * 0.9 = 135.00
    refund2 = service.return_items(order.order_id, "SKU-BULK", 10, return_date=date(2025, 1, 5))
    assert refund2 == pytest.approx(135.00)


def test_ac8_6_return_checks_order(service: OrderService):
    # Checks happen in order: status, dates, SKU, quantity

    # 1. Status check first: Order in NEW status with bad date, bad SKU, bad qty -> raises InvalidStateError
    o_new = service.create_order("C1", [("SKU-1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(o_new.order_id, "UNKNOWN", -1, return_date=date(2020, 1, 1))

    # 2. Date check second: Order is SHIPPED, return_date > return window -> raises InvalidStateError (date check before SKU check)
    o_shipped = service.create_order("C1", [("SKU-1", 2)])
    service.allocate(o_shipped.order_id)
    service.ship(o_shipped.order_id, ship_date=date(2025, 1, 1))
    with pytest.raises(InvalidStateError):
        service.return_items(o_shipped.order_id, "UNKNOWN", -1, return_date=date(2025, 3, 1))

    # 3. SKU check third: Valid date, but bad SKU -> raises ValidationError (SKU check before qty check)
    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "UNKNOWN", -1, return_date=date(2025, 1, 10))

    # 4. Quantity check fourth: Valid status, date, SKU, but bad qty -> raises ValidationError
    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "SKU-1", -1, return_date=date(2025, 1, 10))


# --- Stock Helper Tests ---

def test_stock_helpers_unknown_sku_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN")

    with pytest.raises(ValidationError):
        service.available("UNKNOWN")
