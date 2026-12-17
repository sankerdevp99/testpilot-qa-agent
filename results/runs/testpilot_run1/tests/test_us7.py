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
        Product(sku="SKU-B02", name="Item B02", unit_price=10.0, zone="B", bin="02"),
        Product(sku="SKU-A10", name="Item A10", unit_price=15.0, zone="A", bin="10"),
        Product(sku="SKU-A01", name="Item A01", unit_price=20.0, zone="A", bin="01"),
        Product(sku="SKU-A2", name="Item A2", unit_price=25.0, zone="A", bin="2"),
    ]
    stock = {
        "SKU-B02": 50,
        "SKU-A10": 50,
        "SKU-A01": 50,
        "SKU-A2": 50,
    }
    return OrderService(catalog=catalog, stock=stock)


# AC7.1: Status validation and error handling for pick_list


def test_ac7_1_pick_list_new_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST1", [("SKU-A01", 2)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_backordered_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST1", [("SKU-A01", 100)])
    service.allocate(order.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_shipped_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST1", [("SKU-A01", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2025, 1, 15))
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_cancelled_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST1", [("SKU-A01", 2)])
    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_unknown_order_id_raises_not_found_error(
    service: OrderService,
):
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


# AC7.2: Pick list contents and sorting logic


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service: OrderService):
    order = service.create_order(
        "CUST1",
        [
            ("SKU-B02", 5),
            ("SKU-A10", 2),
            ("SKU-A01", 3),
        ],
    )
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-A01", "zone": "A", "bin": "01", "qty": 3},
        {"sku": "SKU-A10", "zone": "A", "bin": "10", "qty": 2},
        {"sku": "SKU-B02", "zone": "B", "bin": "02", "qty": 5},
    ]
    assert result == expected


def test_ac7_2_pick_list_plain_string_sorting_for_bins(service: OrderService):
    order = service.create_order(
        "CUST1",
        [
            ("SKU-A10", 1),
            ("SKU-A2", 4),
            ("SKU-A01", 2),
        ],
    )
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-A01", "zone": "A", "bin": "01", "qty": 2},
        {"sku": "SKU-A10", "zone": "A", "bin": "10", "qty": 1},
        {"sku": "SKU-A2", "zone": "A", "bin": "2", "qty": 4},
    ]
    assert result == expected


def test_ac7_2_pick_list_single_item_order(service: OrderService):
    order = service.create_order("CUST1", [("SKU-B02", 10)])
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-B02", "zone": "B", "bin": "02", "qty": 10},
    ]
    assert result == expected
