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
def service() -> OrderService:
    catalog = [
        Product(sku="SKU1", name="Item 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Item 2", unit_price=20.0, zone="A", bin="02"),
        Product(sku="SKU3", name="Item 3", unit_price=1.0, zone="B", bin="01"),
        Product(sku="SKU4", name="Item 4", unit_price=12.33, zone="B", bin="02"),
        Product(sku="SKU5", name="Item 5", unit_price=100.0, zone="C", bin="01"),
        Product(sku="SKU6", name="Item 6", unit_price=0.01, zone="C", bin="02"),
    ]
    stock = {
        "SKU1": 100,
        "SKU2": 100,
        "SKU3": 1000,
        "SKU4": 100,
        "SKU5": 100,
        "SKU6": 100,
    }
    return OrderService(catalog, stock)


def test_ac3_1_quote_returns_correct_subtotal_discount_shipping_total(service: OrderService):
    """AC3.1: quote returns subtotal, discount, shipping, total dict for a standard order."""
    order = service.create_order("CUST-1", [("SKU1", 2), ("SKU2", 3)], priority="STANDARD")
    result = service.quote(order.order_id)

    assert set(result.keys()) == {"subtotal", "discount", "shipping", "total"}
    assert result["subtotal"] == pytest.approx(80.00)
    assert result["discount"] == pytest.approx(0.00)
    assert result["shipping"] == pytest.approx(9.99)
    assert result["total"] == pytest.approx(89.99)


def test_ac3_2_bulk_discount_qty_49_no_discount_qty_51_gets_ten_percent(service: OrderService):
    """AC3.2: Line with qty 49 gets 0 discount; line with bulk qty gets 10% discount."""
    order_49 = service.create_order("CUST-1", [("SKU3", 49)])
    quote_49 = service.quote(order_49.order_id)
    assert quote_49["subtotal"] == pytest.approx(49.00)
    assert quote_49["discount"] == pytest.approx(0.00)
    assert quote_49["shipping"] == pytest.approx(9.99)
    assert quote_49["total"] == pytest.approx(58.99)

    order_51 = service.create_order("CUST-1", [("SKU3", 51)])
    quote_51 = service.quote(order_51.order_id)
    assert quote_51["subtotal"] == pytest.approx(51.00)
    assert quote_51["discount"] == pytest.approx(5.10)
    assert quote_51["shipping"] == pytest.approx(9.99)
    assert quote_51["total"] == pytest.approx(55.89)


def test_ac3_2_bulk_discount_multiple_lines_summed(service: OrderService):
    """AC3.2: Bulk discount only applies to qualifying lines and sums line discounts."""
    order = service.create_order("CUST-1", [("SKU3", 51), ("SKU2", 3)])
    result = service.quote(order.order_id)

    # Line 1: 51 * 1.0 = 51.00, discount = 5.10
    # Line 2: 3 * 20.0 = 60.00, discount = 0.00
    # Subtotal = 111.00, discount = 5.10, shipping = 9.99, total = 115.89
    assert result["subtotal"] == pytest.approx(111.00)
    assert result["discount"] == pytest.approx(5.10)
    assert result["shipping"] == pytest.approx(9.99)
    assert result["total"] == pytest.approx(115.89)


def test_ac3_3_free_shipping_threshold_boundary_below_and_at_500(service: OrderService):
    """AC3.3: Free standard shipping applies at exactly 500.00 net subtotal, not 499.99."""
    # 4*100.0 + 3*20.0 + 3*12.33 + 3*1.0 = 400.00 + 60.00 + 36.99 + 3.00 = 499.99 (all qtys < 50)
    order_499_99 = service.create_order("CUST-1", [("SKU5", 4), ("SKU2", 3), ("SKU4", 3), ("SKU3", 3)])
    quote_below = service.quote(order_499_99.order_id)
    assert quote_below["subtotal"] == pytest.approx(499.99)
    assert quote_below["discount"] == pytest.approx(0.00)
    assert quote_below["shipping"] == pytest.approx(9.99)
    assert quote_below["total"] == pytest.approx(509.98)

    order_500_00 = service.create_order("CUST-1", [("SKU5", 5)])
    quote_at = service.quote(order_500_00.order_id)
    assert quote_at["subtotal"] == pytest.approx(500.00)
    assert quote_at["discount"] == pytest.approx(0.00)
    assert quote_at["shipping"] == pytest.approx(0.00)
    assert quote_at["total"] == pytest.approx(500.00)


