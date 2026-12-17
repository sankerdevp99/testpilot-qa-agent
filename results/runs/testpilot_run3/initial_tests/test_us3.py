from datetime import date
import pytest

from orders import NotFoundError, OrderService, Product


@pytest.fixture
def service():
    catalog = [
        Product(sku="SKU1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Widget B", unit_price=25.0, zone="A", bin="02"),
        Product(sku="SKU_PRICED", name="Widget C", unit_price=10.33, zone="B", bin="01"),
        Product(sku="SKU_49999", name="Widget D", unit_price=499.99, zone="B", bin="02"),
        Product(sku="SKU_500", name="Widget E", unit_price=500.0, zone="C", bin="01"),
        Product(sku="SKU_100", name="Widget F", unit_price=100.0, zone="C", bin="02"),
    ]
    stock = {
        "SKU1": 100,
        "SKU2": 100,
        "SKU_PRICED": 100,
        "SKU_49999": 10,
        "SKU_500": 10,
        "SKU_100": 10,
    }
    return OrderService(catalog=catalog, stock=stock)


def test_ac3_1_subtotal_calculation_multi_line(service):
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 4)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(120.0, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(129.99, abs=1e-2)


def test_ac3_2_bulk_discount_boundary_49_units(service):
    order = service.create_order("CUST1", [("SKU1", 49)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(490.0, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(499.99, abs=1e-2)


def test_ac3_2_bulk_discount_boundary_50_units(service):
    order = service.create_order("CUST1", [("SKU1", 50)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.0, abs=1e-2)
    assert res["discount"] == pytest.approx(50.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(459.99, abs=1e-2)


def test_ac3_2_bulk_discount_multiple_lines_mixed(service):
    order = service.create_order("CUST1", [("SKU1", 50), ("SKU2", 49)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(1725.0, abs=1e-2)
    assert res["discount"] == pytest.approx(50.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(0.0, abs=1e-2)
    assert res["total"] == pytest.approx(1675.0, abs=1e-2)


def test_ac3_3_shipping_threshold_below_500(service):
    order = service.create_order("CUST1", [("SKU_49999", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(499.99, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(509.98, abs=1e-2)


def test_ac3_3_shipping_threshold_exactly_500(service):
    order = service.create_order("CUST1", [("SKU_500", 1)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.0, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(0.0, abs=1e-2)
    assert res["total"] == pytest.approx(500.0, abs=1e-2)


def test_ac3_3_shipping_threshold_uses_net_after_discount(service):
    order = service.create_order("CUST1", [("SKU1", 55)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(550.0, abs=1e-2)
    assert res["discount"] == pytest.approx(55.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(504.99, abs=1e-2)


def test_ac3_4_express_shipping_below_500_threshold(service):
    order = service.create_order("CUST1", [("SKU_100", 1)], priority="EXPRESS")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(100.0, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(24.99, abs=1e-2)
    assert res["total"] == pytest.approx(124.99, abs=1e-2)


def test_ac3_4_express_shipping_at_or_above_500_threshold(service):
    order = service.create_order("CUST1", [("SKU_500", 1)], priority="EXPRESS")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(500.0, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(15.0, abs=1e-2)
    assert res["total"] == pytest.approx(515.0, abs=1e-2)


def test_ac3_5_rounding_and_total_calculation(service):
    order = service.create_order("CUST1", [("SKU_PRICED", 3)], priority="STANDARD")
    res = service.quote(order.order_id)

    assert res["subtotal"] == pytest.approx(30.99, abs=1e-2)
    assert res["discount"] == pytest.approx(0.0, abs=1e-2)
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert res["total"] == pytest.approx(40.98, abs=1e-2)


def test_ac3_6_quote_across_order_statuses_and_no_side_effects(service):
    order = service.create_order("CUST1", [("SKU1", 2)], priority="STANDARD")
    order_id = order.order_id

    # Check state and stock before quoting in NEW status
    assert service.get_order(order_id).status == "NEW"
    assert service.available("SKU1") == 100
    assert service.on_hand("SKU1") == 100

    q_new = service.quote(order_id)
    assert q_new["subtotal"] == pytest.approx(20.0, abs=1e-2)
    assert q_new["discount"] == pytest.approx(0.0, abs=1e-2)
    assert q_new["shipping"] == pytest.approx(9.99, abs=1e-2)
    assert q_new["total"] == pytest.approx(29.99, abs=1e-2)

    # Status and stock remain unchanged
    assert service.get_order(order_id).status == "NEW"
    assert service.available("SKU1") == 100
    assert service.on_hand("SKU1") == 100

    # Allocate order -> ALLOCATED
    service.allocate(order_id)
    assert service.get_order(order_id).status == "ALLOCATED"
    assert service.available("SKU1") == 98
    assert service.on_hand("SKU1") == 100

    q_allocated = service.quote(order_id)
    assert q_allocated["total"] == pytest.approx(29.99, abs=1e-2)
    assert service.get_order(order_id).status == "ALLOCATED"
    assert service.available("SKU1") == 98
    assert service.on_hand("SKU1") == 100

    # Ship order -> SHIPPED
    service.ship(order_id, ship_date=date(2023, 10, 1))
    assert service.get_order(order_id).status == "SHIPPED"
    assert service.available("SKU1") == 98
    assert service.on_hand("SKU1") == 98

    q_shipped = service.quote(order_id)
    assert q_shipped["total"] == pytest.approx(29.99, abs=1e-2)
    assert service.get_order(order_id).status == "SHIPPED"
    assert service.available("SKU1") == 98
    assert service.on_hand("SKU1") == 98


def test_ac3_6_quote_unknown_order_raises_not_found_error(service):
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")
