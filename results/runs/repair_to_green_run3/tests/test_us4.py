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
        Product(sku="SKU-1", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-2", name="Widget B", unit_price=20.0, zone="B", bin="02"),
    ]


def test_ac4_1_allocate_new_order_success(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order = service.create_order("C1", [("SKU-1", 5)])
    assert order.status == "NEW"

    result = service.allocate(order.order_id)
    assert result.status == "ALLOCATED"


def test_ac4_1_allocate_backordered_order_success(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order_ship = service.create_order("C1", [("SKU-1", 10)])
    service.allocate(order_ship.order_id)
    service.ship(order_ship.order_id, date(2023, 5, 1))

    order_b = service.create_order("C2", [("SKU-1", 10)])
    service.allocate(order_b.order_id, allow_partial=False)
    assert service.get_order(order_b.order_id).status == "BACKORDERED"

    service.return_items(order_ship.order_id, "SKU-1", 10, date(2023, 5, 2))
    result = service.allocate(order_b.order_id)
    assert result.status == "ALLOCATED"


def test_ac4_1_allocate_invalid_status_allocated_raises_error(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_invalid_status_shipped_raises_error(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order = service.create_order("C1", [("SKU-1", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 5, 1))

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_invalid_status_cancelled_raises_error(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order = service.create_order("C1", [("SKU-1", 5)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_reduces_available_stock(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order = service.create_order("C1", [("SKU-1", 4)])

    result = service.allocate(order.order_id)

    assert result.status == "ALLOCATED"
    assert result.lines[0].reserved == 4
    assert service.available("SKU-1") == 6
    assert service.on_hand("SKU-1") == 10


def test_ac4_3_allocate_fails_when_short_allow_partial_false(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 9})
    order = service.create_order("C1", [("SKU-1", 10)])

    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU-1") == 9
    assert service.on_hand("SKU-1") == 9


def test_ac4_3_allocate_express_order_fails_when_short_allow_partial_false(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 0})
    order = service.create_order("C1", [("SKU-1", 10)], priority="EXPRESS")

    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU-1") == 0


def test_ac4_4_partial_allocation_reserves_available_stock(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 3})
    order = service.create_order("C1", [("SKU-1", 10)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 3
    assert service.available("SKU-1") == 0
    assert service.on_hand("SKU-1") == 3


def test_ac4_4_partial_allocation_zero_available_stock(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 0})
    order = service.create_order("C1", [("SKU-1", 5)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU-1") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})
    order1 = service.create_order("C1", [("SKU-1", 6)])
    service.allocate(order1.order_id)
    service.ship(order1.order_id, date(2023, 5, 1))

    order2 = service.create_order("C2", [("SKU-1", 10)])
    res_partial = service.allocate(order2.order_id, allow_partial=True)

    assert res_partial.status == "BACKORDERED"
    assert res_partial.lines[0].reserved == 4
    assert service.available("SKU-1") == 0

    service.return_items(order1.order_id, "SKU-1", 6, date(2023, 5, 2))
    assert service.available("SKU-1") == 6

    res_final = service.allocate(order2.order_id)
    assert res_final.status == "ALLOCATED"
    assert res_final.lines[0].reserved == 10
    assert service.available("SKU-1") == 0


def test_ac4_6_line_reserved_tracks_units_per_line(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 5, "SKU-2": 2})
    order = service.create_order("C1", [("SKU-1", 5), ("SKU-2", 5)])

    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert len(result.lines) == 2
    assert result.lines[0].sku == "SKU-1"
    assert result.lines[0].reserved == 5
    assert result.lines[1].sku == "SKU-2"
    assert result.lines[1].reserved == 2


def test_ac2_2_allocate_unknown_order_raises_not_found(catalog: list[Product]) -> None:
    service = OrderService(catalog, {"SKU-1": 10})

    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")
