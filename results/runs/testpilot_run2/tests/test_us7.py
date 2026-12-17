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
        Product(sku="SKU-100", name="Item 100", unit_price=10.0, zone="B", bin="02"),
        Product(sku="SKU-200", name="Item 200", unit_price=20.0, zone="A", bin="10"),
        Product(sku="SKU-300", name="Item 300", unit_price=15.0, zone="A", bin="01"),
        Product(sku="SKU-400", name="Item 400", unit_price=5.0, zone="A", bin="2"),
    ]
    stock = {
        "SKU-100": 100,
        "SKU-200": 100,
        "SKU-300": 100,
        "SKU-400": 100,
    }
    return OrderService(catalog=catalog, stock=stock)


def test_ac7_1_pick_list_status_new_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-100", 2)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_status_backordered_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-100", 150)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_status_shipped_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-100", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_status_cancelled_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-100", 2)])
    service.allocate(order.order_id)
    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac2_2_pick_list_unknown_order_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


def test_ac7_2_pick_list_returns_dict_rows_sorted_by_zone_then_bin(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST-1",
        [("SKU-100", 5), ("SKU-200", 3), ("SKU-300", 10)],
    )
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-300", "zone": "A", "bin": "01", "qty": 10},
        {"sku": "SKU-200", "zone": "A", "bin": "10", "qty": 3},
        {"sku": "SKU-100", "zone": "B", "bin": "02", "qty": 5},
    ]
    assert result == expected


def test_ac7_2_pick_list_plain_string_sorting_for_bins(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST-1",
        [("SKU-400", 2), ("SKU-200", 4)],
    )
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-200", "zone": "A", "bin": "10", "qty": 4},
        {"sku": "SKU-400", "zone": "A", "bin": "2", "qty": 2},
    ]
    assert result == expected


def test_ac7_2_pick_list_single_line_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-100", 1)])
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-100", "zone": "B", "bin": "02", "qty": 1},
    ]
    assert result == expected
