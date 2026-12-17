from datetime import date
import pytest
from orders import (
    NotFoundError,
    OrderService,
    Product,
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


def test_ac3_2_bulk_discount_boundary_50_units(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 50)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.00)
    assert res["discount"] == pytest.approx(50.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(459.99)


def test_ac3_2_bulk_discount_multiple_lines(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 50), ("SKU3", 49)])
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(1480.00)
    assert res["discount"] == pytest.approx(50.00)
    assert res["shipping"] == pytest.approx(0.00)
    assert res["total"] == pytest.approx(1430.00)


def test_ac3_3_free_shipping_below_threshold_499_99(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU5", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(499.99)
    assert res["discount"] == pytest.approx(0.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(509.98)


def test_ac3_3_free_shipping_at_exact_threshold_500_00(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 50), ("SKU4", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(550.00)
    assert res["discount"] == pytest.approx(50.00)
    assert res["shipping"] == pytest.approx(0.00)
    assert res["total"] == pytest.approx(500.00)


def test_ac3_3_free_shipping_threshold_uses_net_after_discount(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU1", 50), ("SKU3", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(520.00)
    assert res["discount"] == pytest.approx(50.00)
    assert res["shipping"] == pytest.approx(9.99)
    assert res["total"] == pytest.approx(479.99)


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
    service = OrderService(catalog, stock)

    # NEW status
    o_new = service.create_order("CUST-1", [("SKU1", 2)])
    quote_new = service.quote(o_new.order_id)
    assert quote_new["subtotal"] == pytest.approx(20.00)
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10
    assert service.get_order(o_new.order_id).status == "NEW"

    # ALLOCATED status
    o_alloc = service.create_order("CUST-2", [("SKU1", 3)])
    service.allocate(o_alloc.order_id)
    assert service.available("SKU1") == 7
    quote_alloc = service.quote(o_alloc.order_id)
    assert quote_alloc["subtotal"] == pytest.approx(30.00)
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 7
    assert service.get_order(o_alloc.order_id).status == "ALLOCATED"

    # BACKORDERED status
    o_back = service.create_order("CUST-3", [("SKU1", 20)])
    service.allocate(o_back.order_id, allow_partial=False)
    assert service.get_order(o_back.order_id).status == "BACKORDERED"
    quote_back = service.quote(o_back.order_id)
    assert quote_back["subtotal"] == pytest.approx(200.00)
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 7
    assert service.get_order(o_back.order_id).status == "BACKORDERED"

    # SHIPPED status
    o_ship = service.create_order("CUST-4", [("SKU1", 2)])
    service.allocate(o_ship.order_id)
    service.ship(o_ship.order_id, date(2025, 1, 15))
    assert service.get_order(o_ship.order_id).status == "SHIPPED"
    quote_ship = service.quote(o_ship.order_id)
    assert quote_ship["subtotal"] == pytest.approx(20.00)
    assert service.on_hand("SKU1") == 8
    assert service.available("SKU1") == 5
    assert service.get_order(o_ship.order_id).status == "SHIPPED"

    # CANCELLED status
    o_cancel = service.create_order("CUST-5", [("SKU1", 1)])
    service.cancel(o_cancel.order_id)
    assert service.get_order(o_cancel.order_id).status == "CANCELLED"
    quote_cancel = service.quote(o_cancel.order_id)
    assert quote_cancel["subtotal"] == pytest.approx(10.00)
    assert service.on_hand("SKU1") == 8
    assert service.available("SKU1") == 5
    assert service.get_order(o_cancel.order_id).status == "CANCELLED"


def test_ac2_2_quote_unknown_order_id_raises_not_found(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")
