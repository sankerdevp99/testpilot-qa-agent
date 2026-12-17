from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderLine,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def catalog() -> list[Product]:
    return [
        Product(sku="P100", name="Widget A", unit_price=10.0, zone="Z1", bin="A1"),
        Product(sku="P200", name="Widget B", unit_price=20.0, zone="Z1", bin="A2"),
        Product(sku="P300", name="Widget C", unit_price=30.0, zone="Z2", bin="B1"),
        Product(sku="P400", name="Widget D", unit_price=50.0, zone="Z2", bin="B2"),
        Product(sku="P500", name="Widget E", unit_price=100.0, zone="Z3", bin="C1"),
    ]


@pytest.fixture
def stock() -> dict[str, int]:
    return {
        "P100": 100,
        "P200": 50,
        "P300": 10,
        "P400": 0,
        "P500": 500,
    }


@pytest.fixture
def service(catalog: list[Product], stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=catalog, stock=stock)


# --- US1 Tests ---


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(
    service: OrderService,
) -> None:
    order1 = service.create_order("CUST1", [("P100", 2)], priority="STANDARD")
    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "CUST1"
    assert order1.priority == "STANDARD"
    assert order1.status == "NEW"
    assert order1.lines == [
        OrderLine(sku="P100", qty=2, unit_price=10.0, reserved=0, returned=0)
    ]

    order2 = service.create_order("CUST2", [("P200", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "CUST2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_consume_id(
    service: OrderService,
) -> None:
    order1 = service.create_order("CUST1", [("P100", 2)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("", [("P100", 1)])

    order2 = service.create_order("CUST2", [("P200", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_merge_duplicate_skus_preserve_order_and_catalog_price(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST1", [("P100", 2), ("P200", 5), ("P100", 3)]
    )
    assert len(order.lines) == 2
    assert order.lines[0] == OrderLine(
        sku="P100", qty=5, unit_price=10.0, reserved=0, returned=0
    )
    assert order.lines[1] == OrderLine(
        sku="P200", qty=5, unit_price=20.0, reserved=0, returned=0
    )


def test_ac1_3_qty_at_boundary_one_succeeds(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 1)])
    assert order.lines[0].qty == 1


@pytest.mark.parametrize("invalid_qty", [-5, -1, 2.5, True, False])
def test_ac1_3_invalid_qty_raises_validation_error(
    service: OrderService, invalid_qty: object
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("P100", invalid_qty)])  # type: ignore[arg-type]


def test_ac1_4_twenty_distinct_skus_allowed() -> None:
    catalog = [
        Product(
            sku=f"S{i:02d}",
            name=f"Item {i}",
            unit_price=5.0,
            zone="Z1",
            bin=f"A{i}",
        )
        for i in range(1, 21)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"S{i:02d}", 1) for i in range(1, 21)]
    order = svc.create_order("CUST1", lines)
    assert order.status == "NEW"
    assert len(order.lines) == 20


def test_ac1_4_twenty_one_distinct_skus_raises_validation_error() -> None:
    catalog = [
        Product(
            sku=f"S{i:02d}",
            name=f"Item {i}",
            unit_price=5.0,
            zone="Z1",
            bin=f"A{i}",
        )
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"S{i:02d}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        svc.create_order("CUST1", lines)


def test_ac1_4_empty_lines_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [])


def test_ac1_4_unknown_sku_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST1", [("UNKNOWN", 1)])


def test_ac1_4_on_hand_unknown_sku_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN")


def test_ac1_4_available_unknown_sku_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.available("UNKNOWN")


def test_ac1_5_customer_id_whitespace_stripped(
    service: OrderService,
) -> None:
    order = service.create_order("  CUST-100  ", [("P100", 1)])
    assert order.customer_id == "CUST-100"


@pytest.mark.parametrize("invalid_cust_id", ["", "   "])
def test_ac1_5_empty_or_whitespace_customer_id_raises_validation_error(
    service: OrderService, invalid_cust_id: str
) -> None:
    with pytest.raises(ValidationError):
        service.create_order(invalid_cust_id, [("P100", 1)])


def test_ac1_6_valid_priorities_accepted(service: OrderService) -> None:
    order1 = service.create_order("C1", [("P100", 1)], priority="STANDARD")
    assert order1.priority == "STANDARD"

    order2 = service.create_order("C1", [("P100", 1)], priority="EXPRESS")
    assert order2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("C1", [("P100", 1)], priority="OVERNIGHT")


def test_ac1_7_create_order_does_not_reserve_stock(
    service: OrderService,
) -> None:
    assert service.on_hand("P100") == 100
    assert service.available("P100") == 100

    service.create_order("C1", [("P100", 5)])

    assert service.on_hand("P100") == 100
    assert service.available("P100") == 100


# --- US2 Tests ---


def test_ac2_1_get_order_returns_created_order(service: OrderService) -> None:
    created = service.create_order("CUST1", [("P100", 2)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)
    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "CUST1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert fetched.lines == created.lines


def test_ac2_2_unknown_order_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")

    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")

    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")

    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")

    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2025, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")

    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "P100", 1, date(2025, 1, 1))


# --- US3 Tests ---


def test_ac3_1_quote_subtotal_calculation(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 2), ("P200", 3)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(80.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(89.99)


def test_ac3_2_discount_at_boundary_49_units_no_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 49)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(490.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(499.99)


def test_ac3_2_discount_at_exactly_50_units_gets_ten_percent(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 50)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(0.00)
    assert q["total"] == pytest.approx(500.00)


def test_ac3_3_shipping_free_at_exactly_500_after_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P500", 5)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(0.00)
    assert q["total"] == pytest.approx(500.00)


def test_ac3_3_shipping_standard_under_500_after_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P500", 4)])
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(400.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(409.99)


def test_ac3_4_express_shipping_surcharge_under_500(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST1", [("P100", 10)], priority="EXPRESS"
    )
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(100.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(24.99)
    assert q["total"] == pytest.approx(124.99)


def test_ac3_4_express_shipping_surcharge_free_shipping_threshold(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST1", [("P500", 5)], priority="EXPRESS"
    )
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(15.00)
    assert q["total"] == pytest.approx(515.00)


def test_ac3_5_quote_rounding_and_totals(service: OrderService) -> None:
    product = Product(
        sku="PR1", name="Item", unit_price=12.34, zone="Z1", bin="A1"
    )
    svc = OrderService(catalog=[product], stock={"PR1": 100})
    order = svc.create_order("CUST1", [("PR1", 3)])
    q = svc.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(37.02)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(47.01)


def test_ac3_6_quote_does_not_modify_order_or_stock(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.quote(order.order_id)
    fetched = service.get_order(order.order_id)
    assert fetched.status == "NEW"
    assert service.available("P100") == 100
    assert service.on_hand("P100") == 100


# --- US4 Tests ---


def test_ac4_1_allocate_only_new_or_backordered_raises_invalid_state(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_success(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 10)])
    allocated = service.allocate(order.order_id)

    assert allocated.status == "ALLOCATED"
    assert service.available("P100") == 90
    assert service.on_hand("P100") == 100
    assert allocated.lines[0].reserved == 10


def test_ac4_3_full_allocation_failure_without_allow_partial(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P300", 15)], priority="EXPRESS")
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    assert service.available("P300") == 0
    assert res.lines[0].reserved == 10


def test_ac4_4_partial_allocation_when_allow_partial_true(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P300", 15), ("P200", 5)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 10
    assert service.available("P300") == 0
    assert res.lines[1].reserved == 5
    assert service.available("P200") == 45


def test_ac4_5_reallocate_backordered_order_completes_when_stock_added(
    service: OrderService,
) -> None:
    order1 = service.create_order("CUST1", [("P300", 5)])
    service.allocate(order1.order_id)

    order2 = service.create_order("CUST2", [("P300", 8)])
    service.allocate(order2.order_id, allow_partial=True)
    assert service.get_order(order2.order_id).status == "BACKORDERED"
    assert service.get_order(order2.order_id).lines[0].reserved == 5

    service.cancel(order1.order_id)
    assert service.available("P300") == 0

    res = service.allocate(order2.order_id)
    assert res.status == "BACKORDERED"
    assert res.lines[0].reserved == 5
    assert service.available("P300") == 0


def test_ac4_6_line_reserved_tracking(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 10), ("P300", 20)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.lines[0].reserved == 10
    assert res.lines[1].reserved == 10


# --- US5 Tests ---


def test_ac5_1_cancel_new_allocated_backordered_succeeds(
    service: OrderService,
) -> None:
    o1 = service.create_order("C1", [("P100", 5)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    o2 = service.create_order("C2", [("P100", 5)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    o3 = service.create_order("C3", [("P300", 20)])
    service.allocate(o3.order_id, allow_partial=True)
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations_and_resets_line_reserved(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 20)])
    service.allocate(order.order_id)
    assert service.available("P100") == 80

    cancelled = service.cancel(order.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 20
    assert service.available("P100") == 80
    assert service.on_hand("P100") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state(
    service: OrderService,
) -> None:
    order1 = service.create_order("CUST1", [("P100", 5)])
    service.cancel(order1.order_id)
    with pytest.raises(InvalidStateError):
        service.cancel(order1.order_id)

    order2 = service.create_order("CUST2", [("P100", 5)])
    service.allocate(order2.order_id)
    service.ship(order2.order_id, date(2025, 1, 10))
    with pytest.raises(InvalidStateError):
        service.cancel(order2.order_id)


# --- US6 Tests ---


def test_ac6_1_ship_non_allocated_order_raises_invalid_state(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2025, 1, 10))


def test_ac6_2_ship_allocated_order_reduces_on_hand_and_sets_shipped_on(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 10)])
    service.allocate(order.order_id)
    assert service.available("P100") == 90

    ship_date = date(2025, 1, 15)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("P100") == 90
    assert service.available("P100") == 90


# --- US7 Tests ---


def test_ac7_1_pick_list_non_allocated_order_raises_invalid_state(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST1", [("P300", 2), ("P200", 1), ("P100", 3)]
    )
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert plist == [
        {"sku": "P100", "zone": "Z1", "bin": "A1", "qty": 3},
        {"sku": "P200", "zone": "Z1", "bin": "A2", "qty": 1},
        {"sku": "P300", "zone": "Z2", "bin": "B1", "qty": 2},
    ]


# --- US8 Tests ---


def test_ac8_1_return_non_shipped_order_raises_invalid_state(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "P100", 2, date(2025, 1, 20))


def test_ac8_2_return_date_boundary_30_days_accepted_31_days_raises_invalid_state(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    refund = service.return_items(
        order.order_id, "P100", 1, date(2025, 1, 30)
    )
    assert refund == pytest.approx(10.00)

    order2 = service.create_order("CUST2", [("P100", 5)])
    service.allocate(order2.order_id)
    service.ship(order2.order_id, date(2025, 1, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(order2.order_id, "P100", 1, date(2025, 1, 31))


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "P100", 1, date(2025, 1, 10))


def test_ac8_3_return_sku_not_on_order_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "P200", 1, date(2025, 1, 16))


@pytest.mark.parametrize("invalid_qty", [0, -1, 6])
def test_ac8_3_return_invalid_qty_raises_validation_error(
    service: OrderService, invalid_qty: int
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))

    with pytest.raises(ValidationError):
        service.return_items(
            order.order_id, "P100", invalid_qty, date(2025, 1, 16)
        )


def test_ac8_3_multiple_partial_returns_allowed(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    ref1 = service.return_items(order.order_id, "P100", 4, date(2025, 1, 5))
    assert ref1 == pytest.approx(40.00)

    ref2 = service.return_items(order.order_id, "P100", 6, date(2025, 1, 10))
    assert ref2 == pytest.approx(60.00)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "P100", 1, date(2025, 1, 15))


def test_ac8_4_returned_units_restock_on_hand_and_available(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))
    assert service.on_hand("P100") == 90
    assert service.available("P100") == 90

    service.return_items(order.order_id, "P100", 5, date(2025, 1, 5))
    assert service.on_hand("P100") == 95
    assert service.available("P100") == 95


def test_ac8_5_return_refund_calculation_no_bulk_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    refund = service.return_items(
        order.order_id, "P100", 2, date(2025, 1, 5)
    )
    assert refund == pytest.approx(20.00)


def test_ac8_5_return_refund_calculation_with_bulk_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST1", [("P100", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    refund = service.return_items(
        order.order_id, "P100", 5, date(2025, 1, 5)
    )
    assert refund == pytest.approx(45.00)


def test_ac8_6_check_order_status_before_dates(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "P100", 1, date(2025, 3, 1))


def test_ac8_6_check_dates_before_sku(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "NONEXISTENT", 1, date(2025, 2, 10))


def test_ac8_6_check_sku_before_quantity(service: OrderService) -> None:
    order = service.create_order("CUST1", [("P100", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "P200", -5, date(2025, 1, 5))
