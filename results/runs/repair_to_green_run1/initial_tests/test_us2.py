from datetime import date
import pytest
from orders import NotFoundError, OrderService, Product


@pytest.fixture
def service() -> OrderService:
    catalog = [
        Product(sku="SKU1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Widget B", unit_price=25.5, zone="B", bin="02"),
    ]
    stock = {"SKU1": 50, "SKU2": 20}
    return OrderService(catalog=catalog, stock=stock)


def test_ac2_1_get_existing_order(service: OrderService):
    service.create_order("C1", [("SKU1", 2)], priority="EXPRESS")

    retrieved = service.get_order("ORD-0001")

    assert retrieved.order_id == "ORD-0001"
    assert retrieved.customer_id == "C1"
    assert retrieved.priority == "EXPRESS"
    assert retrieved.status == "NEW"
    assert retrieved.shipped_on is None
    assert len(retrieved.lines) == 1
    assert retrieved.lines[0].sku == "SKU1"
    assert retrieved.lines[0].qty == 2
    assert retrieved.lines[0].unit_price == 10.0


def test_ac2_1_get_order_multiple_orders(service: OrderService):
    service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    service.create_order("C2", [("SKU2", 5)], priority="EXPRESS")

    retrieved1 = service.get_order("ORD-0001")
    retrieved2 = service.get_order("ORD-0002")

    assert retrieved1.customer_id == "C1"
    assert retrieved1.lines[0].sku == "SKU1"
    assert retrieved1.priority == "STANDARD"

    assert retrieved2.customer_id == "C2"
    assert retrieved2.lines[0].sku == "SKU2"
    assert retrieved2.priority == "EXPRESS"


def test_ac2_1_get_order_reflects_status_changes(service: OrderService):
    service.create_order("C1", [("SKU1", 2)])

    service.allocate("ORD-0001")
    retrieved_allocated = service.get_order("ORD-0001")
    assert retrieved_allocated.status == "ALLOCATED"

    service.cancel("ORD-0001")
    retrieved_cancelled = service.get_order("ORD-0001")
    assert retrieved_cancelled.status == "CANCELLED"


def test_ac2_2_get_order_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")


def test_ac2_2_quote_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")


def test_ac2_2_allocate_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")


def test_ac2_2_cancel_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")


def test_ac2_2_ship_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2023, 5, 1))


def test_ac2_2_pick_list_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


def test_ac2_2_return_items_unknown_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "SKU1", 1, date(2023, 5, 1))
