import pytest
from orders import (
    OrderService,
    Product,
    OrderLine,
    ValidationError,
)


@pytest.fixture
def sample_catalog() -> list[Product]:
    return [
        Product(sku="SKU1", name="Widget A", unit_price=10.0, zone="Z1", bin="A1"),
        Product(sku="SKU2", name="Widget B", unit_price=20.0, zone="Z1", bin="A2"),
        Product(sku="SKU3", name="Widget C", unit_price=30.0, zone="Z2", bin="B1"),
    ]


@pytest.fixture
def service(sample_catalog: list[Product]) -> OrderService:
    stock = {"SKU1": 100, "SKU2": 50, "SKU3": 10}
    return OrderService(catalog=sample_catalog, stock=stock)


def test_ac1_1_create_order_sequential_ids_and_new_status(service: OrderService) -> None:
    order1 = service.create_order("CUST1", [("SKU1", 2)], priority="STANDARD")
    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "CUST1"
    assert order1.priority == "STANDARD"
    assert order1.status == "NEW"
    assert order1.lines == [
        OrderLine(sku="SKU1", qty=2, unit_price=10.0, reserved=0, returned=0)
    ]

    order2 = service.create_order("CUST2", [("SKU1", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "CUST2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_consume_id(service: OrderService) -> None:
    order1 = service.create_order("CUST1", [("SKU1", 2)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("CUST2", [("INVALID_SKU", 1)])

    order3 = service.create_order("CUST3", [("SKU1", 1)])
    assert order3.order_id == "ORD-0002"


def test_ac1_2_duplicate_skus_merged_in_order_with_catalog_prices(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU1", 2), ("SKU2", 5), ("SKU1", 3)])
    assert len(order.lines) == 2
    assert order.lines[0] == OrderLine(sku="SKU1", qty=5, unit_price=10.0, reserved=0, returned=0)
    assert order.lines[1] == OrderLine(sku="SKU2", qty=5, unit_price=20.0, reserved=0, returned=0)


def test_ac1_3_qty_exactly_one_succeeds(service: OrderService) -> None:
    order = service.create_order("CUST1", [("SKU1", 1)])
    assert order.lines[0].qty == 1


@pytest.mark.parametrize("invalid_qty", [0, -5, 2.5, True, False])
def test_ac1_3_invalid_qty_raises_validation_error(service: OrderService, invalid_qty: object) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("SKU1", invalid_qty)])  # type: ignore[arg-type]


def test_ac1_4_twenty_distinct_skus_allowed() -> None:
    catalog = [
        Product(sku=f"S{i:02d}", name=f"Item {i}", unit_price=5.0, zone="Z1", bin=f"A{i}")
        for i in range(1, 21)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"S{i:02d}", 1) for i in range(1, 21)]
    order = svc.create_order("CUST1", lines)
    assert order.status == "NEW"
    assert len(order.lines) == 20


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [])


def test_ac1_4_unknown_sku_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("UNKNOWN_SKU", 1)])


def test_ac1_4_twenty_one_distinct_skus_raises_validation_error() -> None:
    catalog = [
        Product(sku=f"S{i:02d}", name=f"Item {i}", unit_price=5.0, zone="Z1", bin=f"A{i}")
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"S{i:02d}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("CUST1", lines)


def test_ac1_5_customer_id_stripped(service: OrderService) -> None:
    order = service.create_order("  CUST-100  ", [("SKU1", 1)])
    assert order.customer_id == "CUST-100"


@pytest.mark.parametrize("invalid_cust_id", ["", "   "])
def test_ac1_5_invalid_customer_id_raises_validation_error(
    service: OrderService, invalid_cust_id: str
) -> None:
    with pytest.raises(ValidationError):
        service.create_order(invalid_cust_id, [("SKU1", 1)])


def test_ac1_6_valid_priorities_accepted(service: OrderService) -> None:
    order1 = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert order1.priority == "STANDARD"

    order2 = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert order2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="OVERNIGHT")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService) -> None:
    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100

    service.create_order("C1", [("SKU1", 5)])

    assert service.on_hand("SKU1") == 100
    assert service.available("SKU1") == 100
