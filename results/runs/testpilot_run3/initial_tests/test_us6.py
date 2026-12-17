from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
)


@pytest.fixture
def sample_catalog() -> list[Product]:
    return [
        Product(sku="SKU-001", name="Widget A", unit_price=25.0, zone="A", bin="A-01"),
        Product(sku="SKU-002", name="Widget B", unit_price=50.0, zone="B", bin="B-01"),
    ]


@pytest.fixture
def service(sample_catalog: list[Product]) -> OrderService:
    stock = {"SKU-001": 10, "SKU-002": 5}
    return OrderService(catalog=sample_catalog, stock=stock)


def test_ac6_1_ship_allocated_order_success(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU-001", 3)])
    service.allocate(order.order_id)

    ship_date = date(2023, 10, 1)
    shipped_order = service.ship(order.order_id, ship_date)

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 1)


def test_ac6_1_ship_new_status_raises_invalid_state_error(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU-001", 3)])
    # Status is NEW

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_backordered_status_raises_invalid_state_error(service: OrderService) -> None:
    # Demand exceeds available stock (15 > 10)
    order = service.create_order("CUST1", [("SKU-001", 15)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_shipped_status_raises_invalid_state_error(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU-001", 3)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 2))


def test_ac6_1_ship_cancelled_status_raises_invalid_state_error(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU-001", 3)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac2_2_ship_unknown_order_raises_not_found(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2023, 10, 1))


def test_ac6_2_ship_reduces_on_hand_clears_reserved_available_unchanged(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU-001", 4), ("SKU-002", 2)])
    service.allocate(order.order_id)

    # Before shipping state verification
    assert service.on_hand("SKU-001") == 10
    assert service.available("SKU-001") == 6
    assert service.on_hand("SKU-002") == 5
    assert service.available("SKU-002") == 3

    ship_date = date(2023, 10, 1)
    shipped_order = service.ship(order.order_id, ship_date)

    # Status and shipping date verification
    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 1)

    # Line reservation verification
    for line in shipped_order.lines:
        assert line.reserved == 0

    # Stock state verification after shipping
    assert service.on_hand("SKU-001") == 6
    assert service.available("SKU-001") == 6
    assert service.on_hand("SKU-002") == 3
    assert service.available("SKU-002") == 3
