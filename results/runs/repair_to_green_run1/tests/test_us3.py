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
def catalog() -> list[Product]:
    return [
        Product(sku="SKU1", name="Widget A", unit_price=10.00, zone="A", bin="01"),
        Product(sku="SKU2", name="Widget B", unit_price=25.00, zone="A", bin="02"),
        Product(sku="SKU3", name="Widget C", unit_price=20.00, zone="B", bin="01"),
        Product(sku="SKU4", name="Widget D", unit_price=50.00, zone="B", bin="02"),
        Product(sku="SKU5", name="Widget E", unit_price=499.99, zone="C", bin="01"),
        Product(sku="SKU6", name="Widget F", unit_price=100.00, zone="C", bin="02"),
        Product(sku="SKU7", name="Widget G", unit_price=600.00, zone="C", bin="03"),
        Product(sku="SKU8", name="Widget H", unit_price=12.345, zone="D", bin="01"),
    ]


@pytest.fixture
def service(catalog: list[Product]) -> OrderService:
    stock = {
        "SKU1": 100,
        "SKU2": 100,
        "SKU3": 100,
        "SKU4": 100,
        "SKU5": 100,
        "SKU6": 100,
        "SKU7": 100,
        "SKU8": 100,
    }
    return OrderService(catalog, stock)


# US1 - Create an order

def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service: OrderService) -> None:
    order1 = service.create_order("CUST1", [("SKU1", 1)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"
    assert order1.customer_id == "CUST1"

    # A rejected request does not use up an id
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    order2 = service.create_order("CUST2", [("SKU2", 2)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_2_merge_duplicate_skus_and_copy_unit_price(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)])
    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 6
    assert order.lines[0].unit_price == pytest.approx(10.00)
    assert order.lines[1].sku == "SKU2"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(25.00)


def test_ac1_3_invalid_qty_types_and_values(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 0)])
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", -1)])
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", 1.5)])  # type: ignore
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", True)])  # type: ignore


def test_ac1_4_invalid_skus_empty_lines_and_max_lines_limit() -> None:
    cat = [Product(sku=f"S{i}", name=f"P{i}", unit_price=10.0, zone="A", bin="01") for i in range(1, 22)]
    stk = {p.sku: 100 for p in cat}
    svc = OrderService(cat, stk)

    with pytest.raises(ValidationError):
        svc.create_order("CUST1", [("UNKNOWN_SKU", 1)])

    with pytest.raises(ValidationError):
        svc.create_order("CUST1", [])

    # Exactly 20 distinct SKUs allowed
    lines_20 = [(f"S{i}", 1) for i in range(1, 21)]
    o20 = svc.create_order("CUST1", lines_20)
    assert len(o20.lines) == 20

    # 21 distinct SKUs raises ValidationError
    lines_21 = [(f"S{i}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("CUST1", lines_21)


def test_ac1_4_on_hand_and_available_unknown_sku_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN_SKU")
    with pytest.raises(ValidationError):
        service.available("UNKNOWN_SKU")


def test_ac1_5_customer_id_validation_and_stripping(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])
    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])

    order = service.create_order("  C1  ", [("SKU1", 1)])
    assert order.customer_id == "C1"


def test_ac1_6_priority_validation(service: OrderService) -> None:
    o_std = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert o_std.priority == "STANDARD"

    o_exp = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert o_exp.priority == "EXPRESS"

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="FAST")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService) -> None:
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100
    service.create_order("C1", [("SKU1", 10)])
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100


# US2 - Look up an order

