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
def service() -> OrderService:
    catalog = [
        Product(sku="SKU1", name="Product 1", unit_price=10.00, zone="B", bin="02"),
        Product(sku="SKU2", name="Product 2", unit_price=20.00, zone="A", bin="01"),
        Product(sku="SKU_BULK", name="Bulk Product", unit_price=10.00, zone="B", bin="01"),
        Product(sku="SKU_NON_BULK", name="Non-Bulk Product", unit_price=10.00, zone="A", bin="02"),
        Product(sku="SKU_49999", name="Price 499.99 Product", unit_price=499.99, zone="C", bin="01"),
        Product(sku="SKU_50000", name="Price 500.00 Product", unit_price=500.00, zone="C", bin="02"),
    ]
    for i in range(7, 30):
        catalog.append(Product(sku=f"SKU_{i}", name=f"Product {i}", unit_price=5.00, zone="D", bin=f"{i:02d}"))
    stock = {p.sku: 100 for p in catalog}
    return OrderService(catalog=catalog, stock=stock)


def test_ac1_1_create_order_returns_new_order_and_sequential_ids(service: OrderService) -> None:
    order1 = service.create_order("C1", [("SKU1", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"

    with pytest.raises(ValidationError):
        service.create_order("C1", [])

    order2 = service.create_order("C2", [("SKU2", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_2_duplicate_skus_merged_and_unit_price_copied(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)])
    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 6
    assert order.lines[0].unit_price == pytest.approx(10.00)
    assert order.lines[1].sku == "SKU2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.00)


def test_ac1_3_qty_must_be_positive_int_not_bool(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 0)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", -1)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1.5)])  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", "2")])  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", False)])  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", None)])  # type: ignore[arg-type]


def test_ac1_4_create_order_sku_and_line_count_validation(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("C1", [("UNKNOWN_SKU", 1)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [])

    twenty_lines = [(f"SKU_{i}", 1) for i in range(7, 27)]
    order20 = service.create_order("C1", twenty_lines)
    assert len(order20.lines) == 20

    twenty_one_lines = [("SKU1", 1)] + twenty_lines
    with pytest.raises(ValidationError):
        service.create_order("C1", twenty_one_lines)


def test_ac1_4_on_hand_and_available_raise_validation_error_for_unknown_sku(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN_SKU")

    with pytest.raises(ValidationError):
        service.available("UNKNOWN_SKU")


def test_ac1_5_customer_id_validation_and_stripping(service: OrderService) -> None:
    order = service.create_order("  C1 ", [("SKU1", 1)])
    assert order.customer_id == "C1"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])


def test_ac1_6_priority_validation(service: OrderService) -> None:
    order_std = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="URGENT")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService) -> None:
    avail_before = service.available("SKU1")
    on_hand_before = service.on_hand("SKU1")
    service.create_order("C1", [("SKU1", 5)])
    assert service.available("SKU1") == avail_before
    assert service.on_hand("SKU1") == on_hand_before


def test_ac2_1_get_order_returns_created_order(service: OrderService) -> None:
    created = service.create_order("C1", [("SKU1", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)
    assert fetched.order_id == created.order_id
    assert fetched.customer_id == "C1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU1"
    assert fetched.lines[0].qty == 2


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService) -> None:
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
        service.return_items(unknown_id, "SKU1", 1, date(2023, 10, 1))


def test_ac3_1_quote_subtotal_calculation(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 1)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(40.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(49.99)


def test_ac3_2_bulk_discount_at_qty_49_and_50(service: OrderService) -> None:
    order_49 = service.create_order("C1", [("SKU1", 49)])
    q49 = service.quote(order_49.order_id)
    assert q49["subtotal"] == pytest.approx(490.00)
    assert q49["discount"] == pytest.approx(0.00)
    assert q49["shipping"] == pytest.approx(9.99)
    assert q49["total"] == pytest.approx(499.99)

    order_50 = service.create_order("C1", [("SKU1", 50)])
    q50 = service.quote(order_50.order_id)
    assert q50["subtotal"] == pytest.approx(500.00)
    assert q50["discount"] == pytest.approx(50.00)
    assert q50["shipping"] == pytest.approx(9.99)
    assert q50["total"] == pytest.approx(459.99)


def test_ac3_3_free_shipping_threshold_boundary(service: OrderService) -> None:
    order_under = service.create_order("C1", [("SKU_49999", 1)])
    q_under = service.quote(order_under.order_id)
    assert q_under["subtotal"] == pytest.approx(499.99)
    assert q_under["discount"] == pytest.approx(0.00)
    assert q_under["shipping"] == pytest.approx(9.99)
    assert q_under["total"] == pytest.approx(509.98)

    order_exact = service.create_order("C1", [("SKU_50000", 1)])
    q_exact = service.quote(order_exact.order_id)
    assert q_exact["subtotal"] == pytest.approx(500.00)
    assert q_exact["discount"] == pytest.approx(0.00)
    assert q_exact["shipping"] == pytest.approx(0.00)
    assert q_exact["total"] == pytest.approx(500.00)


def test_ac3_4_express_shipping_surcharge(service: OrderService) -> None:
    order_standard = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    q_std = service.quote(order_standard.order_id)
    assert q_std["shipping"] == pytest.approx(24.99)
    assert q_std["total"] == pytest.approx(34.99)

    order_free = service.create_order("C1", [("SKU_50000", 1)], priority="EXPRESS")
    q_free = service.quote(order_free.order_id)
    assert q_free["shipping"] == pytest.approx(15.00)
    assert q_free["total"] == pytest.approx(515.00)


def test_ac3_5_quote_total_rounding(service: OrderService) -> None:
    p = Product(sku="SKU_ROUND", name="Round", unit_price=10.33, zone="X", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_ROUND": 100})
    order = srv.create_order("C1", [("SKU_ROUND", 3)])
    q = srv.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(30.99)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(40.98)


def test_ac3_6_quote_does_not_modify_order_or_stock_in_any_status(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 5)])
    avail_before = service.available("SKU1")
    q = service.quote(order.order_id)
    assert q["total"] == pytest.approx(59.99)
    assert service.get_order(order.order_id).status == "NEW"
    assert service.available("SKU1") == avail_before


def test_ac4_1_allocate_invalid_state_raises(service: OrderService) -> None:
    order_alloc = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_alloc.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order_alloc.order_id)

    order_shipped = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, date(2023, 10, 1))
    with pytest.raises(InvalidStateError):
        service.allocate(order_shipped.order_id)

    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order_canc.order_id)


