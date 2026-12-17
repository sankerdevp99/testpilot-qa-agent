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
        Product(sku="SKU-A", name="Widget A", unit_price=10.0, zone="Z1", bin="B01"),
        Product(sku="SKU-B", name="Widget B", unit_price=20.0, zone="Z1", bin="B02"),
        Product(sku="SKU-C", name="Widget C", unit_price=30.0, zone="Z2", bin="B01"),
    ]
    stock = {"SKU-A": 10, "SKU-B": 10, "SKU-C": 10}
    return OrderService(catalog, stock)


def test_ac7_1_generate_pick_list_for_allocated_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-A", 2), ("SKU-B", 3)])
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-A", "zone": "Z1", "bin": "B01", "qty": 2},
        {"sku": "SKU-B", "zone": "Z1", "bin": "B02", "qty": 3},
    ]
    assert result == expected


def test_ac7_1_pick_list_raises_invalid_state_for_new_order(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-A", 1)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_raises_invalid_state_for_backordered_order() -> None:
    catalog = [Product(sku="SKU-A", name="Widget A", unit_price=10.0, zone="Z1", bin="B01")]
    stock = {"SKU-A": 2}
    srv = OrderService(catalog, stock)

    order = srv.create_order("CUST-1", [("SKU-A", 5)])
    srv.allocate(order.order_id, allow_partial=False)

    with pytest.raises(InvalidStateError):
        srv.pick_list(order.order_id)


def test_ac7_1_pick_list_raises_invalid_state_for_shipped_order(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-A", 1)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 5, 1))

    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_raises_invalid_state_for_cancelled_order(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-A", 1)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac2_2_pick_list_unknown_order_id_raises_not_found(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


def test_ac7_2_pick_list_sorted_by_zone_then_bin_plain_string_order() -> None:
    catalog = [
        Product(sku="PROD-B2", name="Product B2", unit_price=10.0, zone="B", bin="2"),
        Product(sku="PROD-A9", name="Product A9", unit_price=15.0, zone="A", bin="9"),
        Product(sku="PROD-A10", name="Product A10", unit_price=20.0, zone="A", bin="10"),
    ]
    stock = {"PROD-B2": 10, "PROD-A9": 10, "PROD-A10": 10}
    srv = OrderService(catalog, stock)

    order = srv.create_order(
        "CUST-1",
        [("PROD-B2", 1), ("PROD-A9", 2), ("PROD-A10", 3)],
    )
    srv.allocate(order.order_id)

    result = srv.pick_list(order.order_id)

    # Plain string sort order:
    # Zone 'A' < Zone 'B'
    # Within Zone 'A', string '10' < string '9'
    expected = [
        {"sku": "PROD-A10", "zone": "A", "bin": "10", "qty": 3},
        {"sku": "PROD-A9", "zone": "A", "bin": "9", "qty": 2},
        {"sku": "PROD-B2", "zone": "B", "bin": "2", "qty": 1},
    ]
    assert result == expected


def test_ac7_2_pick_list_dict_has_exact_keys(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-C", 4)])
    service.allocate(order.order_id)

    result = service.pick_list(order.order_id)

    assert len(result) == 1
    item = result[0]
    assert set(item.keys()) == {"sku", "zone", "bin", "qty"}
    assert item["sku"] == "SKU-C"
    assert item["zone"] == "Z2"
    assert item["bin"] == "B01"
    assert item["qty"] == 4
