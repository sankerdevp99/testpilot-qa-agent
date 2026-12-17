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
        Product(
            sku="SKU-001",
            name="Widget A",
            unit_price=10.0,
            zone="A",
            bin="01",
        ),
        Product(
            sku="SKU-002",
            name="Widget B",
            unit_price=20.0,
            zone="B",
            bin="02",
        ),
        Product(
            sku="SKU-003",
            name="Widget C",
            unit_price=5.0,
            zone="A",
            bin="02",
        ),
        Product(
            sku="SKU-004",
            name="Widget D",
            unit_price=100.0,
            zone="C",
            bin="01",
        ),
    ]


@pytest.fixture
def stock() -> dict[str, int]:
    return {
        "SKU-001": 100,
        "SKU-002": 50,
        "SKU-003": 10,
        "SKU-004": 0,
    }


@pytest.fixture
def service(catalog: list[Product], stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=catalog, stock=stock)


# --- Stock Helper Methods ---


def test_ac1_0_on_hand_and_available_unknown_sku_raises_validation_error(
    service: OrderService,
):
    with pytest.raises(ValidationError):
        service.on_hand("UNKNOWN-SKU")
    with pytest.raises(ValidationError):
        service.available("UNKNOWN-SKU")


def test_ac1_0_stock_missing_from_stock_dict_defaults_to_zero(
    catalog: list[Product],
):
    svc = OrderService(catalog=catalog, stock={})
    assert svc.on_hand("SKU-001") == 0
    assert svc.available("SKU-001") == 0


# --- US1: Create an order ---


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(
    service: OrderService,
):
    order1 = service.create_order("CUST-001", [("SKU-001", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"
    assert order1.customer_id == "CUST-001"

    order2 = service.create_order("CUST-002", [("SKU-002", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_rejected_create_order_does_not_consume_id(
    service: OrderService,
):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("INVALID-SKU", 1)])

    order = service.create_order("CUST-001", [("SKU-001", 1)])
    assert order.order_id == "ORD-0001"


def test_ac1_2_duplicate_skus_merged_preserving_first_appearance(
    service: OrderService,
):
    lines_req = [("SKU-002", 3), ("SKU-001", 2), ("SKU-002", 5)]
    order = service.create_order("CUST-001", lines_req)

    assert len(order.lines) == 2
    assert order.lines[0].sku == "SKU-002"
    assert order.lines[0].qty == 8
    assert order.lines[0].unit_price == 20.0
    assert order.lines[1].sku == "SKU-001"
    assert order.lines[1].qty == 2
    assert order.lines[1].unit_price == 10.0


def test_ac1_3_invalid_qty_zero_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("SKU-001", 0)])


def test_ac1_3_invalid_qty_negative_raises_validation_error(
    service: OrderService,
):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("SKU-001", -5)])


def test_ac1_3_invalid_qty_bool_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("SKU-001", True)])  # type: ignore


def test_ac1_3_invalid_qty_float_raises_validation_error(
    service: OrderService,
):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("SKU-001", 2.5)])  # type: ignore


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [])


def test_ac1_4_unknown_sku_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("NON-EXISTENT", 1)])


def test_ac1_4_exactly_20_distinct_skus_allowed():
    many_products = [
        Product(
            sku=f"SKU-{i:03d}",
            name=f"Prod {i}",
            unit_price=1.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 21)
    ]
    svc = OrderService(catalog=many_products, stock={})
    lines = [(p.sku, 1) for p in many_products]
    order = svc.create_order("CUST-001", lines)
    assert len(order.lines) == 20


def test_ac1_4_more_than_20_distinct_skus_raises_validation_error():
    many_products = [
        Product(
            sku=f"SKU-{i:03d}",
            name=f"Prod {i}",
            unit_price=1.0,
            zone="A",
            bin="01",
        )
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=many_products, stock={})
    lines = [(p.sku, 1) for p in many_products]
    with pytest.raises(ValidationError):
        svc.create_order("CUST-001", lines)


def test_ac1_5_empty_or_whitespace_customer_id_raises_validation_error(
    service: OrderService,
):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])
    with pytest.raises(ValidationError):
        service.create_order("   \t  ", [("SKU-001", 1)])


def test_ac1_5_customer_id_stored_stripped(service: OrderService):
    order = service.create_order("  C1  ", [("SKU-001", 1)])
    assert order.customer_id == "C1"


def test_ac1_6_invalid_priority_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("CUST-001", [("SKU-001", 1)], priority="URGENT")


def test_ac1_6_express_priority_accepted(service: OrderService):
    order = service.create_order(
        "CUST-001", [("SKU-001", 1)], priority="EXPRESS"
    )
    assert order.priority == "EXPRESS"


