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
        Product(
            sku="SKU-001",
            name="Widget A",
            unit_price=10.0,
            zone="A",
            bin="01",
        ),
        Product(
            sku="SKU-002",
            name="Widget B",
            unit_price=20.0,
            zone="B",
            bin="02",
        ),
    ]


@pytest.fixture
def stock() -> dict[str, int]:
    return {"SKU-001": 10, "SKU-002": 5}


@pytest.fixture
def service(catalog: list[Product], stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=catalog, stock=stock)


# --- AC5.1: Status transitions to CANCELLED from NEW, ALLOCATED, or BACKORDERED ---


def test_ac5_1_cancel_new_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    assert order.status == "NEW"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_allocated_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 4)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_backordered_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 20)])
    service.allocate(order.order_id, allow_partial=False)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


# --- AC5.2: Cancelling releases reservations and resets line.reserved to 0 ---


def test_ac5_2_cancelling_releases_reserved_stock_and_resets_line_reserved(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 4)])

    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10

    service.allocate(order.order_id)
    allocated_order = service.get_order(order.order_id)
    assert allocated_order.lines[0].reserved == 4
    assert service.available("SKU-001") == 6
    assert service.on_hand("SKU-001") == 10

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert cancelled_order.lines[0].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac5_2_cancel_partial_reservation_releases_reserved_stock(
    service: OrderService,
):
    order = service.create_order(
        "CUST-001", [("SKU-001", 4), ("SKU-002", 10)]
    )

    service.allocate(order.order_id, allow_partial=True)
    backordered = service.get_order(order.order_id)
    assert backordered.status == "BACKORDERED"
    assert backordered.lines[0].reserved == 4
    assert backordered.lines[1].reserved == 5
    assert service.available("SKU-001") == 6
    assert service.available("SKU-002") == 0

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert cancelled.lines[1].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.available("SKU-002") == 5


def test_ac5_2_cancelling_does_not_change_on_hand_stock(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 3)])
    service.allocate(order.order_id)
    assert service.on_hand("SKU-001") == 10

    service.cancel(order.order_id)

    assert service.on_hand("SKU-001") == 10


# --- AC5.3: Cancelling SHIPPED or CANCELLED order raises InvalidStateError ---


def test_ac5_3_cancelling_shipped_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac5_3_cancelling_already_cancelled_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


# --- AC2.2: Unknown order id in cancel ---


def test_ac2_2_cancel_unknown_order_raises_not_found_error(
    service: OrderService,
):
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")
