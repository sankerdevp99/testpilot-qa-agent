"""Test suite for US8 - Returns in OrderService."""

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
    """Provide a fresh OrderService with sample products and stock."""
    catalog = [
        Product(sku="SKU1", name="Product 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Product 2", unit_price=25.0, zone="A", bin="02"),
        Product(sku="SKU3", name="Bulk Product", unit_price=10.0, zone="B", bin="01"),
    ]
    stock = {"SKU1": 100, "SKU2": 100, "SKU3": 100}
    return OrderService(catalog, stock)


def helper_create_shipped_order(
    service: OrderService,
    lines: list[tuple[str, int]],
    ship_date: date = date(2023, 5, 1),
    priority: str = "STANDARD",
) -> str:
    """Helper to create, allocate, and ship an order."""
    order = service.create_order("CUST1", lines, priority=priority)
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)
    return order.order_id


# --- AC8.1 Tests ---


def test_ac8_1_return_on_new_order_raises_invalid_state(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 5, 2))


def test_ac8_1_return_on_allocated_order_raises_invalid_state(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 5, 2))


def test_ac8_1_return_on_backordered_order_raises_invalid_state():
    catalog = [Product(sku="SKU1", name="P1", unit_price=10.0, zone="A", bin="01")]
    stock = {"SKU1": 2}
    svc = OrderService(catalog, stock)
    order = svc.create_order("CUST1", [("SKU1", 5)])
    svc.allocate(order.order_id, allow_partial=False)
    assert svc.get_order(order.order_id).status == "BACKORDERED"

    with pytest.raises(InvalidStateError):
        svc.return_items(order.order_id, "SKU1", 1, date(2023, 5, 2))


def test_ac8_1_return_on_cancelled_order_raises_invalid_state(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 5, 2))


def test_ac8_1_return_on_unknown_order_raises_not_found(service: OrderService):
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "SKU1", 1, date(2023, 5, 2))


# --- AC8.2 Tests ---


def test_ac8_2_return_on_same_day_as_shipped_on_succeeds(service: OrderService):
    ship_d = date(2023, 5, 1)
    order_id = helper_create_shipped_order(service, [("SKU1", 5)], ship_date=ship_d)
    refund = service.return_items(order_id, "SKU1", 1, return_date=ship_d)
    assert refund == pytest.approx(10.00)


def test_ac8_2_return_at_exact_30_day_boundary_succeeds(service: OrderService):
    ship_d = date(2023, 5, 1)
    day_30 = ship_d + timedelta(days=29)  # Day 30 of window (shipped_on is Day 1)
    order_id = helper_create_shipped_order(service, [("SKU1", 5)], ship_date=ship_d)
    refund = service.return_items(order_id, "SKU1", 1, return_date=day_30)
    assert refund == pytest.approx(10.00)


def test_ac8_2_return_at_31_days_raises_invalid_state(service: OrderService):
    ship_d = date(2023, 5, 1)
    day_31 = ship_d + timedelta(days=30)  # Day 31 of window
    order_id = helper_create_shipped_order(service, [("SKU1", 5)], ship_date=ship_d)
    with pytest.raises(InvalidStateError):
        service.return_items(order_id, "SKU1", 1, return_date=day_31)


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(
    service: OrderService,
):
    ship_d = date(2023, 5, 10)
    before_d = date(2023, 5, 9)
    order_id = helper_create_shipped_order(service, [("SKU1", 5)], ship_date=ship_d)
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", 1, return_date=before_d)


# --- AC8.3 Tests ---


def test_ac8_3_return_zero_quantity_raises_validation_error(service: OrderService):
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", 0, return_date=date(2023, 5, 2))


def test_ac8_3_return_negative_quantity_raises_validation_error(
    service: OrderService,
):
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", -1, return_date=date(2023, 5, 2))


def test_ac8_3_return_quantity_exceeding_shipped_raises_validation_error(
    service: OrderService,
):
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", 6, return_date=date(2023, 5, 2))


def test_ac8_3_partial_returns_up_to_total_shipped_quantity(service: OrderService):
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])

    # First partial return: 3 units
    refund1 = service.return_items(order_id, "SKU1", 3, return_date=date(2023, 5, 2))
    assert refund1 == pytest.approx(30.00)

    # Attempting to return another 3 units (3 + 3 = 6 > 5) raises ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", 3, return_date=date(2023, 5, 3))

    # Returning remaining 2 units succeeds
    refund2 = service.return_items(order_id, "SKU1", 2, return_date=date(2023, 5, 4))
    assert refund2 == pytest.approx(20.00)

    # Returning 1 more unit now that line is fully returned raises ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU1", 1, return_date=date(2023, 5, 5))