def test_ac1_7_create_order_does_not_reserve_stock(service: OrderService):
    avail_before = service.available("SKU-001")
    on_hand_before = service.on_hand("SKU-001")

    service.create_order("CUST-001", [("SKU-001", 5)])

    assert service.available("SKU-001") == avail_before == 100
    assert service.on_hand("SKU-001") == on_hand_before == 100


# --- US2: Look up an order ---


def test_ac2_1_get_order_returns_created_order(service: OrderService):
    created = service.create_order(
        "CUST-001", [("SKU-001", 3)], priority="EXPRESS"
    )
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == created.order_id
    assert fetched.customer_id == "CUST-001"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU-001"
    assert fetched.lines[0].qty == 3


def test_ac2_2_unknown_order_id_raises_not_found_error(service: OrderService):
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
        service.return_items("ORD-9999", "SKU-001", 1, date(2025, 1, 1))


# --- US3: Price quote ---


def test_ac3_1_quote_subtotal_calculation(service: OrderService):
    order = service.create_order(
        "CUST-001", [("SKU-001", 3), ("SKU-002", 2)]
    )
    # subtotal = 3 * 10.0 + 2 * 20.0 = 70.0
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(70.0)


def test_ac3_2_bulk_discount_boundary_49_units_no_discount(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 49)])
    # subtotal = 49 * 10.0 = 490.0, discount = 0.0
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(490.0)
    assert q["discount"] == pytest.approx(0.0)


def test_ac3_2_bulk_discount_boundary_50_units_10_percent_discount(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 50)])
    # subtotal = 50 * 10.0 = 500.0, discount = 0.1 * 500.0 = 50.0
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.0)
    assert q["discount"] == pytest.approx(50.0)


def test_ac3_3_standard_shipping_under_500_subtotal_after_discount(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 40)])
    # subtotal = 400.0, discount = 0.0, net = 400.0 (< 500.0) -> shipping = 9.99
    q = service.quote(order.order_id)
    assert q["shipping"] == pytest.approx(9.99)


def test_ac3_3_free_shipping_at_exactly_500_subtotal_after_discount(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-004", 5)])
    # subtotal = 5 * 100.0 = 500.0, discount = 0.0 (qty 5 < 50), net = 500.0 -> shipping = 0.00
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(500.0)
    assert q["discount"] == pytest.approx(0.0)
    assert q["shipping"] == pytest.approx(0.00)
    assert q["total"] == pytest.approx(500.00)


def test_ac3_4_express_shipping_surcharge_under_500(service: OrderService):
    order = service.create_order(
        "CUST-001", [("SKU-001", 10)], priority="EXPRESS"
    )
    # subtotal = 100.0, shipping = 9.99 + 15.00 = 24.99
    q = service.quote(order.order_id)
    assert q["shipping"] == pytest.approx(24.99)
    assert q["total"] == pytest.approx(124.99)


def test_ac3_4_express_shipping_surcharge_when_free_shipping(
    service: OrderService,
):
    order = service.create_order(
        "CUST-001", [("SKU-004", 5)], priority="EXPRESS"
    )
    # subtotal = 500.0, discount = 0.0, free standard shipping (0.00) + 15.00 surcharge = 15.00
    q = service.quote(order.order_id)
    assert q["shipping"] == pytest.approx(15.00)
    assert q["total"] == pytest.approx(515.00)


def test_ac3_5_total_calculation_and_rounding(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-003", 50), ("SKU-002", 1)])
    # line 1 (SKU-003 @ 5.0): 50 * 5.0 = 250.0, discount = 25.0
    # line 2 (SKU-002 @ 20.0): 1 * 20.0 = 20.0, discount = 0.0
    # subtotal = 270.0, discount = 25.0, net = 245.0 (< 500) -> standard shipping = 9.99
    # total = 270.0 - 25.0 + 9.99 = 254.99
    q = service.quote(order.order_id)
    assert q["subtotal"] == pytest.approx(270.00)
    assert q["discount"] == pytest.approx(25.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(254.99)


def test_ac3_6_quote_does_not_change_order_or_stock(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    avail_before = service.available("SKU-001")

    service.quote(order.order_id)

    assert service.get_order(order.order_id).status == "NEW"
    assert service.available("SKU-001") == avail_before == 100


# --- US4: Allocate stock ---


def test_ac4_1_allocate_allowed_only_for_new_or_backordered(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 10))

    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)


def test_ac4_2_allocate_full_stock_covers_all_lines(service: OrderService):
    order = service.create_order(
        "CUST-001", [("SKU-001", 10), ("SKU-002", 5)]
    )
    allocated = service.allocate(order.order_id)

    assert allocated.status == "ALLOCATED"
    assert service.available("SKU-001") == 90
    assert service.available("SKU-002") == 45
    assert service.on_hand("SKU-001") == 100
    assert service.on_hand("SKU-002") == 50


def test_ac4_3_allocate_allow_partial_false_insufficient_stock_backorders(
    service: OrderService,
):
    # SKU-003 has 10 units in stock; request 15
    order = service.create_order("CUST-001", [("SKU-003", 15)])
    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.available("SKU-003") == 10


def test_ac4_4_allocate_allow_partial_true_reserves_available_and_backorders(
    service: OrderService,
):
    # SKU-003 has 10 units in stock; request 15
    order = service.create_order("CUST-001", [("SKU-003", 15)])
    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 10
    assert service.available("SKU-003") == 0


def test_ac4_5_reallocate_backordered_order_reserves_outstanding_units(
    catalog: list[Product],
):
    svc = OrderService(catalog=catalog, stock={"SKU-003": 10})
    order1 = svc.create_order("CUST-001", [("SKU-003", 5)])
    order2 = svc.create_order("CUST-002", [("SKU-003", 8)])

    svc.allocate(order1.order_id)
    svc.allocate(order2.order_id, allow_partial=True)

    bo_order = svc.get_order(order2.order_id)
    assert bo_order.status == "BACKORDERED"
    assert bo_order.lines[0].reserved == 5

    # Cancel order1 to free 5 units
    svc.cancel(order1.order_id)

    # Re-allocate order2: outstanding is 8 - 5 = 3 units, 5 units now available
    reallocated = svc.allocate(order2.order_id)
    assert reallocated.status == "ALLOCATED"
    assert reallocated.lines[0].reserved == 8


def test_ac4_6_line_reserved_field_shows_units_reserved(service: OrderService):
    order = service.create_order(
        "CUST-001", [("SKU-001", 4), ("SKU-002", 6)]
    )
    service.allocate(order.order_id)
    fetched = service.get_order(order.order_id)

    assert fetched.lines[0].reserved == 4
    assert fetched.lines[1].reserved == 6


# --- US5: Cancel an order ---


def test_ac5_1_cancel_new_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    assert order.status == "NEW"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_allocated_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 4)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_1_cancel_backordered_order_status_cancelled(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 200)])
    service.allocate(order.order_id, allow_partial=False)
    assert service.get_order(order.order_id).status == "BACKORDERED"

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.get_order(order.order_id).status == "CANCELLED"


