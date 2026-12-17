from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def catalog() -> list[Product]:
    return [
        Product(sku="SKU-001", name="Item 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-002", name="Item 2", unit_price=20.0, zone="B", bin="01"),
        Product(sku="SKU-003", name="Item 3", unit_price=15.0, zone="A", bin="02"),
    ]


@pytest.fixture
def stock() -> dict[str, int]:
    return {"SKU-001": 10, "SKU-002": 5, "SKU-003": 100}


@pytest.fixture
def service(catalog: list[Product], stock: dict[str, int]) -> OrderService:
    return OrderService(catalog, stock)


# --- US1 - Create an order ---


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(
    service: OrderService,
) -> None:
    order1 = service.create_order("CUST-1", [("SKU-001", 1)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"

    order2 = service.create_order("CUST-2", [("SKU-002", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_increment_id_counter(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [])

    order1 = service.create_order("CUST-1", [("SKU-001", 1)])
    assert order1.order_id == "ORD-0001"


def test_ac1_2_merge_duplicate_skus_preserve_order_and_copy_unit_price(
    service: OrderService,
) -> None:
    order = service.create_order(
        "CUST-1", [("SKU-002", 2), ("SKU-001", 3), ("SKU-002", 1)]
    )

    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU-002"
    assert order.lines[0].qty == 3
    assert order.lines[0].unit_price == 20.0
    assert order.lines[1].sku == "SKU-001"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == 10.0


def test_ac1_3_qty_zero_raises_validation_error(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 0)])
    assert order.lines[0].qty == 0


def test_ac1_3_qty_negative_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-001", -1)])


def test_ac1_3_qty_float_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-001", 2.5)])  # type: ignore[arg-type]


def test_ac1_3_qty_bool_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-001", True)])  # type: ignore[arg-type]


def test_ac1_4_unknown_sku_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-UNKNOWN", 1)])


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [])


def test_ac1_4_exactly_20_skus_allowed() -> None:
    cat = [
        Product(
            sku=f"SKU-{i:03d}",
            name=f"P{i}",
            unit_price=10.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 21)
    ]
    stk = {f"SKU-{i:03d}": 10 for i in range(1, 21)}
    svc = OrderService(cat, stk)
    lines = [(f"SKU-{i:03d}", 1) for i in range(1, 21)]

    order = svc.create_order("CUST-1", lines)
    assert len(order.lines) == 20


def test_ac1_4_21_skus_raises_validation_error() -> None:
    cat = [
        Product(
            sku=f"SKU-{i:03d}",
            name=f"P{i}",
            unit_price=10.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 22)
    ]
    stk = {f"SKU-{i:03d}": 10 for i in range(1, 22)}
    svc = OrderService(cat, stk)
    lines = [(f"SKU-{i:03d}", 1) for i in range(1, 22)]

    with pytest.raises(ValidationError):
        svc.create_order("CUST-1", lines)


def test_ac1_5_customer_id_stripped(service: OrderService) -> None:
    order = service.create_order("  CUST-1  ", [("SKU-001", 1)])
    assert order.customer_id == "CUST-1"


def test_ac1_5_empty_customer_id_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])


def test_ac1_5_whitespace_only_customer_id_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-001", 1)])


def test_ac1_6_express_priority_accepted(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 1)], priority="EXPRESS")
    assert order.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-001", 1)], priority="URGENT")


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService) -> None:
    service.create_order("CUST-1", [("SKU-001", 5)])
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac1_7_on_hand_unknown_sku_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.on_hand("SKU-UNKNOWN")


def test_ac1_7_available_unknown_sku_raises_validation_error(
    service: OrderService,
) -> None:
    with pytest.raises(ValidationError):
        service.available("SKU-UNKNOWN")


# --- US2 - Look up an order ---


def test_ac2_1_get_order_returns_matching_order(service: OrderService) -> None:
    created = service.create_order(
        "CUST-1", [("SKU-001", 2)], priority="EXPRESS"
    )
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "CUST-1"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU-001"
    assert fetched.lines[0].qty == 2


def test_ac2_2_get_order_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.get_order("ORD-9999")


def test_ac2_2_quote_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.quote("ORD-9999")


def test_ac2_2_allocate_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.allocate("ORD-9999")


def test_ac2_2_cancel_unknown_order_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.cancel("ORD-9999")


def test_ac2_2_ship_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.ship("ORD-9999", date(2023, 10, 15))


def test_ac2_2_pick_list_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.pick_list("ORD-9999")


def test_ac2_2_return_items_unknown_id_raises_not_found_error(
    service: OrderService,
) -> None:
    with pytest.raises(NotFoundError):
        service.return_items("ORD-9999", "SKU-001", 1, date(2023, 10, 15))