def test_ac3_3_free_shipping_threshold_calculated_after_bulk_discount(service: OrderService):
    """AC3.3: Shipping threshold evaluation uses subtotal AFTER bulk discount."""
    # Subtotal 600.00, discount 60.00 -> Net subtotal 540.00 (>= 500.00 -> Free shipping)
    order = service.create_order("CUST-1", [("SKU1", 60)])
    result = service.quote(order.order_id)

    assert result["subtotal"] == pytest.approx(600.00)
    assert result["discount"] == pytest.approx(60.00)
    assert result["shipping"] == pytest.approx(0.00)
    assert result["total"] == pytest.approx(540.00)


def test_ac3_4_express_shipping_surcharge_under_standard_shipping(service: OrderService):
    """AC3.4: EXPRESS priority adds 15.00 surcharge to standard shipping (9.99 + 15.00 = 24.99)."""
    order = service.create_order("CUST-1", [("SKU5", 1)], priority="EXPRESS")
    result = service.quote(order.order_id)

    assert result["subtotal"] == pytest.approx(100.00)
    assert result["discount"] == pytest.approx(0.00)
    assert result["shipping"] == pytest.approx(24.99)
    assert result["total"] == pytest.approx(124.99)


def test_ac3_4_express_shipping_surcharge_under_free_shipping(service: OrderService):
    """AC3.4: EXPRESS priority adds 15.00 surcharge when standard shipping is free (0.00 + 15.00 = 15.00)."""
    order = service.create_order("CUST-1", [("SKU5", 5)], priority="EXPRESS")
    result = service.quote(order.order_id)

    assert result["subtotal"] == pytest.approx(500.00)
    assert result["discount"] == pytest.approx(0.00)
    assert result["shipping"] == pytest.approx(15.00)
    assert result["total"] == pytest.approx(515.00)


def test_ac3_5_quote_amounts_rounded_to_two_decimal_places(service: OrderService):
    """AC3.5: All four returned quote values are rounded to 2 decimal places."""
    # Price 12.33 * 53 = 653.49 subtotal
    # Discount 10% = 65.349 -> rounded to 65.35
    # Net = 588.14 -> Free shipping (0.00)
    # Total = 588.14
    order = service.create_order("CUST-1", [("SKU4", 53)])
    result = service.quote(order.order_id)

    assert result["subtotal"] == 653.49
    assert result["discount"] == 65.35
    assert result["shipping"] == 0.00
    assert result["total"] == 588.14


def test_ac3_6_quote_allowed_in_all_order_statuses_without_side_effects(service: OrderService):
    """AC3.6: Quote can be requested in NEW, ALLOCATED, SHIPPED, CANCELLED status without altering order or stock."""
    order = service.create_order("CUST-1", [("SKU1", 2)])
    order_id = order.order_id
    expected_quote = {"subtotal": 20.00, "discount": 0.00, "shipping": 9.99, "total": 29.99}

    # Status: NEW
    assert order.status == "NEW"
    assert service.quote(order_id) == expected_quote
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100

    # Status: ALLOCATED
    service.allocate(order_id)
    assert service.get_order(order_id).status == "ALLOCATED"
    assert service.quote(order_id) == expected_quote
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 98

    # Status: SHIPPED
    service.ship(order_id, date(2025, 1, 15))
    assert service.get_order(order_id).status == "SHIPPED"
    assert service.quote(order_id) == expected_quote
    assert service.on_hand("SKU1") == 98
    assert service.available("SKU1") == 98

    # Status: CANCELLED (tested via separate order)
    order2 = service.create_order("CUST-2", [("SKU1", 2)])
    service.cancel(order2.order_id)
    assert service.get_order(order2.order_id).status == "CANCELLED"
    assert service.quote(order2.order_id) == expected_quote


def test_ac2_2_quote_unknown_order_id_raises_not_found_error(service: OrderService):
    """AC2.2: Calling quote with an unknown order ID raises NotFoundError."""
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")