def test_ac2_1_get_order_retrieves_created_order(service: OrderService) -> None:
    created = service.create_order("CUST1", [("SKU1", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)
    assert fetched.order_id == created.order_id
    assert fetched.customer_id == "CUST1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU1"
    assert fetched.lines[0].qty == 2


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService) -> None:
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
        service.ship(bad_id, date(2025, 1, 1))
    with pytest.raises(NotFoundError):
        service.pick_list(bad_id)
    with pytest.raises(NotFoundError):
        service.return_items(bad_id, "SKU1", 1, date(2025, 1, 1))


# US3 - Price quote

def test_ac3_1_subtotal_calculation(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 2), ("SKU2", 3)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(95.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(104.99)


def test_ac3_2_bulk_discount_boundary_49_units(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 49)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(490.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(499.99)


def test_ac3_2_bulk_discount_boundary_50_and_51_units(service: OrderService) -> None:
    order50 = service.create_order("CUST-1", [("SKU1", 50)])
    res50 = service.quote(order50.order_id)
    assert res50["subtotal"] == pytest.approx(500.00)
    assert res50["discount"] == pytest.approx(50.00)

    order51 = service.create_order("CUST-2", [("SKU1", 51)])
    res51 = service.quote(order51.order_id)
    assert res51["subtotal"] == pytest.approx(510.00)
    assert res51["discount"] == pytest.approx(51.00)
    assert res51["shipping"] == pytest.approx(0.00)
    assert res51["total"] == pytest.approx(459.00)


def test_ac3_2_bulk_discount_multiple_lines(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 51), ("SKU3", 49)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(1490.00)
    assert res["discount"] == pytest.approx(51.00)
    assert res["shipping"] == pytest.approx(0.00)
    assert res["total"] == pytest.approx(1439.00)


def test_ac3_3_free_shipping_below_threshold_499_99(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU5", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(499.99)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(509.98)


def test_ac3_3_free_shipping_at_exact_threshold_500_00(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 50)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.00)
    assert res["discount"] == pytest.approx(50.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(459.99)


def test_ac3_3_free_shipping_threshold_uses_net_after_discount(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 51), ("SKU3", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(530.00)
    assert res["discount"] == pytest.approx(51.00)
    assert res["shipping"] == pytest.approx(0.00)
    assert res["total"] == pytest.approx(479.00)


def test_ac3_4_express_shipping_surcharge_standard_shipping(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU6", 1)], priority="EXPRESS")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(100.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(24.99)
    assert res["total"] == pytest.approx(124.99)


def test_ac3_4_express_shipping_surcharge_free_shipping(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU7", 1)], priority="EXPRESS")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(600.00)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(15.00)
    assert res["total"] == pytest.approx(615.00)


def test_ac3_5_total_calculation_and_rounding(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU8", 1)])
    res = service.quote(order.order_id)

    assert set(res.keys()) == {"subtotal", "discount", "shipping", "total"}
    assert res["subtotal"] == pytest.approx(12.35)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(22.34)


def test_ac3_6_quote_in_all_order_statuses_without_side_effects(catalog: list[Product]) -> None:
    stock = {"SKU1": 10}
    svc = OrderService(catalog, stock)

    # NEW status
    o_new = svc.create_order("CUST-1", [("SKU1", 2)])
    quote_new = svc.quote(o_new.order_id)
    assert quote_new["subtotal"] == pytest.approx(20.00)
    assert svc.on_hand("SKU1") == 10
    assert svc.available("SKU1") == 10
    assert svc.get_order(o_new.order_id).status == "NEW"

    # ALLOCATED status
    o_alloc = svc.create_order("CUST-2", [("SKU1", 3)])
    svc.allocate(o_alloc.order_id)
    assert svc.available("SKU1") == 7
    quote_alloc = svc.quote(o_alloc.order_id)
    assert quote_alloc["subtotal"] == pytest.approx(30.00)
    assert svc.on_hand("SKU1") == 10
    assert svc.available("SKU1") == 7
    assert svc.get_order(o_alloc.order_id).status == "ALLOCATED"

    # BACKORDERED status
    o_back = svc.create_order("CUST-3", [("SKU1", 20)])
    svc.allocate(o_back.order_id, allow_partial=False)
    assert svc.get_order(o_back.order_id).status == "BACKORDERED"
    quote_back = svc.quote(o_back.order_id)
    assert quote_back["subtotal"] == pytest.approx(200.00)
    assert svc.on_hand("SKU1") == 10
    assert svc.available("SKU1") == 7
    assert svc.get_order(o_back.order_id).status == "BACKORDERED"

    # SHIPPED status
    o_ship = svc.create_order("CUST-4", [("SKU1", 2)])
    svc.allocate(o_ship.order_id)
    svc.ship(o_ship.order_id, date(2025, 1, 15))
    assert svc.get_order(o_ship.order_id).status == "SHIPPED"
    quote_ship = svc.quote(o_ship.order_id)
    assert quote_ship["subtotal"] == pytest.approx(20.00)
    assert svc.on_hand("SKU1") == 8
    assert svc.available("SKU1") == 5
    assert svc.get_order(o_ship.order_id).status == "SHIPPED"

    # CANCELLED status
    o_cancel = svc.create_order("CUST-5", [("SKU1", 1)])
    svc.cancel(o_cancel.order_id)
    assert svc.get_order(o_cancel.order_id).status == "CANCELLED"
    quote_cancel = svc.quote(o_cancel.order_id)
    assert quote_cancel["subtotal"] == pytest.approx(10.00)
    assert svc.on_hand("SKU1") == 8
    assert svc.available("SKU1") == 5
    assert svc.get_order(o_cancel.order_id).status == "CANCELLED"


# US4 - Allocate stock

def test_ac4_1_allocate_allowed_only_in_new_or_backordered_status(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 100})
    o = svc.create_order("C1", [("SKU1", 5)])

    # ALLOCATED
    svc.allocate(o.order_id)
    with pytest.raises(InvalidStateError):
        svc.allocate(o.order_id)

    # SHIPPED
    svc.ship(o.order_id, date(2025, 1, 1))
    with pytest.raises(InvalidStateError):
        svc.allocate(o.order_id)

    # CANCELLED
    o2 = svc.create_order("C2", [("SKU1", 5)])
    svc.cancel(o2.order_id)
    with pytest.raises(InvalidStateError):
        svc.allocate(o2.order_id)


def test_ac4_2_allocate_full_stock_covers_order(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})
    o = svc.create_order("C1", [("SKU1", 4)])
    res = svc.allocate(o.order_id)

    assert res.status == "ALLOCATED"
    assert svc.available("SKU1") == 6
    assert svc.on_hand("SKU1") == 10


def test_ac4_3_allocate_allow_partial_false_backorders_entirely(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 3})
    o = svc.create_order("C1", [("SKU1", 5)], priority="STANDARD")
    res = svc.allocate(o.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert svc.available("SKU1") == 3
    assert res.lines[0].reserved == 0


def test_ac4_4_allocate_allow_partial_true_reserves_available(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 3})
    o = svc.create_order("C1", [("SKU1", 5)])
    res = svc.allocate(o.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    assert svc.available("SKU1") == 0
    assert res.lines[0].reserved == 3


def test_ac4_5_reallocate_backordered_order_reserves_outstanding(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 5})
    o_other = svc.create_order("C2", [("SKU1", 6)])
    svc.allocate(o_other.order_id, allow_partial=True)
    assert svc.available("SKU1") == 0

    o_b = svc.create_order("C1", [("SKU1", 5)])
    svc.allocate(o_b.order_id, allow_partial=True)
    assert svc.get_order(o_b.order_id).lines[0].reserved == 0
    assert svc.get_order(o_b.order_id).status == "BACKORDERED"

    svc.cancel(o_other.order_id)
    res = svc.allocate(o_b.order_id, allow_partial=True)
    assert res.status == "ALLOCATED"
    assert res.lines[0].reserved == 5
    assert svc.available("SKU1") == 0


def test_ac4_6_line_reserved_reflects_current_reservations(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 5, "SKU2": 1})
    o = svc.create_order("C1", [("SKU1", 5), ("SKU2", 3)])
    res = svc.allocate(o.order_id, allow_partial=True)

    assert res.lines[0].reserved == 5
    assert res.lines[1].reserved == 1


# US5 - Cancel an order

def test_ac5_1_cancel_new_allocated_backordered_orders(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})

    o1 = svc.create_order("C1", [("SKU1", 2)])
    assert svc.cancel(o1.order_id).status == "CANCELLED"

    o2 = svc.create_order("C2", [("SKU1", 2)])
    svc.allocate(o2.order_id)
    assert svc.cancel(o2.order_id).status == "CANCELLED"

    o3 = svc.create_order("C3", [("SKU1", 20)])
    svc.allocate(o3.order_id, allow_partial=False)
    assert svc.cancel(o3.order_id).status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})
    o = svc.create_order("C1", [("SKU1", 12)])
    svc.allocate(o.order_id, allow_partial=True)

    assert svc.available("SKU1") == 0
    assert svc.on_hand("SKU1") == 10

    res = svc.cancel(o.order_id)
    assert res.status == "CANCELLED"
    assert res.lines[0].reserved == 0
    assert svc.available("SKU1") == 10
    assert svc.on_hand("SKU1") == 10


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})
    o = svc.create_order("C1", [("SKU1", 2)])
    svc.allocate(o.order_id)
    svc.ship(o.order_id, date(2025, 1, 1))

    with pytest.raises(InvalidStateError):
        svc.cancel(o.order_id)

    o2 = svc.create_order("C2", [("SKU1", 2)])
    svc.cancel(o2.order_id)
    with pytest.raises(InvalidStateError):
        svc.cancel(o2.order_id)