# --- US3 - Price quote ---


def test_ac3_1_quote_standard_shipping_under_threshold(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(20.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(29.99)


def test_ac3_2_discount_at_qty_49_no_discount(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 49)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(490.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(499.99)


def test_ac3_2_discount_at_exactly_50_units(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 50)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(500.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(0.0)
    assert q["total"] == pytest.approx(500.0)


def test_ac3_3_shipping_free_at_exactly_500_after_discount(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-003", 40)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(600.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(0.0)
    assert q["total"] == pytest.approx(600.0)


def test_ac3_4_express_shipping_surcharge_standard_and_free(
    service: OrderService,
) -> None:
    ord1 = service.create_order(
        "CUST-1", [("SKU-001", 2)], priority="EXPRESS"
    )
    q1 = service.quote(ord1.order_id)
    assert q1["shipping"] == pytest.approx(24.99)
    assert q1["total"] == pytest.approx(44.99)

    ord2 = service.create_order(
        "CUST-1", [("SKU-003", 40)], priority="EXPRESS"
    )
    q2 = service.quote(ord2.order_id)
    assert q2["shipping"] == pytest.approx(15.0)
    assert q2["total"] == pytest.approx(615.0)


def test_ac3_6_quote_does_not_change_order_or_stock(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.quote(order.order_id)

    assert service.get_order(order.order_id).status == "ALLOCATED"
    assert service.available("SKU-001") == 8
    assert service.on_hand("SKU-001") == 10


# --- US4 - Allocate stock ---


def test_ac4_1_allocate_shipped_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_1_allocate_cancelled_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_full_allocation_success(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4)])
    allocated = service.allocate(order.order_id)

    assert allocated.status == "ALLOCATED"
    assert service.available("SKU-001") == 6
    assert service.on_hand("SKU-001") == 10
    assert service.get_order(order.order_id).lines[0].reserved == 4


def test_ac4_3_no_partial_allocation_when_allow_partial_false(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4), ("SKU-002", 10)])
    res = service.allocate(order.order_id, allow_partial=False)

    assert res.status == "BACKORDERED"
    fetched = service.get_order(order.order_id)
    assert fetched.lines[0].reserved == 0
    assert fetched.lines[1].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.available("SKU-002") == 5


def test_ac4_4_partial_allocation_when_allow_partial_true(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4), ("SKU-002", 10)])
    res = service.allocate(order.order_id, allow_partial=True)

    assert res.status == "BACKORDERED"
    fetched = service.get_order(order.order_id)
    assert fetched.lines[0].reserved == 4
    assert fetched.lines[1].reserved == 5
    assert service.available("SKU-001") == 6
    assert service.available("SKU-002") == 0


def test_ac4_5_reallocate_backordered_order_completes_allocation(
    service: OrderService,
) -> None:
    ord1 = service.create_order("CUST-1", [("SKU-002", 6)])
    service.allocate(ord1.order_id, allow_partial=True)

    ord2 = service.create_order("CUST-2", [("SKU-002", 3)])
    service.allocate(ord2.order_id, allow_partial=True)
    assert service.get_order(ord2.order_id).status == "BACKORDERED"

    service.cancel(ord1.order_id)
    assert service.available("SKU-002") == 5

    res2 = service.allocate(ord2.order_id)
    assert res2.status == "ALLOCATED"
    assert service.get_order(ord2.order_id).lines[0].reserved == 3
    assert service.available("SKU-002") == 2


# --- US5 - Cancel an order ---


def test_ac5_1_cancel_new_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    assert order.status == "NEW"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_allocated_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_backordered_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id, allow_partial=False)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    cancelled_order = service.cancel(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_2_release_reservations_allocated(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4), ("SKU-002", 2)])
    service.allocate(order.order_id)

    assert service.available("SKU-001") == 6
    assert service.available("SKU-002") == 3
    assert service.on_hand("SKU-001") == 10
    assert service.on_hand("SKU-002") == 5

    cancelled_order = service.cancel(order.order_id)
    fetched_order = service.get_order(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert fetched_order.lines[0].reserved == 4
    assert fetched_order.lines[1].reserved == 2
    assert service.available("SKU-001") == 6
    assert service.available("SKU-002") == 3
    assert service.on_hand("SKU-001") == 10
    assert service.on_hand("SKU-002") == 5


def test_ac5_2_release_reservations_partially_allocated_backordered(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id, allow_partial=True)

    assert service.get_order(order.order_id).status == "BACKORDERED"
    assert service.get_order(order.order_id).lines[0].reserved == 10
    assert service.available("SKU-001") == 0
    assert service.on_hand("SKU-001") == 10

    cancelled_order = service.cancel(order.order_id)
    fetched_order = service.get_order(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert fetched_order.lines[0].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac5_2_cancel_new_order_leaves_stock_and_reservations_unchanged(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 3)])

    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10

    cancelled_order = service.cancel(order.order_id)
    fetched_order = service.get_order(order.order_id)

    assert cancelled_order.status == "CANCELLED"
    assert fetched_order.lines[0].reserved == 0
    assert service.available("SKU-001") == 10
    assert service.on_hand("SKU-001") == 10


