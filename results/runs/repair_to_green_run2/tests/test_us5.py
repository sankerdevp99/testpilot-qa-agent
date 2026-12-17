from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
)


@pytest.fixture
def service():
    catalog = [
        Product(sku="SKU1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Widget B", unit_price=20.0, zone="B", bin="02"),
    ]
    stock = {"SKU1": 10, "SKU2": 5}
    return OrderService(catalog=catalog, stock=stock)


def test_ac5_1_cancel_new_order_transitions_to_cancelled(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 2)])
    assert order.status == "NEW"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_allocated_order_transitions_to_cancelled(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 2)])
    service.allocate(order.order_id)

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_backordered_order_transitions_to_cancelled(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 15)])
    service.allocate(order.order_id, allow_partial=False)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_2_cancel_allocated_order_releases_reservations_and_resets_line_reserved(service):
    order = service.create_order(
        customer_id="CUST1",
        lines=[("SKU1", 4), ("SKU2", 3)],
    )
    service.allocate(order.order_id)

    assert service.available("SKU1") == 6
    assert service.available("SKU2") == 2
    assert service.on_hand("SKU1") == 10
    assert service.on_hand("SKU2") == 5

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert cancelled_order.lines[0].reserved == 4
    assert cancelled_order.lines[1].reserved == 3

    saved_order = service.get_order(order.order_id)
    assert saved_order.lines[0].reserved == 4
    assert saved_order.lines[1].reserved == 3

    assert service.available("SKU1") == 10
    assert service.available("SKU2") == 5
    assert service.on_hand("SKU1") == 10
    assert service.on_hand("SKU2") == 5


def test_ac5_2_cancel_partially_allocated_backordered_order_releases_partial_reservations(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 15)])
    service.allocate(order.order_id, allow_partial=True)

    fetched = service.get_order(order.order_id)
    assert fetched.status == "BACKORDERED"
    assert fetched.lines[0].reserved == 10
    assert service.available("SKU1") == 0
    assert service.on_hand("SKU1") == 10

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert cancelled_order.lines[0].reserved == 10

    assert service.available("SKU1") == 10
    assert service.on_hand("SKU1") == 10


def test_ac5_3_cancel_shipped_order_raises_invalid_state_error(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 15))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac5_3_cancel_already_cancelled_order_raises_invalid_state_error(service):
    order = service.create_order(customer_id="CUST1", lines=[("SKU1", 2)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac2_2_cancel_unknown_order_raises_not_found_error(service):
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")
