from datetime import date
import pytest
from orders import (
    OrderService,
    Product,
    OrderError,
    ValidationError,
    NotFoundError,
    InvalidStateError,
)


@pytest.fixture
def service():
    catalog = [
        Product(sku="SKU1", name="Product 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Product 2", unit_price=25.5, zone="A", bin="02"),
        Product(sku="SKU3", name="Product 3", unit_price=100.0, zone="B", bin="01"),
    ]
    stock = {
        "SKU1": 100,
        "SKU2": 50,
        "SKU3": 10,
    }
    return OrderService(catalog=catalog, stock=stock)


def test_ac8_1_return_items_shipped_order(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(order.order_id, "SKU1", 2, date(2023, 10, 15))

    assert refund == pytest.approx(20.00)
    updated_order = service.get_order(order.order_id)
    assert updated_order.lines[0].returned == 2


def test_ac8_1_return_items_non_shipped_order_raises_invalid_state(service):
    # NEW status
    new_order = service.create_order("CUST1", [("SKU1", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items(new_order.order_id, "SKU1", 1, date(2023, 10, 15))

    # ALLOCATED status
    alloc_order = service.create_order("CUST2", [("SKU1", 2)])
    service.allocate(alloc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(alloc_order.order_id, "SKU1", 1, date(2023, 10, 15))

    # BACKORDERED status
    back_order = service.create_order("CUST3", [("SKU3", 15)])
    service.allocate(back_order.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.return_items(back_order.order_id, "SKU3", 1, date(2023, 10, 15))

    # CANCELLED status
    canc_order = service.create_order("CUST4", [("SKU1", 2)])
    service.cancel(canc_order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(canc_order.order_id, "SKU1", 1, date(2023, 10, 15))


def test_ac8_2_return_items_exactly_30_days_after_shipped_on(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(order.order_id, "SKU1", 1, date(2023, 10, 31))

    assert refund == pytest.approx(10.00)


def test_ac8_2_return_items_31_days_after_shipped_on_raises_invalid_state(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 11, 1))


def test_ac8_2_return_items_before_shipped_on_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 5))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 1, date(2023, 10, 4))


def test_ac8_3_partial_returns_up_to_total_shipped(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund1 = service.return_items(order.order_id, "SKU1", 2, date(2023, 10, 10))
    assert refund1 == pytest.approx(20.00)
    assert service.get_order(order.order_id).lines[0].returned == 2

    refund2 = service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 11))
    assert refund2 == pytest.approx(30.00)
    assert service.get_order(order.order_id).lines[0].returned == 5


def test_ac8_3_return_qty_exceeding_shipped_minus_returned_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    # Single return exceeding total shipped qty (6 > 5)
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 6, date(2023, 10, 10))

    # Partial return 3 units, leaving 2
    service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 10))

    # Subsequent return exceeding remaining (3 > 2)
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 11))


def test_ac8_3_return_sku_not_in_order_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    # Valid catalog SKU, but not in this order
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU2", 1, date(2023, 10, 10))

    # SKU completely outside catalog
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "UNKNOWN_SKU", 1, date(2023, 10, 10))


def test_ac8_3_return_invalid_qty_raises_validation_error(service):
    order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    # Qty 0
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", 0, date(2023, 10, 10))

    # Negative qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU1", -1, date(2023, 10, 10))


def test_ac8_4_returned_items_increment_on_hand_and_available(service):
    order = service.create_order("CUST1", [("SKU1", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    # After shipping 10 units of SKU1 (stock was 100):
    assert service.on_hand("SKU1") == 90
    assert service.available("SKU1") == 90

    service.return_items(order.order_id, "SKU1", 3, date(2023, 10, 15))

    # Returning 3 units restores on_hand and available to 93
    assert service.on_hand("SKU1") == 93
    assert service.available("SKU1") == 93


def test_ac8_5_refund_calculation_bulk_discount_and_no_discount(service):
    # Order 1: Bulk discount line (qty 50 of SKU1 @ $10.0)
    order_bulk = service.create_order("CUST1", [("SKU1", 50)], priority="EXPRESS")
    service.allocate(order_bulk.order_id)
    service.ship(order_bulk.order_id, date(2023, 10, 1))

    # Return 5 units from bulk line -> 5 * 10.0 * 0.90 = 45.00 (express shipping omitted)
    refund_bulk = service.return_items(order_bulk.order_id, "SKU1", 5, date(2023, 10, 10))
    assert refund_bulk == pytest.approx(45.00)

    # Order 2: Standard line (qty 10 of SKU2 @ $25.50)
    order_std = service.create_order("CUST2", [("SKU2", 10)])
    service.allocate(order_std.order_id)
    service.ship(order_std.order_id, date(2023, 10, 1))

    # Return 2 units from non-bulk line -> 2 * 25.50 = 51.00
    refund_std = service.return_items(order_std.order_id, "SKU2", 2, date(2023, 10, 10))
    assert refund_std == pytest.approx(51.00)


def test_ac8_6_validation_precedence_order(service):
    # Setup order in ALLOCATED state
    alloc_order = service.create_order("CUST1", [("SKU1", 5)])
    service.allocate(alloc_order.order_id)

    # 1. Status check comes before dates/SKU/qty: ALLOCATED + bad date + bad SKU + bad qty -> InvalidStateError
    with pytest.raises(InvalidStateError):
        service.return_items(alloc_order.order_id, "BAD_SKU", -5, date(2020, 1, 1))

    # Setup order in SHIPPED state
    shipped_order = service.create_order("CUST2", [("SKU1", 5)])
    service.allocate(shipped_order.order_id)
    service.ship(shipped_order.order_id, date(2023, 10, 10))

    # 2. Date check before SKU/qty: date < shipped_on + bad SKU + bad qty -> ValidationError for date
    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "BAD_SKU", 0, date(2023, 10, 1))

    # 3. Date check before SKU/qty: date > 30 days + bad SKU + bad qty -> InvalidStateError for date window
    with pytest.raises(InvalidStateError):
        service.return_items(shipped_order.order_id, "BAD_SKU", 0, date(2023, 11, 20))

    # 4. SKU check before quantity: valid date + bad SKU + bad qty -> ValidationError for SKU
    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "BAD_SKU", 0, date(2023, 10, 15))

    # 5. Quantity check: valid date + valid SKU + bad qty -> ValidationError for quantity
    with pytest.raises(ValidationError):
        service.return_items(shipped_order.order_id, "SKU1", 0, date(2023, 10, 15))


def test_ac2_2_return_items_unknown_order_id_raises_not_found(service):
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "SKU1", 1, date(2023, 10, 15))