def test_ac5_2_cancelling_releases_reserved_stock(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-003", 15)])
    service.allocate(order.order_id, allow_partial=True)
    assert service.available("SKU-003") == 0
    assert service.on_hand("SKU-003") == 10

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert service.available("SKU-003") == 10
    assert service.on_hand("SKU-003") == 10


def test_ac5_2_cancel_backordered_resets_line_reserved(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-003", 15)])
    service.allocate(order.order_id, allow_partial=True)
    bo = service.get_order(order.order_id)
    assert bo.status == "BACKORDERED"
    assert bo.lines[0].reserved == 10
    assert service.available("SKU-003") == 0

    cancelled = service.cancel(order.order_id)

    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.available("SKU-003") == 10


def test_ac5_3_cancelling_shipped_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 15))

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


def test_ac5_3_cancelling_already_cancelled_order_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.cancel(order.order_id)

    with pytest.raises(InvalidStateError):
        service.cancel(order.order_id)


# --- US6: Ship an order ---


def test_ac6_1_ship_only_allowed_for_allocated_orders(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    with pytest.raises(InvalidStateError):
        service.ship(order.order_id, date(2025, 1, 15))


def test_ac6_2_ship_allocated_order_reduces_on_hand_and_updates_status(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)

    assert service.available("SKU-001") == 95
    assert service.on_hand("SKU-001") == 100

    ship_d = date(2025, 1, 20)
    shipped = service.ship(order.order_id, ship_d)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_d
    assert shipped.lines[0].reserved == 0
    assert service.on_hand("SKU-001") == 95
    assert service.available("SKU-001") == 95


# --- US7: Pick list ---


def test_ac7_1_pick_list_only_allowed_for_allocated_orders(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    with pytest.raises(InvalidStateError):
        service.pick_list(order.order_id)


def test_ac7_2_pick_list_returns_dict_sorted_by_zone_then_bin(
    service: OrderService,
):
    # SKU-002: Zone B, bin 02
    # SKU-001: Zone A, bin 01
    # SKU-003: Zone A, bin 02
    order = service.create_order(
        "CUST-001", [("SKU-002", 1), ("SKU-001", 2), ("SKU-003", 3)]
    )
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)

    assert len(plist) == 3
    # Sorted order should be: Zone A bin 01 (SKU-001), Zone A bin 02 (SKU-003), Zone B bin 02 (SKU-002)
    assert plist[0] == {"sku": "SKU-001", "zone": "A", "bin": "01", "qty": 2}
    assert plist[1] == {"sku": "SKU-003", "zone": "A", "bin": "02", "qty": 3}
    assert plist[2] == {"sku": "SKU-002", "zone": "B", "bin": "02", "qty": 1}


# --- US8: Returns ---


def test_ac8_1_return_items_only_allowed_for_shipped_orders(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items("ORD-0001", "SKU-001", 1, date(2025, 1, 20))


def test_ac8_2_return_accepted_up_to_30_days_after_shipping(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 1)
    service.ship(order.order_id, ship_d)

    # Exactly 30 days post shipping: 2025-01-31 -> accepted
    ret_d = date(2025, 1, 31)
    refund = service.return_items(order.order_id, "SKU-001", 2, ret_d)
    assert refund == pytest.approx(20.0)


def test_ac8_2_return_on_day_31_raises_invalid_state_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 1)
    service.ship(order.order_id, ship_d)

    # Day 31 post shipping: 2025-02-01 -> InvalidStateError
    ret_d = date(2025, 2, 1)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, ret_d)


