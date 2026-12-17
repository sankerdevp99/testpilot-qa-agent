from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
)


@pytest.fixture
def catalog() -> list[Product]:
    return [
        Product(sku="SKU-1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-2", name="Widget B", unit_price=20.0, zone="A", bin="02"),
        Product(sku="SKU-3", name="Widget C", unit_price=30.0, zone="B", bin="01"),
    ]


@pytest.fixture
def service(catalog: list[Product]) -> OrderService:
    stock = {"SKU-1": 10, "SKU-2": 2, "SKU-3": 0}
    return OrderService(catalog=catalog, stock=stock)


def test_ac4_1_allocate_allocated_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_shipped_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 15))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_cancelled_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_unknown_order_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")


def test_ac4_2_full_allocation_transitions_status_to_allocated(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 4)])
    updated_order = service.allocate(order.order_id)

    assert updated_order.status == "ALLOCATED"
    assert service.get_order(order.order_id).status == "ALLOCATED"
    assert service.available("SKU-1") == 6
    assert service.on_hand("SKU-1") == 10
    assert updated_order.lines[0].reserved == 4


def test_ac4_3_full_allocation_failure_reserves_nothing_sets_backordered(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 5), ("SKU-2", 3)], priority="EXPRESS")
    updated_order = service.allocate(order.order_id, allow_partial=False)

    assert updated_order.status == "BACKORDERED"
    assert service.get_order(order.order_id).status == "BACKORDERED"
    assert updated_order.lines[0].sku == "SKU-1"
    assert updated_order.lines[0].reserved == 0
    assert updated_order.lines[1].sku == "SKU-2"
    assert updated_order.lines[1].reserved == 0
    assert service.available("SKU-1") == 10
    assert service.available("SKU-2") == 2


def test_ac4_4_partial_allocation_reserves_min_available_and_outstanding(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 5), ("SKU-2", 5)])
    updated_order = service.allocate(order.order_id, allow_partial=True)

    assert updated_order.status == "BACKORDERED"
    assert updated_order.lines[0].sku == "SKU-1"
    assert updated_order.lines[0].reserved == 5
    assert updated_order.lines[1].sku == "SKU-2"
    assert updated_order.lines[1].reserved == 2
    assert service.available("SKU-1") == 5
    assert service.available("SKU-2") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(catalog: list[Product]):
    service = OrderService(catalog=catalog, stock={"SKU-1": 10})

    # Order A is allocated and shipped so we can restock SKU-1 via return
    order_a = service.create_order("C_EXTRA", [("SKU-1", 6)])
    service.allocate(order_a.order_id)
    assert service.available("SKU-1") == 4

    # Order B requires SKU-1 qty 10
    order_b = service.create_order("C1", [("SKU-1", 10)])

    # Partial allocation reserves available 4 units out of 10
    allocated_b = service.allocate(order_b.order_id, allow_partial=True)
    assert allocated_b.status == "BACKORDERED"
    assert allocated_b.lines[0].reserved == 4
    assert service.available("SKU-1") == 0

    # Restock SKU-1 by shipping and returning order A items (+6 units)
    service.ship(order_a.order_id, ship_date=date(2025, 1, 10))
    service.return_items(order_a.order_id, "SKU-1", 6, return_date=date(2025, 1, 11))
    assert service.available("SKU-1") == 6

    # Re-allocate Order B to reserve outstanding 6 units
    reallocated_b = service.allocate(order_b.order_id)
    assert reallocated_b.status == "ALLOCATED"
    assert reallocated_b.lines[0].reserved == 10
    assert service.available("SKU-1") == 0


def test_ac4_6_line_reserved_reflects_reserved_units(service: OrderService):
    order = service.create_order("C1", [("SKU-1", 3), ("SKU-2", 5)])
    updated_order = service.allocate(order.order_id, allow_partial=True)

    lines = updated_order.lines
    assert lines[0].sku == "SKU-1"
    assert lines[0].qty == 3
    assert lines[0].reserved == 3

    assert lines[1].sku == "SKU-2"
    assert lines[1].qty == 5
    assert lines[1].reserved == 2