def test_ac5_3_cannot_cancel_shipped_order(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))
    assert service.get_order(order.order_id).status == "SHIPPED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac5_3_cannot_cancel_already_cancelled_order(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.cancel(order.order_id)
    assert service.get_order(order.order_id).status == "CANCELLED"

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


# --- US6 - Ship an order ---


def test_ac6_1_ship_new_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 15))


def test_ac6_1_ship_backordered_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 15)])
    service.allocate(order.order_id, allow_partial=True)
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 15))


def test_ac6_1_ship_cancelled_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.cancel(order.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2023, 10, 15))


def test_ac6_2_ship_allocated_order_updates_stock_and_status(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4)])
    service.allocate(order.order_id)

    ship_d = date(2023, 10, 15)
    shipped = service.ship(order.order_id, ship_d)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_d
    assert service.on_hand("SKU-001") == 6
    assert service.available("SKU-001") == 6
    assert service.get_order(order.order_id).lines[0].reserved == 0


# --- US7 - Pick list ---


def test_ac7_1_pick_list_new_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_1_pick_list_shipped_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_sorted_by_zone_and_bin(service: OrderService) -> None:
    order = service.create_order(
        "CUST-1", [("SKU-002", 1), ("SKU-003", 2), ("SKU-001", 3)]
    )
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    expected = [
        {"sku": "SKU-001", "zone": "A", "bin": "01", "qty": 3},
        {"sku": "SKU-003", "zone": "A", "bin": "02", "qty": 2},
        {"sku": "SKU-002", "zone": "B", "bin": "01", "qty": 1},
    ]
    assert plist == expected


# --- US8 - Returns ---


def test_ac8_1_return_items_allocated_order_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 10, 16))


def test_ac8_2_return_date_exactly_30_days_after_shipped_on_succeeds(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(
        order.order_id, "SKU-001", 1, date(2023, 10, 30)
    )
    assert refund == pytest.approx(10.0)


def test_ac8_2_return_date_31_days_after_shipped_on_raises_invalid_state_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 11, 1))


def test_ac8_2_return_date_before_shipped_on_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 10, 14))


def test_ac8_3_return_sku_not_on_order_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-002", 1, date(2023, 10, 16))


def test_ac8_3_return_qty_zero_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 0, date(2023, 10, 16))


def test_ac8_3_return_qty_exceeding_shipped_raises_validation_error(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 15))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 3, date(2023, 10, 16))


def test_ac8_3_multiple_partial_returns_allowed(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    r1 = service.return_items(order.order_id, "SKU-001", 2, date(2023, 10, 5))
    assert r1 == pytest.approx(20.0)

    r2 = service.return_items(order.order_id, "SKU-001", 3, date(2023, 10, 10))
    assert r2 == pytest.approx(30.0)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, date(2023, 10, 11))


def test_ac8_4_return_items_increases_on_hand_and_available(
    service: OrderService,
) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 4)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    assert service.on_hand("SKU-001") == 6
    assert service.available("SKU-001") == 6

    service.return_items(order.order_id, "SKU-001", 2, date(2023, 10, 10))

    assert service.on_hand("SKU-001") == 8
    assert service.available("SKU-001") == 8


def test_ac8_5_refund_without_bulk_discount(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(
        order.order_id, "SKU-001", 2, date(2023, 10, 5)
    )
    assert refund == pytest.approx(20.0)


def test_ac8_5_refund_with_bulk_discount(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-003", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    refund = service.return_items(
        order.order_id, "SKU-003", 5, date(2023, 10, 5)
    )
    assert refund == pytest.approx(67.50)


def test_ac8_6_check_order_status_before_date(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    with pytest.raises(InvalidStateError):
        service.return_items("ORD-0001", "SKU-UNKNOWN", -5, date(2023, 1, 1))


def test_ac8_6_check_date_before_sku(service: OrderService) -> None:
    order = service.create_order("CUST-1", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2023, 10, 1))

    with pytest.raises(InvalidStateError):
        service.return_items(
            order.order_id, "SKU-UNKNOWN", 1, date(2023, 11, 10)
        )