def test_ac8_2_return_before_shipped_on_raises_validation_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 10)
    service.ship(order.order_id, ship_d)

    ret_d = date(2025, 1, 9)
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, ret_d)


def test_ac8_3_return_unknown_sku_raises_validation_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 1)
    service.ship(order.order_id, ship_d)

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-002", 1, date(2025, 1, 5))


def test_ac8_3_return_qty_zero_or_negative_raises_validation_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 0, date(2025, 1, 5))
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", -1, date(2025, 1, 5))


def test_ac8_3_return_qty_exceeding_shipped_qty_raises_validation_error(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 6, date(2025, 1, 5))


def test_ac8_3_multiple_partial_returns_allowed_up_to_shipped_qty(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    refund1 = service.return_items(
        order.order_id, "SKU-001", 2, date(2025, 1, 5)
    )
    assert refund1 == pytest.approx(20.0)

    refund2 = service.return_items(
        order.order_id, "SKU-001", 3, date(2025, 1, 10)
    )
    assert refund2 == pytest.approx(30.0)

    # Further return attempt exceeds shipped qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-001", 1, date(2025, 1, 12))


def test_ac8_4_returned_units_restock_on_hand_and_available(
    service: OrderService,
):
    order = service.create_order("CUST-001", [("SKU-001", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    assert service.on_hand("SKU-001") == 95
    assert service.available("SKU-001") == 95

    service.return_items(order.order_id, "SKU-001", 3, date(2025, 1, 5))

    assert service.on_hand("SKU-001") == 98
    assert service.available("SKU-001") == 98


def test_ac8_5_return_refund_calculation_without_bulk_discount(
    service: OrderService,
):
    # SKU-001 unit price 10.0, qty 10 (< 50)
    order = service.create_order("CUST-001", [("SKU-001", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    # Return 3 units -> refund = 3 * 10.0 = 30.00
    refund = service.return_items(
        order.order_id, "SKU-001", 3, date(2025, 1, 5)
    )
    assert refund == pytest.approx(30.00)


def test_ac8_5_return_refund_calculation_with_bulk_discount(
    service: OrderService,
):
    # SKU-001 unit price 10.0, qty 50 (>= 50 -> 10% bulk discount applied)
    order = service.create_order("CUST-001", [("SKU-001", 50)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    # Return 5 units -> refund = 5 * 10.0 * 0.9 = 45.00
    refund = service.return_items(
        order.order_id, "SKU-001", 5, date(2025, 1, 5)
    )
    assert refund == pytest.approx(45.00)


def test_ac8_6_check_order_status_before_date(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    # Order status is NEW; passing an invalid date should fail status check first (InvalidStateError)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-001", 1, date(2000, 1, 1))


def test_ac8_6_check_date_before_sku(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 10))

    # Order is SHIPPED; passing invalid return_date and invalid SKU should fail date check first (ValidationError)
    with pytest.raises(ValidationError):
        service.return_items(
            order.order_id, "INVALID-SKU", 1, date(2025, 1, 5)
        )


def test_ac8_6_check_sku_before_qty(service: OrderService):
    order = service.create_order("CUST-001", [("SKU-001", 2)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 10))

    # Order is SHIPPED, date is valid; passing invalid SKU and invalid qty should fail SKU check first
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "INVALID-SKU", 0, date(2025, 1, 15))
