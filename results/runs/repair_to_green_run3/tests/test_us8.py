from datetime import date, timedelta
import pytest
from orders import (
    OrderService,
    Product,
    ValidationError,
    NotFoundError,
    InvalidStateError,
)


@pytest.fixture
def service():
    catalog = [
        Product(sku="SKU1", name="Product 1", unit_price=10.0, zone="B", bin="02"),
        Product(sku="SKU2", name="Product 2", unit_price=25.5, zone="A", bin="05"),
        Product(sku="SKU3", name="Product 3", unit_price=100.0, zone="A", bin="01"),
    ]
    for i in range(4, 26):
        catalog.append(
            Product(
                sku=f"SKU{i}",
                name=f"Product {i}",
                unit_price=1.0,
                zone="C",
                bin=f"{i:02d}",
            )
        )

    stock = {
        "SKU1": 100,
        "SKU2": 50,
        "SKU3": 10,
    }
    for i in range(4, 26):
        stock[f"SKU{i}"] = 100

    return OrderService(catalog=catalog, stock=stock)


# --- US1: Create an order ---

def test_ac1_1_create_order_returns_new_order_sequential_ids(service):
    order1 = service.create_order("CUST1", [("SKU1", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"
    assert order1.customer_id == "CUST1"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    order2 = service.create_order("CUST2", [("SKU2", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_merge_duplicate_skus_and_preserve_order_and_unit_price(service):
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)])
    assert len(order.lines) == 2

    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 6
    assert order.lines[0].unit_price == 10.0

    assert order.lines[1].sku == "SKU2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == 25.5


def test_ac1_3_qty_must_be_int_gte_1(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 0)])

    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", -1)])

    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 2.5)])


def test_ac1_4_sku_not_in_catalog_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("UNKNOWN_SKU", 1)])


def test_ac1_4_empty_lines_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [])


def test_ac1_4_max_20_distinct_skus_boundary(service):
    valid_lines = [(f"SKU{i}", 1) for i in range(1, 21)]
    order = service.create_order("CUST1", valid_lines)
    assert len(order.lines) == 20

    invalid_lines = [(f"SKU{i}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        service.create_order("CUST1", invalid_lines)


def test_ac1_4_on_hand_available_invalid_sku_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.on_hand("NON_EXISTENT_SKU")

    with pytest.raises(ValidationError):
        service.available("NON_EXISTENT_SKU")


def test_ac1_5_customer_id_stripped_and_non_empty(service):
    order = service.create_order("  C1  ", [("SKU1", 1)])
    assert order.customer_id == "C1"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])


def test_ac1_6_priority_must_be_standard_or_express(service):
    order_std = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="URGENT")


def test_ac1_7_create_order_does_not_reserve_stock(service):
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100

    service.create_order("C1", [("SKU1", 10)])

    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100


# --- US2: Look up an order ---