# US6 - Ship an order

def test_ac6_1_ship_allowed_only_for_allocated_orders(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})

    o_new = svc.create_order("C1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        svc.ship(o_new.order_id, date(2025, 1, 1))

    o_back = svc.create_order("C2", [("SKU1", 20)])
    svc.allocate(o_back.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        svc.ship(o_back.order_id, date(2025, 1, 1))

    o_cancel = svc.create_order("C3", [("SKU1", 2)])
    svc.cancel(o_cancel.order_id)
    with pytest.raises(InvalidStateError):
        svc.ship(o_cancel.order_id, date(2025, 1, 1))


def test_ac6_2_ship_reduces_on_hand_and_sets_shipped_on(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})
    o = svc.create_order("C1", [("SKU1", 3)])
    svc.allocate(o.order_id)

    assert svc.on_hand("SKU1") == 10
    assert svc.available("SKU1") == 7

    ship_d = date(2025, 2, 1)
    res = svc.ship(o.order_id, ship_d)

    assert res.status == "SHIPPED"
    assert res.shipped_on == ship_d
    assert res.lines[0].reserved == 0
    assert svc.on_hand("SKU1") == 7
    assert svc.available("SKU1") == 7


# US7 - Pick list

def test_ac7_1_pick_list_allowed_only_for_allocated_orders(catalog: list[Product]) -> None:
    svc = OrderService(catalog, {"SKU1": 10})

    o_new = svc.create_order("C1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        svc.pick_list(o_new.order_id)

    o_back = svc.create_order("C2", [("SKU1", 20)])
    svc.allocate(o_back.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        svc.pick_list(o_back.order_id)

    o_alloc = svc.create_order("C3", [("SKU1", 2)])
    svc.allocate(o_alloc.order_id)
    svc.ship(o_alloc.order_id, date(2025, 1, 1))
    with pytest.raises(InvalidStateError):
        svc.pick_list(o_alloc.order_id)


def test_ac7_2_pick_list_returns_dict_sorted_by_zone_then_bin(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU3", 1), ("SKU2", 2), ("SKU1", 3)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert len(plist) == 3
    assert plist[0] == {"sku": "SKU1", "zone": "A", "bin": "01", "qty": 3}
    assert plist[1] == {"sku": "SKU2", "zone": "A", "bin": "02", "qty": 2}
    assert plist[2] == {"sku": "SKU3", "zone": "B", "bin": "01", "qty": 1}


# US8 - Returns

def test_ac8_1_return_items_allowed_only_for_shipped_orders(service: OrderService) -> None:
    o_new = service.create_order("C1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(o_new.order_id, "SKU1", 1, date(2025, 1, 10))

    o_alloc = service.create_order("C2", [("SKU1", 2)])
    service.allocate(o_alloc.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(o_alloc.order_id, "SKU1", 1, date(2025, 1, 10))


def test_ac8_2_return_date_window_validation(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2024, 12, 31))

    refund = service.return_items(order.order_id, "SKU1", 1, date(2025, 1, 31))
    assert refund == pytest.approx(10.00)

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2025, 2, 1))


def test_ac8_3_return_items_sku_and_qty_validation(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, date(2025, 1, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, date(2025, 1, 10))
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, date(2025, 1, 10))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 6, date(2025, 1, 10))

    service.return_items(order.order_id, "SKU1", 2, date(2025, 1, 10))
    service.return_items(order.order_id, "SKU1", 3, date(2025, 1, 12))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2025, 1, 15))


