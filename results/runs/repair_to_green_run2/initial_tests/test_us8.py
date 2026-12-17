from datetime import date, timedelta
import pytest
from orders import (
    InvalidStateError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def service() -> OrderService:
    catalog = [
        Product(sku="SKU1", name="Product 1", unit_price=10.00, zone="A", bin="01"),
        Product(sku="SKU2", name="Product 2", unit_price=20.00, zone="A", bin="02"),
        Product(sku="SKU_BULK", name="Bulk Product", unit_price=10.00, zone="B", bin="01"),
        Product(sku="SKU_NON_BULK", name="Non-Bulk Product", unit_price=10.00, zone="B", bin="02"),
    ]
    stock = {
        "SKU1": 100,
        "SKU2": 100,
        "SKU_BULK": 100,
        "SKU_NON_BULK": 100,
    }
    return OrderService(catalog=catalog, stock=stock)


def test_ac8_1_return_items_on_non_shipped_order_raises_invalid_state(service: OrderService) -> None:
    order_new = service.create_order("C1", [("SKU1", 5)])

    order_alloc = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_alloc.order_id)

    order_back = service.create_order("C1", [("SKU1", 200)])
    service.allocate(order_back.order_id)

    order_canc = service.create_order("C1", [("SKU1", 5)])
    service.cancel(order_canc.order_id)

    return_date = date(2023, 10, 15)
    for order in [order_new, order_alloc, order_back, order_canc]:
        with pytest.raises(InvalidStateError):
            service.return_items(order.order_id, "SKU1", 1, return_date)


def test_ac8_2_return_date_window_boundaries(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)

    before_ship_date = date(2023, 9, 30)
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, before_ship_date)

    day_0 = ship_date
    refund0 = service.return_items(order.order_id, "SKU1", 1, day_0)
    assert refund0 == pytest.approx(10.00)

    day_30 = ship_date + timedelta(days=30)
    refund30 = service.return_items(order.order_id, "SKU1", 1, day_30)
    assert refund30 == pytest.approx(10.00)

    day_31 = ship_date + timedelta(days=31)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, day_31)


def test_ac8_3_return_items_validation_sku_and_quantity(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)
    valid_date = ship_date + timedelta(days=5)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1.5, valid_date)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", True, valid_date)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 6, valid_date)

    service.return_items(order.order_id, "SKU1", 3, valid_date)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, valid_date)

    refund_remaining = service.return_items(order.order_id, "SKU1", 2, valid_date)
    assert refund_remaining == pytest.approx(20.00)


def test_ac8_4_returned_items_increase_on_hand_and_available(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)
    order = service.create_order("C1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date)

    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90

    service.return_items(order.order_id, "SKU1", 2, ship_date + timedelta(days=1))

    assert service.on_hand("SKU1") == 92
    assert service.available("SKU1") == 92


def test_ac8_5_refund_calculation_bulk_and_shipping(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)

    order_bulk = service.create_order("C1", [("SKU_BULK", 50)], priority="EXPRESS")
    service.allocate(order_bulk.order_id)
    service.ship(order_bulk.order_id, ship_date)

    refund_bulk = service.return_items(order_bulk.order_id, "SKU_BULK", 5, ship_date + timedelta(days=2))
    assert refund_bulk == pytest.approx(45.00)

    order_non_bulk = service.create_order("C2", [("SKU_NON_BULK", 49)])
    service.allocate(order_non_bulk.order_id)
    service.ship(order_non_bulk.order_id, ship_date)

    refund_non_bulk = service.return_items(order_non_bulk.order_id, "SKU_NON_BULK", 5, ship_date + timedelta(days=2))
    assert refund_non_bulk == pytest.approx(50.00)


def test_ac8_6_precedence_of_checks(service: OrderService) -> None:
    ship_date = date(2023, 10, 1)

    order_new = service.create_order("C1", [("SKU1", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(order_new.order_id, "NON_EXISTENT_SKU", -5, date(2023, 9, 1))

    order_shipped = service.create_order("C1", [("SKU1", 5)])
    service.allocate(order_shipped.order_id)
    service.ship(order_shipped.order_id, ship_date)

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, date(2023, 9, 30))

    with pytest.raises(InvalidStateError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, date(2023, 11, 2))

    with pytest.raises(ValidationError):
        service.return_items(order_shipped.order_id, "NON_EXISTENT_SKU", -5, ship_date + timedelta(days=1))
