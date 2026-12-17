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
        Product(sku="SKU1", name="Widget", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Gadget", unit_price=20.0, zone="A", bin="02"),
        Product(sku="SKU3", name="Doohickey", unit_price=15.0, zone="B", bin="01"),
    ]


@pytest.fixture
def stock_dict() -> dict[str, int]:
    return {
        "SKU1": 10,
        "SKU2": 15,
        "SKU3": 5,
    }


@pytest.fixture
def service(catalog: list[Product], stock_dict: dict[str, int]) -> OrderService:
    return OrderService(catalog=catalog, stock=stock_dict)


# AC4.1: Only NEW or BACKORDERED orders can be allocated; any other status raises InvalidStateError.

def test_ac4_1_allocate_shipped_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, ship_date=date(2023, 5, 1))

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_cancelled_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_already_allocated_order_raises_invalid_state_error(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 2)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac2_2_allocate_unknown_order_id_raises_not_found_error(service: OrderService):
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")


# AC4.2: If available stock covers every line's outstanding qty, all of it is reserved and status becomes ALLOCATED.

def test_ac4_2_full_allocation_success_reserves_stock_status_allocated(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4)])
    allocated_order = service.allocate(order.order_id)

    assert allocated_order.status == "ALLOCATED"
    assert allocated_order.lines[0].reserved == 4
    assert service.available("SKU1") == 6
    assert service.on_hand("SKU1") == 10


# AC4.3: allocate(order_id, allow_partial=False): if any line cannot be fully covered, nothing is reserved and status becomes BACKORDERED.

def test_ac4_3_allow_partial_false_insufficient_stock_reserves_nothing_sets_backordered(catalog: list[Product]):
    stock = {"SKU1": 3, "SKU2": 10}
    service = OrderService(catalog=catalog, stock=stock)
    order = service.create_order("CUST1", [("SKU1", 5), ("SKU2", 4)])

    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert result.lines[1].reserved == 0
    assert service.available("SKU1") == 3
    assert service.available("SKU2") == 10


def test_ac4_3_allow_partial_false_express_priority_insufficient_stock_reserves_nothing(catalog: list[Product]):
    stock = {"SKU1": 3}
    service = OrderService(catalog=catalog, stock=stock)
    order = service.create_order("CUST1", [("SKU1", 5)], priority="EXPRESS")

    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU1") == 3


# AC4.4: allocate(order_id, allow_partial=True): if any line cannot be fully covered, each line reserves min(available, outstanding qty) and status becomes BACKORDERED.

def test_ac4_4_allow_partial_true_reserves_partial_stock_sets_backordered(catalog: list[Product]):
    stock = {"SKU1": 3, "SKU2": 10}
    service = OrderService(catalog=catalog, stock=stock)
    order = service.create_order("CUST1", [("SKU1", 5), ("SKU2", 4)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 3
    assert result.lines[1].reserved == 4
    assert service.available("SKU1") == 0
    assert service.available("SKU2") == 6


def test_ac4_4_allow_partial_true_with_zero_available_stock(catalog: list[Product]):
    stock = {"SKU1": 0}
    service = OrderService(catalog=catalog, stock=stock)
    order = service.create_order("CUST1", [("SKU1", 5)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU1") == 0


# AC4.5: Re-allocating a BACKORDERED order reserves only outstanding units; once every line is fully reserved status becomes ALLOCATED.

def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(catalog: list[Product]):
    stock = {"SKU1": 5}
    service = OrderService(catalog=catalog, stock=stock)

    # Reserve 2 units using a temporary order
    temp_order = service.create_order("CUST0", [("SKU1", 2)])
    service.allocate(temp_order.order_id)
    assert service.available("SKU1") == 3

    # First allocation of main order: partial allocation of 3 units out of 5
    order = service.create_order("CUST1", [("SKU1", 5)])
    partially_allocated = service.allocate(order.order_id, allow_partial=True)
    assert partially_allocated.status == "BACKORDERED"
    assert partially_allocated.lines[0].reserved == 3
    assert service.available("SKU1") == 0

    # Cancel temporary order to free up 2 units, making available stock 2
    service.cancel(temp_order.order_id)
    assert service.available("SKU1") == 2

    # Re-allocate order: outstanding qty is 5 - 3 = 2, which matches available 2
    reallocated = service.allocate(order.order_id)
    assert reallocated.status == "ALLOCATED"
    assert reallocated.lines[0].reserved == 5
    assert service.available("SKU1") == 0
    assert service.on_hand("SKU1") == 5


# AC4.6: line.reserved shows units currently reserved for each line.

def test_ac4_6_line_reserved_reflects_current_reservations(service: OrderService):
    order = service.create_order("CUST1", [("SKU1", 4), ("SKU2", 7)])
    allocated_order = service.allocate(order.order_id)

    assert len(allocated_order.lines) == 2
    assert allocated_order.lines[0].sku == "SKU1"
    assert allocated_order.lines[0].reserved == 4
    assert allocated_order.lines[1].sku == "SKU2"
    assert allocated_order.lines[1].reserved == 7