def test_ac8_4_return_items_restocks_on_hand_and_available(service: OrderService) -> None:
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    assert service.on_hand("SKU1") == 95
    assert service.available("SKU1") == 95

    service.return_items(order.order_id, "SKU1", 2, date(2025, 1, 10))
    assert service.on_hand("SKU1") == 97
    assert service.available("SKU1") == 97


def test_ac8_5_return_items_refund_calculation(service: OrderService) -> None:
    order1 = service.create_order("C1", [("SKU2", 2)])
    service.allocate(order1.order_id)
    service.ship(order1.order_id, date(2025, 1, 1))

    refund1 = service.return_items(order1.order_id, "SKU2", 2, date(2025, 1, 10))
    assert refund1 == pytest.approx(50.00)

    order2 = service.create_order("C2", [("SKU1", 51)])
    service.allocate(order2.order_id)
    service.ship(order2.order_id, date(2025, 1, 1))

    refund2 = service.return_items(order2.order_id, "SKU1", 10, date(2025, 1, 10))
    assert refund2 == pytest.approx(90.00)


def test_ac8_6_return_items_precedence_of_checks(service: OrderService) -> None:
    o_new = service.create_order("C1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(o_new.order_id, "BAD_SKU", -5, date(2024, 1, 1))

    o_shipped = service.create_order("C2", [("SKU1", 2)])
    service.allocate(o_shipped.order_id)
    service.ship(o_shipped.order_id, date(2025, 1, 10))

    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "BAD_SKU", -5, date(2025, 1, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(o_shipped.order_id, "BAD_SKU", -5, date(2025, 3, 1))

    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "BAD_SKU", -5, date(2025, 1, 15))

    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "SKU1", -5, date(2025, 1, 15))