def test_ac4_2_allocate_full_stock_available(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 10)])
    updated = service.allocate(order.order_id)
    assert updated.status == "ALLOCATED"
    assert service.available("SKU1") == 90
    assert service.on_hand("SKU1") == 100


def test_ac4_3_allocate_allow_partial_false_insufficient_stock() -> None:
    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 5})
    order = srv.create_order("C1", [("SKU_LOW", 10)])
    updated = srv.allocate(order.order_id, allow_partial=False)
    assert updated.status == "BACKORDERED"
    assert updated.lines[0].reserved == 0
    assert srv.available("SKU_LOW") == 5


def test_ac4_4_allocate_allow_partial_true_reserves_available() -> None:
    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 5})
    order = srv.create_order("C1", [("SKU_LOW", 10)])
    updated = srv.allocate(order.order_id, allow_partial=True)
    assert updated.status == "BACKORDERED"
    assert updated.lines[0].reserved == 5
    assert srv.available("SKU_LOW") == 0


def test_ac4_5_reallocate_backordered_order_completes_allocation() -> None:
    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 5})

    order_ship = srv.create_order("C0", [("SKU_LOW", 2)])
    srv.allocate(order_ship.order_id)
    srv.ship(order_ship.order_id, date(2023, 10, 1))

    order_back = srv.create_order("C1", [("SKU_LOW", 5)])
    back_init = srv.allocate(order_back.order_id, allow_partial=True)
    assert back_init.status == "BACKORDERED"
    assert back_init.lines[0].reserved == 3
    assert srv.available("SKU_LOW") == 0

    srv.return_items(order_ship.order_id, "SKU_LOW", 2, date(2023, 10, 2))
    assert srv.available("SKU_LOW") == 2

    updated = srv.allocate(order_back.order_id, allow_partial=True)
    assert updated.status == "ALLOCATED"
    assert updated.lines[0].reserved == 5
    assert srv.available("SKU_LOW") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 10), ("SKU2", 5)])
    updated = service.allocate(order.order_id)
    assert updated.lines[0].reserved == 10
    assert updated.lines[1].reserved == 5


def test_ac5_1_cancel_valid_statuses(service: OrderService) -> None:
    order_new = service.create_order("C1", [("SKU1", 5)])
    c1 = service.cancel(order_new.order_id)
    assert c1.status == "CANCELLED"

    order_alloc = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_alloc.order_id)
    c2 = service.cancel(order_alloc.order_id)
    assert c2.status == "CANCELLED"

    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 2})
    order_back = srv.create_order("C1", [("SKU_LOW", 5)])
    srv.allocate(order_back.order_id)
    c3 = srv.cancel(order_back.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations_and_updates_available(service: OrderService) -> None:
    order_new = service.create_order("C1", [("SKU1", 10)])
    assert service.available("SKU1") == 100
    c_new = service.cancel(order_new.order_id)
    assert c_new.status == "CANCELLED"
    assert service.available("SKU1") == 100

    order_alloc = service.create_order("C2", [("SKU2", 10)])
    service.allocate(order_alloc.order_id)
    cancelled = service.cancel(order_alloc.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.on_hand("SKU2") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(service: OrderService) -> None:
    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)
    with pytest.raises(InvalidStateError):
        service.cancel(order_canc.order_id)

    order_shipped = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, date(2023, 10, 1))
    with pytest.raises(InvalidStateError):
        service.cancel(order_shipped.order_id)