def test_ac2_1_get_order_returns_created_order(service):
    created = service.create_order("  CUST1 ", [("SKU1", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "CUST1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU1"
    assert fetched.lines[0].qty == 2


def test_ac2_2_unknown_order_id_raises_not_found_error_all_methods(service):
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
        service.ship(unknown_id, date(2023, 10, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(unknown_id)

    with pytest.raises(NotFoundError):
        service.return_items(unknown_id, "SKU1", 1, date(2023, 10, 15))


# --- US3: Price quote ---

def test_ac3_1_quote_subtotal_calculation(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 4)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(122.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(131.99)


def test_ac3_2_bulk_discount_at_boundary_49_and_50(service):
    order_49 = service.create_order("C1", [("SKU4", 49)])
    quote_49 = service.quote(order_49.order_id)
    assert quote_49["subtotal"] == pytest.approx(49.00)
    assert quote_49["discount"] == pytest.approx(0.00)
    assert quote_49["shipping"] == pytest.approx(9.99)
    assert quote_49["total"] == pytest.approx(58.99)

    order_50 = service.create_order("C1", [("SKU4", 50)])
    quote_50 = service.quote(order_50.order_id)
    assert quote_50["subtotal"] == pytest.approx(50.00)
    assert quote_50["discount"] == pytest.approx(5.00)
    assert quote_50["shipping"] == pytest.approx(9.99)
    assert quote_50["total"] == pytest.approx(54.99)


def test_ac3_3_free_shipping_threshold_500(service):
    order_below = service.create_order("C1", [("SKU3", 4), ("SKU2", 3)])
    quote_below = service.quote(order_below.order_id)
    assert quote_below["subtotal"] == pytest.approx(476.50)
    assert quote_below["discount"] == pytest.approx(0.00)
    assert quote_below["shipping"] == pytest.approx(9.99)
    assert quote_below["total"] == pytest.approx(486.49)

    order_exact = service.create_order("C1", [("SKU3", 5)])
    quote_exact = service.quote(order_exact.order_id)
    assert quote_exact["subtotal"] == pytest.approx(500.00)
    assert quote_exact["discount"] == pytest.approx(0.00)
    assert quote_exact["shipping"] == pytest.approx(0.00)
    assert quote_exact["total"] == pytest.approx(500.00)

    order_above = service.create_order("C1", [("SKU3", 6)])
    quote_above = service.quote(order_above.order_id)
    assert quote_above["subtotal"] == pytest.approx(600.00)
    assert quote_above["discount"] == pytest.approx(0.00)
    assert quote_above["shipping"] == pytest.approx(0.00)
    assert quote_above["total"] == pytest.approx(600.00)


def test_ac3_4_express_shipping_surcharge(service):
    order_std_fee = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    quote_std = service.quote(order_std_fee.order_id)
    assert quote_std["shipping"] == pytest.approx(24.99)

    order_free_fee = service.create_order("C1", [("SKU3", 5)], priority="EXPRESS")
    quote_free = service.quote(order_free_fee.order_id)
    assert quote_free["shipping"] == pytest.approx(15.00)


def test_ac3_5_quote_rounding_and_total_calculation(service):
    order = service.create_order("C1", [("SKU2", 3)])
    quote_res = service.quote(order.order_id)

    assert quote_res["subtotal"] == pytest.approx(76.50)
    assert quote_res["discount"] == pytest.approx(0.00)
    assert quote_res["shipping"] == pytest.approx(9.99)
    assert quote_res["total"] == pytest.approx(86.49)


def test_ac3_6_quote_allowed_in_any_status_and_no_side_effects(service):
    order = service.create_order("C1", [("SKU1", 10)])
    q1 = service.quote(order.order_id)
    assert q1["total"] == pytest.approx(109.99)

    service.allocate(order.order_id)
    q2 = service.quote(order.order_id)
    assert q2["total"] == pytest.approx(109.99)

    service.ship(order.order_id, date(2023, 10, 1))
    q3 = service.quote(order.order_id)
    assert q3["total"] == pytest.approx(109.99)

    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90


# --- US4: Allocate stock ---

def test_ac4_1_allocate_only_new_or_backordered(service):
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    service.ship(order.order_id, date(2023, 10, 1))
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    canc_order = service.create_order("C2", [("SKU1", 1)])
    service.cancel(canc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(canc_order.order_id)


def test_ac4_2_allocate_full_stock_covers_all_lines(service):
    order = service.create_order("C1", [("SKU1", 20)])
    assert service.available("SKU1") == 100
    assert service.on_hand("SKU1") == 100

    allocated = service.allocate(order.order_id)
    assert allocated.status == "ALLOCATED"
    assert allocated.lines[0].reserved == 20
    assert service.available("SKU1") == 80
    assert service.on_hand("SKU1") == 100


def test_ac4_3_allocate_no_partial_insufficient_stock_reserves_nothing(service):
    order = service.create_order("C1", [("SKU3", 15)])
    assert service.available("SKU3") == 10

    allocated = service.allocate(order.order_id, allow_partial=False)
    assert allocated.status == "BACKORDERED"
    assert allocated.lines[0].reserved == 0
    assert service.available("SKU3") == 10


def test_ac4_4_allocate_allow_partial_reserves_min_available(service):
    order = service.create_order("C1", [("SKU3", 15)])
    assert service.available("SKU3") == 10

    allocated = service.allocate(order.order_id, allow_partial=True)
    assert allocated.status == "BACKORDERED"
    assert allocated.lines[0].reserved == 10
    assert service.available("SKU3") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding(service):
    bo_order = service.create_order("C1", [("SKU2", 10), ("SKU3", 15)])
    service.allocate(bo_order.order_id, allow_partial=True)

    fetched = service.get_order(bo_order.order_id)
    assert fetched.status == "BACKORDERED"
    assert fetched.lines[0].reserved == 10
    assert fetched.lines[1].reserved == 10

    reallocated = service.allocate(bo_order.order_id, allow_partial=True)
    assert reallocated.status == "BACKORDERED"
    assert reallocated.lines[0].reserved == 10
    assert reallocated.lines[1].reserved == 10


def test_ac4_6_line_reserved_field_reflects_current_reservation(service):
    order = service.create_order("C1", [("SKU1", 10), ("SKU2", 5)])
    service.allocate(order.order_id)
    updated = service.get_order(order.order_id)

    assert updated.lines[0].reserved == 10
    assert updated.lines[1].reserved == 5


# --- US5: Cancel an order ---

def test_ac5_1_cancel_new_allocated_backordered_orders(service):
    o_new = service.create_order("C1", [("SKU1", 1)])
    assert service.cancel(o_new.order_id).status == "CANCELLED"

    o_alloc = service.create_order("C2", [("SKU1", 1)])
    service.allocate(o_alloc.order_id)
    assert service.cancel(o_alloc.order_id).status == "CANCELLED"

    o_back = service.create_order("C3", [("SKU3", 15)])
    service.allocate(o_back.order_id, allow_partial=False)
    assert service.cancel(o_back.order_id).status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(service):
    order = service.create_order("C1", [("SKU1", 20)])
    service.allocate(order.order_id)

    assert service.available("SKU1") == 80
    assert service.on_hand("SKU1") == 100

    cancelled = service.cancel(order.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.on_hand("SKU1") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(service):
    shipped_order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(shipped_order.order_id)
    service.ship(shipped_order.order_id, date(2023, 10, 1))

    with pytest.raises(InvalidStateError):
        service.cancel(shipped_order.order_id)

    canc_order = service.create_order("C2", [("SKU1", 5)])
    service.cancel(canc_order.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(canc_order.order_id)


# --- US6: Ship an order ---

def test_ac6_1_ship_only_allocated_orders(service):
    new_order = service.create_order("C1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.ship(new_order.order_id, date(2023, 10, 1))

    back_order = service.create_order("C2", [("SKU3", 15)])
    service.allocate(back_order.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.ship(back_order.order_id, date(2023, 10, 1))

    canc_order = service.create_order("C3", [("SKU1", 5)])
    service.cancel(canc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(canc_order.order_id, date(2023, 10, 1))


def test_ac6_2_ship_reduces_on_hand_releases_reserved(service):
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 90

    shipped = service.ship(order.order_id, date(2023, 10, 1))
    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == date(2023, 10, 1)
    assert shipped.lines[0].reserved == 0

    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90


# --- US7: Pick list ---

def test_ac7_1_pick_list_only_allocated_orders(service):
    new_order = service.create_order("C1", [("SKU1", 1)])
    with pytest.raises(InvalidStateError):
        service.pick_list(new_order.order_id)

    shipped_order = service.create_order("C2", [("SKU1", 1)])
    service.allocate(shipped_order.order_id)
    service.ship(shipped_order.order_id, date(2023, 10, 1))
    with pytest.raises(InvalidStateError):
        service.pick_list(shipped_order.order_id)


def test_ac7_2_pick_list_structure_and_sorting(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU3", 1)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert plist == [
        {"sku": "SKU3", "zone": "A", "bin": "01", "qty": 1},
        {"sku": "SKU2", "zone": "A", "bin": "05", "qty": 3},
        {"sku": "SKU1", "zone": "B", "bin": "02", "qty": 2},
    ]


# --- US8: Returns ---

def test_ac8_1_return_items_shipped_order(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(order.order_id, "SKU1", 2, date(2023, 10, 15))

    assert refund == pytest.approx(20.00)
    updated_order = service.get_order(order.order_id)
    assert updated_order.lines[0].returned == 2


def test_ac8_1_return_items_non_shipped_order_raises_invalid_state(service):
    new_order = service.create_order("CUST1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(new_order.order_id, "SKU1", 1, date(2023, 10, 15))

    alloc_order = service.create_order("CUST2", [("SKU1", 2)])
    service.allocate(alloc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(alloc_order.order_id, "SKU1", 1, date(2023, 10, 15))

    back_order = service.create_order("CUST3", [("SKU3", 15)])
    service.allocate(back_order.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.return_items(back_order.order_id, "SKU3", 1, date(2023, 10, 15))

    canc_order = service.create_order("CUST4", [("SKU1", 2)])
    service.cancel(canc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(canc_order.order_id, "SKU1", 1, date(2023, 10, 15))


def test_ac8_2_return_items_day_30_accepted_day_31_raises_invalid_state(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    ship_dt = date(2023, 10, 1)
    service.ship(order.order_id, ship_dt)

    day_30 = ship_dt + timedelta(days=29)
    refund = service.return_items(order.order_id, "SKU1", 1, day_30)
    assert refund == pytest.approx(10.00)

    day_31 = ship_dt + timedelta(days=30)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, day_31)


def test_ac8_2_return_items_before_shipped_on_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 5))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 10, 4))


def test_ac8_3_partial_returns_up_to_total_shipped(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund1 = service.return_items(order.order_id, "SKU1", 2, date(2023, 10, 10))
    assert refund1 == pytest.approx(20.00)
    assert service.get_order(order.order_id).lines[0].returned == 2

    refund2 = service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 11))
    assert refund2 == pytest.approx(30.00)
    assert service.get_order(order.order_id).lines[0].returned == 5


def test_ac8_3_return_qty_exceeding_shipped_minus_returned_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 6, date(2023, 10, 10))

    service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 11))


def test_ac8_3_return_sku_not_in_order_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, date(2023, 10, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "UNKNOWN_SKU", 1, date(2023, 10, 10))


def test_ac8_3_return_invalid_qty_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, date(2023, 10, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, date(2023, 10, 10))


def test_ac8_4_returned_items_increment_on_hand_and_available(service):
    order = service.create_order("CUST1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90

    service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 15))

    assert service.on_hand("SKU1") == 93
    assert service.available("SKU1") == 93


def test_ac8_5_refund_calculation_bulk_discount_and_no_discount(service):
    order_bulk = service.create_order("CUST1", [("SKU1", 50)], priority="EXPRESS")
    service.allocate(order_bulk.order_id)
    service.ship(order_bulk.order_id, date(2023, 10, 1))

    refund_bulk = service.return_items(order_bulk.order_id, "SKU1", 5, date(2023, 10, 10))
    assert refund_bulk == pytest.approx(45.00)

    order_std = service.create_order("CUST2", [("SKU2", 10)])
    service.allocate(order_std.order_id)
    service.ship(order_std.order_id, date(2023, 10, 1))

    refund_std = service.return_items(order_std.order_id, "SKU2", 2, date(2023, 10, 10))
    assert refund_std == pytest.approx(51.00)


def test_ac8_6_validation_precedence_order(service):
    alloc_order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(alloc_order.order_id)

    with pytest.raises(InvalidStateError):
        service.return_items(alloc_order.order_id, "BAD_SKU", -5, date(2020, 1, 1))

    shipped_order = service.create_order("CUST2", [("SKU1", 5)])
    service.allocate(shipped_order.order_id)
    ship_dt = date(2023, 10, 10)
    service.ship(shipped_order.order_id, ship_dt)

    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "BAD_SKU", 0, date(2023, 10, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(
            shipped_order.order_id, "BAD_SKU", 0, ship_dt + timedelta(days=30)
        )

    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "BAD_SKU", 0, date(2023, 10, 15))

    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "SKU1", 0, date(2023, 10, 15))
