from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    Order,
    OrderLine,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def sample_catalog() -> list[Product]:
    return [
        Product(sku="SKU1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Widget B", unit_price=20.0, zone="B", bin="02"),
    ]


@pytest.fixture
def sample_stock() -> dict[str, int]:
    return {"SKU1": 100, "SKU2": 50}


@pytest.fixture
def service(sample_catalog: list[Product], sample_stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=sample_catalog, stock=sample_stock)


def test_ac2_1_get_order_returns_identical_order_attributes(service: OrderService) -> None:
    created = service.create_order("C1", [("SKU1", 5)], priority="EXPRESS")
    retrieved = service.get_order("ORD-0001")

    assert retrieved.order_id == "ORD-0001"
    assert retrieved.customer_id == "C1"
    assert retrieved.priority == "EXPRESS"
    assert retrieved.status == "NEW"
    assert retrieved.shipped_on is None
    assert len(retrieved.lines) == 1

    line = retrieved.lines[0]
    assert line.sku == "SKU1"
    assert line.qty == 5
    assert line.unit_price == pytest.approx(10.0)
    assert line.reserved == 0
    assert line.returned == 0


def test_ac2_1_get_order_multiple_orders_retrieved_correctly(service: OrderService) -> None:
    order1 = service.create_order("C1", [("SKU1", 2)], priority="STANDARD")
    order2 = service.create_order("C2", [("SKU2", 3)], priority="EXPRESS")

    fetched1 = service.get_order("ORD-0001")
    fetched2 = service.get_order("ORD-0002")

    assert fetched1.order_id == "ORD-0001"
    assert fetched1.customer_id == "C1"
    assert fetched1.priority == "STANDARD"

    assert fetched2.order_id == "ORD-0002"
    assert fetched2.customer_id == "C2"
    assert fetched2.priority == "EXPRESS"


def test_ac2_2_get_order_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")


def test_ac2_2_quote_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")


def test_ac2_2_allocate_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")


def test_ac2_2_cancel_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")


def test_ac2_2_ship_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", ship_date=date(2023, 1, 15))


def test_ac2_2_pick_list_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


def test_ac2_2_return_items_unknown_id_raises_not_found_error(service: OrderService) -> None:
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", sku="SKU1", qty=1, return_date=date(2023, 1, 15))
