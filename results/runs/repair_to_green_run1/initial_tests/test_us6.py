from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
)


@pytest.fixture
def service() -> OrderService:
    catalog = [
        Product(sku="SKU1", name="Item 1", unit_price=10.0, zone="A", bin="1"),
        Product(sku="SKU2", name="Item 2", unit_price=20.0, zone="B", bin="2"),
    ]
    stock = {"SKU1": 10, "SKU2": 5}
    return OrderService(catalog, stock)


def test_ac6_1_ship_new_order_raises_invalid_state(service: OrderService):
    order = service.create_order("C1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_backordered_order_raises_invalid_state(service: OrderService):
    order = service.create_order("C1", [("SKU1", 15)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "BACKORDERED"
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_already_shipped_order_raises_invalid_state(service: OrderService):
    order = service.create_order("C1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 2))


def test_ac6_1_ship_cancelled_order_raises_invalid_state(service: OrderService):
    order = service.create_order("C1", [("SKU1", 2)])
    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_unknown_order_raises_not_found(service: OrderService):
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2023, 10, 1))


def test_ac6_2_ship_allocated_order_updates_status_and_shipped_on(service: OrderService):
    order = service.create_order("C1", [("SKU1", 4)])
    service.allocate(order.order_id)
    shipped_order = service.ship(order.order_id, date(2023, 10, 1))

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 1)


def test_ac6_2_ship_allocated_order_reduces_on_hand_and_preserves_available(service: OrderService):
    order = service.create_order("C1", [("SKU1", 4)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 6

    service.ship(order.order_id, date(2023, 10, 1))

    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6


def test_ac6_2_ship_allocated_order_resets_line_reserved_to_zero(service: OrderService):
    order = service.create_order("C1", [("SKU1", 4)])
    service.allocate(order.order_id)
    assert order.lines[0].reserved == 4

    shipped_order = service.ship(order.order_id, date(2023, 10, 1))

    assert shipped_order.lines[0].reserved == 0


def test_ac6_2_ship_multi_line_order_reduces_stock_for_all_lines(service: OrderService):
    order = service.create_order("C1", [("SKU1", 4), ("SKU2", 3)])
    service.allocate(order.order_id)
    shipped_order = service.ship(order.order_id, date(2023, 10, 5))

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 5)
    assert shipped_order.lines[0].reserved == 0
    assert shipped_order.lines[1].reserved == 0
    assert service.on_hand("SKU1") == 6
    assert service.available("SKU1") == 6
    assert service.on_hand("SKU2") == 2
    assert service.available("SKU2") == 2
