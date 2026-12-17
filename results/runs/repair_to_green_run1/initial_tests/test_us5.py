import datetime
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
        Product(sku="SKU-001", name="Item 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-002", name="Item 2", unit_price=20.0, zone="B", bin="01"),
    ]
    stock = {"SKU-001": 10, "SKU-002": 5}
    return OrderService(catalog, stock)


def test_ac5_1_cancel_new_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    assert order.status == "NEW"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_allocated_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_backordered_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id, allow_partial=False)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_2_release_reservations_allocated(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4), ("SKU-002", 2)])
    service.allocate(order.order_id)

    assert service.available("SKU-001") == 6
    assert service.available("SKU-002") == 3
    assert service.on_hand("SKU-001") == 10
    assert service.on_hand("SKU-002") == 5

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.lines[0].reserved == 0
    assert cancelled_order.lines[1].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.available("SKU-002") == 5
    assert service.on_hand("SKU-001") == 10
    assert service.on_hand("SKU-002") == 5


def test_ac5_2_release_reservations_partially_allocated_backordered(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id, allow_partial=True)

    assert service.get_order(order.order_id).status == "BACKORDERED"
    assert service.get_order(order.order_id).lines[0].reserved == 10
    assert service.available("SKU-001") == 0
    assert service.on_hand("SKU-001") == 10

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert cancelled_order.lines[0].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac5_2_cancel_new_order_leaves_stock_and_reservations_unchanged(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 3)])

    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert cancelled_order.lines[0].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac5_3_cannot_cancel_shipped_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, datetime.date(2023, 10, 15))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac5_3_cannot_cancel_already_cancelled_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac2_2_cancel_unknown_order_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")