def test_ac8_3_return_sku_not_on_order_raises_validation_error(service: OrderService):
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])
    with pytest.raises(ValidationError):
        service.return_items(order_id, "SKU2", 1, return_date=date(2023, 5, 2))


# --- AC8.4 Tests ---


def test_ac8_4_returned_items_increase_on_hand_and_available(service: OrderService):
    # Stock initially: SKU1 = 100
    order_id = helper_create_shipped_order(service, [("SKU1", 5)])
    # After allocate 5 & ship 5: on_hand = 95, available = 95
    assert service.on_hand("SKU1") == 95
    assert service.available("SKU1") == 95

    service.return_items(order_id, "SKU1", 2, return_date=date(2023, 5, 5))

    # Returned 2 units -> on_hand = 97, available = 97
    assert service.on_hand("SKU1") == 97
    assert service.available("SKU1") == 97


# --- AC8.5 Tests ---


def test_ac8_5_refund_calculation_with_bulk_discount(service: OrderService):
    # Order line with SKU3 qty 50 qualifies for 10% bulk discount.
    # Base price: 10.0. Discounted line price per unit: 10.0 * 0.9 = 9.0.
    # Return 10 units -> expected refund: 10 * 9.0 = 90.00.
    order_id = helper_create_shipped_order(
        service, [("SKU3", 50)], priority="EXPRESS"
    )

    refund = service.return_items(order_id, "SKU3", 10, return_date=date(2023, 5, 5))
    assert refund == pytest.approx(90.00)


def test_ac8_5_refund_calculation_without_bulk_discount(service: OrderService):
    # Order line with SKU1 qty 49 does not qualify for bulk discount (qty < 50).
    # Base price: 10.0.
    # Return 10 units -> expected refund: 10 * 10.0 = 100.00.
    order_id = helper_create_shipped_order(service, [("SKU1", 49)])

    refund = service.return_items(order_id, "SKU1", 10, return_date=date(2023, 5, 5))
    assert refund == pytest.approx(100.00)


# --- AC8.6 Tests ---


def test_ac8_6_precedence_status_check_first(service: OrderService):
    # Non-shipped (NEW) order + invalid date + invalid SKU + invalid qty.
    # Should raise InvalidStateError because status check happens first.
    order = service.create_order("CUST1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(
            order.order_id,
            sku="NON_EXISTENT_SKU",
            qty=-5,
            return_date=date(2020, 1, 1),
        )


def test_ac8_6_precedence_date_check_second(service: OrderService):
    # SHIPPED order + invalid date (before shipped_on) + invalid SKU + invalid qty.
    # Status is valid (SHIPPED), so date check triggers next -> ValidationError.
    order_id = helper_create_shipped_order(
        service, [("SKU1", 5)], ship_date=date(2023, 5, 10)
    )
    with pytest.raises(ValidationError):
        service.return_items(
            order_id,
            sku="NON_EXISTENT_SKU",
            qty=-5,
            return_date=date(2023, 5, 9),
        )


def test_ac8_6_precedence_sku_check_third(service: OrderService):
    # SHIPPED order + valid date + invalid SKU + invalid qty.
    # Status and date are valid, so SKU check triggers next -> ValidationError.
    order_id = helper_create_shipped_order(
        service, [("SKU1", 5)], ship_date=date(2023, 5, 10)
    )
    with pytest.raises(ValidationError):
        service.return_items(
            order_id,
            sku="NON_EXISTENT_SKU",
            qty=-5,
            return_date=date(2023, 5, 12),
        )


def test_ac8_6_precedence_qty_check_fourth(service: OrderService):
    # SHIPPED order + valid date + valid SKU + invalid qty.
    # Status, date, and SKU are valid, so qty check triggers last -> ValidationError.
    order_id = helper_create_shipped_order(
        service, [("SKU1", 5)], ship_date=date(2023, 5, 10)
    )
    with pytest.raises(ValidationError):
        service.return_items(
            order_id,
            sku="SKU1",
            qty=-5,
            return_date=date(2023, 5, 12),
        )