def test_ac6_1_ship_non_allocated_raises_invalid_state(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)

    order_new = service.create_order("C1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.ship(order_new.order_id, ship_date)

    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 2})
    order_back = srv.create_order("C1", [("SKU_LOW", 5)])
    srv.allocate(order_back.order_id)
    with pytest.raises(InvalidStateError):
        srv.ship(order_back.order_id, ship_date)

    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(order_canc.order_id, ship_date)


def test_ac6_2_ship_reduces_on_hand_clears_reserved_sets_shipped_on(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)
    assert service.available("SKU1") == 90
    assert service.on_hand("SKU1") == 100

    ship_date = date(2023, 10, 1)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90


def test_ac7_1_pick_list_non_allocated_raises_invalid_state(service: OrderService) -> None:
    order_new = service.create_order("C1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order_new.order_id)

    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)
    with pytest.raises(InvalidStateError):
        service.pick_list(order_canc.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU_BULK", 4), ("SKU_NON_BULK", 5)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert plist == [
        {"sku": "SKU2", "zone": "A", "bin": "01", "qty": 3},
        {"sku": "SKU_NON_BULK", "zone": "A", "bin": "02", "qty": 5},
        {"sku": "SKU_BULK", "zone": "B", "bin": "01", "qty": 4},
        {"sku": "SKU1", "zone": "B", "bin": "02", "qty": 2},
    ]


def test_ac8_1_return_items_on_non_shipped_order_raises_invalid_state(service: OrderService) -> None:
    order_new = service.create_order("C1", [("SKU1", 5)])
    order_alloc = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_alloc.order_id)

    p = Product(sku="SKU_LOW", name="Low", unit_price=10.0, zone="A", bin="01")
    srv = OrderService(catalog=[p], stock={"SKU_LOW": 2})
    order_back = srv.create_order("C1", [("SKU_LOW", 5)])
    srv.allocate(order_back.order_id)

    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)

    return_date = date(2023, 10, 15)
    for order in [order_new, order_alloc, order_canc]:
        with pytest.raises(InvalidStateError):
            service.return_items(order.order_id, "SKU1", 1, return_date)

    with pytest.raises(InvalidStateError):
        srv.return_items(order_back.order_id, "SKU_LOW", 1, return_date)


def test_ac8_2_return_date_window_boundaries(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)

    before_ship_date = date(2023, 9, 30)
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, before_ship_date)

    day_0 = ship_date
    refund0 = service.return_items(order.order_id, "SKU1", 1, day_0)
    assert refund0 == pytest.approx(10.00)

    day_30 = ship_date + timedelta(days=30)
    refund30 = service.return_items(order.order_id, "SKU1", 1, day_30)
    assert refund30 == pytest.approx(10.00)

    day_31 = ship_date + timedelta(days=31)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, day_31)


def test_ac8_3_return_items_validation_sku_and_quantity(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)
    valid_date = ship_date + timedelta(days=5)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1.5, valid_date)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", True, valid_date)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 6, valid_date)

    service.return_items(order.order_id, "SKU1", 3, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, valid_date)

    refund_remaining = service.return_items(order.order_id, "SKU1", 2, valid_date)
    assert refund_remaining == pytest.approx(20.00)


def test_ac8_4_returned_items_increase_on_hand_and_available(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)

    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90

    service.return_items(order.order_id, "SKU1", 2, ship_date + timedelta(days=1))

    assert service.on_hand("SKU1") == 92
    assert service.available("SKU1") == 92


def test_ac8_5_refund_calculation_bulk_and_shipping(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)

    order_bulk = service.create_order("C1", [("SKU_BULK", 50)], priority="EXPRESS")
    service.allocate(order_bulk.order_id)
    service.ship(order_bulk.order_id, ship_date)

    refund_bulk = service.return_items(order_bulk.order_id, "SKU_BULK", 5, ship_date + timedelta(days=2))
    assert refund_bulk == pytest.approx(45.00)

    order_non_bulk = service.create_order("C2", [("SKU_NON_BULK", 49)])
    service.allocate(order_non_bulk.order_id)
    service.ship(order_non_bulk.order_id, ship_date)

    refund_non_bulk = service.return_items(order_non_bulk.order_id, "SKU_NON_BULK", 5, ship_date + timedelta(days=2))
    assert refund_non_bulk == pytest.approx(50.00)


def test_ac8_6_precedence_of_checks(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)

    order_new = service.create_order("C1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(order_new.order_id, "NON_EXISTENT_SKU", -5, date(2023, 9, 1))

    order_shipped = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, ship_date)

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, date(2023, 9, 30))

    with pytest.raises(InvalidStateError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, date(2023, 11, 2))

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, ship_date + timedelta(days=1))
