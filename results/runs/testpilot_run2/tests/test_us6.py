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
        Product(sku="SKU-001", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-002", name="Widget B", unit_price=20.0, zone="B", bin="02"),
    ]
    stock = {"SKU-001": 10, "SKU-002": 5}
    return OrderService(catalog=catalog, stock=stock)


def test_ac6_1_ship_new_status_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 3)])
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_backordered_status_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_shipped_status_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 3)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 2))


def test_ac6_1_ship_cancelled_status_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 3)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 1))


def test_ac6_1_ship_unknown_order_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2023, 10, 1))


def test_ac6_2_ship_allocated_order_updates_status_date_and_reservations(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 6)])
    service.allocate(order.order_id)

    shipped_order = service.ship(order.order_id, date(2023, 10, 1))

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 1)
    assert shipped_order.lines[0].reserved == 0

    retrieved_order = service.get_order(order.order_id)
    assert retrieved_order.status == "SHIPPED"
    assert retrieved_order.shipped_on == date(2023, 10, 1)
    assert retrieved_order.lines[0].reserved == 0


def test_ac6_2_ship_allocated_order_updates_stock_levels(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 6)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU-001") == 10
    assert service.available("SKU-001") == 4

    service.ship(order.order_id, date(2023, 10, 1))

    assert service.on_hand("SKU-001") == 4
    assert service.available("SKU-001") == 4


def test_ac6_2_ship_multi_line_order_updates_all_lines_and_stock(service: OrderService):
    order = service.create_order("CUST-1", [("SKU-001", 3), ("SKU-002", 2)])
    service.allocate(order.order_id)

    shipped_order = service.ship(order.order_id, date(2023, 10, 15))

    assert shipped_order.status == "SHIPPED"
    assert shipped_order.shipped_on == date(2023, 10, 15)
    assert shipped_order.lines[0].reserved == 0
    assert shipped_order.lines[1].reserved == 0

    assert service.on_hand("SKU-001") == 7
    assert service.available("SKU-001") == 7
    assert service.on_hand("SKU-002") == 3
    assert service.available("SKU-002") == 3
