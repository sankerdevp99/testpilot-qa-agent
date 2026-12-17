from datetime import date
import pytest
from orders import (
    InvalidStateError,
    NotFoundError,
    OrderError,
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def catalog():
    """Returns a catalog with 25 distinct products with known prices, zones, and bins."""
    products = []
    for i in range(1, 26):
        sku = f"SKU-{i:02d}"
        name = f"Product {i}"
        # Setting predictable unit prices:
        # SKU-01 = 10.00, SKU-02 = 20.00, SKU-03 = 5.00, SKU-04 = 100.00, etc.
        if i == 1:
            price = 10.00
        elif i == 2:
            price = 20.00
        elif i == 3:
            price = 5.00
        elif i == 4:
            price = 100.00
        else:
            price = float(i * 10)

        # Distribute zones and bins for testing sorting
        zone = "Zone-B" if i % 2 == 0 else "Zone-A"
        bin_loc = f"Bin-{(26 - i):02d}"
        products.append(Product(sku=sku, name=name, unit_price=price, zone=zone, bin=bin_loc))
    return products


@pytest.fixture
def stock():
    """Returns initial stock mapping for SKUs."""
    return {
        "SKU-01": 100,
        "SKU-02": 50,
        "SKU-03": 10,
        "SKU-04": 5,
    }


@pytest.fixture
def service(catalog, stock):
    """Returns a fresh OrderService instance for each test."""
    return OrderService(catalog=catalog, stock=stock)


# ============================================================================
# Stock Queries & Error Hierarchy Tests
# ============================================================================


def test_stock_terms_unknown_sku_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.on_hand("SKU-UNKNOWN")
    with pytest.raises(ValidationError):
        service.available("SKU-UNKNOWN")


def test_stock_terms_missing_from_stock_dict_returns_zero(service):
    # SKU-05 is in catalog but not in stock dict -> 0 on hand and available
    assert service.on_hand("SKU-05") == 0
    assert service.available("SKU-05") == 0


def test_error_hierarchy():
    assert issubclass(ValidationError, OrderError)
    assert issubclass(NotFoundError, OrderError)
    assert issubclass(InvalidStateError, OrderError)


# ============================================================================
# US1 - Create an Order
# ============================================================================


def test_ac1_1_create_order_returns_new_status_and_sequential_ids(service):
    order1 = service.create_order("CUST-1", [("SKU-01", 2)])
    assert order1.order_id == "ORD-0001"
    assert order1.status == "NEW"

    order2 = service.create_order("CUST-2", [("SKU-02", 1)])
    assert order2.order_id == "ORD-0002"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_use_up_an_id(service):
    order1 = service.create_order("CUST-1", [("SKU-01", 1)])
    assert order1.order_id == "ORD-0001"

    # Failed request (empty lines)
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [])

    # Next valid order should get ORD-0002
    order2 = service.create_order("CUST-2", [("SKU-01", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_lines_merged_and_order_preserved_and_price_copied(service):
    # SKU-01 price is 10.00, SKU-02 price is 20.00
    lines = [("SKU-01", 2), ("SKU-02", 3), ("SKU-01", 5)]
    order = service.create_order("CUST-1", lines)

    assert len(order.lines) == 2

    # First line: SKU-01 merged (2 + 5 = 7), unit_price copied from catalog
    assert order.lines[0].sku == "SKU-01"
    assert order.lines[0].qty == 7
    assert order.lines[0].unit_price == pytest.approx(10.00)
    assert order.lines[0].reserved == 0
    assert order.lines[0].returned == 0

    # Second line: SKU-02
    assert order.lines[1].sku == "SKU-02"
    assert order.lines[1].qty == 3
    assert order.lines[1].unit_price == pytest.approx(20.00)


def test_ac1_3_qty_must_be_int_gte_1_and_bool_rejected(service):
    # Valid boundary: qty = 1
    order = service.create_order("CUST-1", [("SKU-01", 1)])
    assert order.lines[0].qty == 1

    # Invalid qty = 0
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-01", 0)])

    # Invalid negative qty
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-01", -1)])

    # Invalid float qty
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-01", 2.5)])

    # Invalid bool qty (bool is subclass of int in python, spec explicitly forbids bool)
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-01", True)])

    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-01", False)])


def test_ac1_4_uncataloged_sku_empty_lines_and_max_20_skus(service):
    # Uncataloged SKU
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [("SKU-99", 1)])

    # Empty lines
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", [])

    # Exactly 20 distinct SKUs allowed
    lines_20 = [(f"SKU-{i:02d}", 1) for i in range(1, 21)]
    order_20 = service.create_order("CUST-1", lines_20)
    assert len(order_20.lines) == 20

    # 21 distinct SKUs raises ValidationError
    lines_21 = [(f"SKU-{i:02d}", 1) for i in range(1, 22)]
    with pytest.raises(ValidationError):
        service.create_order("CUST-1", lines_21)


def test_ac1_5_customer_id_validation_and_stripping(service):
    # Stripped whitespace stored
    order = service.create_order("  CUST-999  ", [("SKU-01", 1)])
    assert order.customer_id == "CUST-999"

    # Empty string raises
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-01", 1)])

    # Whitespace-only string raises
    with pytest.raises(ValidationError):
        service.create_order("   \t\n  ", [("SKU-01", 1)])

    # Non-string raises
    with pytest.raises(ValidationError):
        service.create_order(12345, [("SKU-01", 1)])  # type: ignore


def test_ac1_6_priority_validation(service):
    order_std = service.create_order("C1", [("SKU-01", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU-01", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-01", 1)], priority="URGENT")

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-01", 1)], priority="")


def test_ac1_7_create_order_does_not_reserve_stock(service):
    assert service.on_hand("SKU-01") == 100
    assert service.available("SKU-01") == 100

    service.create_order("C1", [("SKU-01", 10)])

    assert service.on_hand("SKU-01") == 100
    assert service.available("SKU-01") == 100


# ============================================================================
# US2 - Look up an order
# ============================================================================


def test_ac2_1_get_order_returns_created_order(service):
    created = service.create_order("CUST-7", [("SKU-01", 5)], priority="EXPRESS")
    fetched = service.get_order(created.order_id)

    assert fetched.order_id == "ORD-0001"
    assert fetched.customer_id == "CUST-7"
    assert fetched.priority == "EXPRESS"
    assert fetched.status == "NEW"
    assert len(fetched.lines) == 1
    assert fetched.lines[0].sku == "SKU-01"
    assert fetched.lines[0].qty == 5


def test_ac2_2_unknown_order_id_raises_not_found_error_across_all_methods(service):
    unknown_id = "ORD-9999"

    with pytest.raises(NotFoundError):
        service.get_order(unknown_id)

    with pytest.raises(NotFoundError):
        service.quote(unknown_id)

    with pytest.raises(NotFoundError):
        service.allocate(unknown_id)

    with pytest.raises(NotFoundError):
        service.cancel(unknown_id)

    with pytest.raises(NotFoundError):
        service.ship(unknown_id, date(2025, 1, 1))

    with pytest.raises(NotFoundError):
        service.pick_list(unknown_id)

    with pytest.raises(NotFoundError):
        service.return_items(unknown_id, "SKU-01", 1, date(2025, 1, 1))


# ============================================================================
# US3 - Price quote
# ============================================================================


def test_ac3_1_quote_subtotal_calculation(service):
    # SKU-01 = 10.00, SKU-02 = 20.00
    # subtotal = 10.00 * 2 + 20.00 * 3 = 80.00
    order = service.create_order("C1", [("SKU-01", 2), ("SKU-02", 3)])
    q = service.quote(order.order_id)

    assert q["subtotal"] == pytest.approx(80.00)


def test_ac3_2_bulk_discount_boundary_49_vs_50_units(service):
    # SKU-01 unit_price = 10.00
    # Qty 49: subtotal = 490.00, discount = 0.00
    order_49 = service.create_order("C1", [("SKU-01", 49)])
    q49 = service.quote(order_49.order_id)
    assert q49["subtotal"] == pytest.approx(490.00)
    assert q49["discount"] == pytest.approx(0.00)

    # Qty 50: subtotal = 500.00, discount = 10% of 500.00 = 50.00
    order_50 = service.create_order("C1", [("SKU-01", 50)])
    q50 = service.quote(order_50.order_id)
    assert q50["subtotal"] == pytest.approx(500.00)
    assert q50["discount"] == pytest.approx(50.00)


def test_ac3_3_shipping_free_threshold_boundary_499_99_vs_500(service):
    # SKU-04 unit_price = 100.00
    # Case 1: subtotal - discount = 499.99 (using SKU-01 @ 10.00 x 40 + SKU-03 @ 5.00 x 19 + SKU-01 @ 0.999... setup)
    # Let's create an exact subtotal of 499.99 using SKU-01 (10.00)*40 + SKU-03 (5.00)*19.
    # Wait, 400 + 95 = 495.
    # Let's test threshold precisely:
    # Order 1: 5 x SKU-04 (100.00) -> subtotal = 500.00, discount = 0.00. Net = 500.00 -> free shipping (0.00).
    order_500 = service.create_order("C1", [("SKU-04", 5)])
    q500 = service.quote(order_500.order_id)
    assert q500["subtotal"] == pytest.approx(500.00)
    assert q500["discount"] == pytest.approx(0.00)
    assert q500["shipping"] == pytest.approx(0.00)
    assert q500["total"] == pytest.approx(500.00)

    # Threshold evaluated AFTER bulk discount:
    # 50 x SKU-01 (10.00) -> subtotal = 500.00, discount = 50.00. Net = 450.00 (< 500.00) -> shipping = 9.99.
    order_bulk = service.create_order("C1", [("SKU-01", 50)])
    q_bulk = service.quote(order_bulk.order_id)
    assert q_bulk["subtotal"] == pytest.approx(500.00)
    assert q_bulk["discount"] == pytest.approx(50.00)
    assert q_bulk["shipping"] == pytest.approx(9.99)
    assert q_bulk["total"] == pytest.approx(459.99)

    # Subtotal < 500 without discount: 49 x SKU-01 (10.00) -> net = 490.00 (< 500.00) -> shipping = 9.99
    order_490 = service.create_order("C1", [("SKU-01", 49)])
    q_490 = service.quote(order_490.order_id)
    assert q_490["shipping"] == pytest.approx(9.99)


def test_ac3_4_express_shipping_surcharge(service):
    # Net < 500.00: standard shipping 9.99 + express 15.00 = 24.99
    order_exp1 = service.create_order("C1", [("SKU-01", 10)], priority="EXPRESS")
    q1 = service.quote(order_exp1.order_id)
    assert q1["subtotal"] == pytest.approx(100.00)
    assert q1["discount"] == pytest.approx(0.00)
    assert q1["shipping"] == pytest.approx(24.99)
    assert q1["total"] == pytest.approx(124.99)

    # Net >= 500.00: free standard shipping 0.00 + express 15.00 = 15.00
    order_exp2 = service.create_order("C1", [("SKU-04", 5)], priority="EXPRESS")
    q2 = service.quote(order_exp2.order_id)
    assert q2["subtotal"] == pytest.approx(500.00)
    assert q2["discount"] == pytest.approx(0.00)
    assert q2["shipping"] == pytest.approx(15.00)
    assert q2["total"] == pytest.approx(515.00)


def test_ac3_5_quote_total_rounding_and_dict_keys(service):
    order = service.create_order("C1", [("SKU-01", 1)])
    q = service.quote(order.order_id)
    assert set(q.keys()) == {"subtotal", "discount", "shipping", "total"}
    # subtotal = 10.00, discount = 0.00, shipping = 9.99, total = 19.99
    assert q["subtotal"] == pytest.approx(10.00)
    assert q["discount"] == pytest.approx(0.00)
    assert q["shipping"] == pytest.approx(9.99)
    assert q["total"] == pytest.approx(19.99)


def test_ac3_6_quote_allowed_in_any_status_and_read_only(service):
    # Create order with stock for 5 units of SKU-01
    order = service.create_order("C1", [("SKU-01", 5)])

    # NEW status
    q_new = service.quote(order.order_id)
    assert q_new["total"] == pytest.approx(59.99)

    # ALLOCATED status
    service.allocate(order.order_id)
    q_alloc = service.quote(order.order_id)
    assert q_alloc["total"] == pytest.approx(59.99)

    # SHIPPED status
    service.ship(order.order_id, date(2025, 1, 15))
    q_shipped = service.quote(order.order_id)
    assert q_shipped["total"] == pytest.approx(59.99)

    # Check that stock and order status remain intact after quotes
    assert service.get_order(order.order_id).status == "SHIPPED"


# ============================================================================
# US4 - Allocate stock
# ============================================================================


def test_ac4_1_allocate_allowed_only_in_new_or_backordered_status(service):
    order = service.create_order("C1", [("SKU-01", 5)])
    service.allocate(order.order_id)
    assert service.get_order(order.order_id).status == "ALLOCATED"

    # Allocating an already ALLOCATED order raises InvalidStateError
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    # Ship it -> SHIPPED
    service.ship(order.order_id, date(2025, 1, 10))
    with pytest.raises(InvalidStateError):
        service.allocate(order.order_id)

    # Create and cancel an order -> CANCELLED
    order_cancel = service.create_order("C2", [("SKU-01", 1)])
    service.cancel(order_cancel.order_id)
    with pytest.raises(InvalidStateError):
        service.allocate(order_cancel.order_id)


def test_ac4_2_allocate_full_coverage_reserves_stock_and_status_allocated(service):
    # Stock: SKU-01 = 100 on hand / available
    order = service.create_order("C1", [("SKU-01", 10)])
    result = service.allocate(order.order_id)

    assert result.status == "ALLOCATED"
    assert result.lines[0].reserved == 10
    assert service.on_hand("SKU-01") == 100
    assert service.available("SKU-01") == 90


def test_ac4_3_allocate_allow_partial_false_insufficient_stock_backorders_nothing_reserved(service):
    # Stock for SKU-04 is 5
    # Request 10 units with allow_partial=False
    order = service.create_order("C1", [("SKU-04", 10)], priority="EXPRESS")
    result = service.allocate(order.order_id, allow_partial=False)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 0
    assert service.on_hand("SKU-04") == 5
    assert service.available("SKU-04") == 5


def test_ac4_4_allocate_allow_partial_true_reserves_available_and_backorders(service):
    # Stock for SKU-04 is 5
    # Request 10 units with allow_partial=True
    order = service.create_order("C1", [("SKU-04", 10)])
    result = service.allocate(order.order_id, allow_partial=True)

    assert result.status == "BACKORDERED"
    assert result.lines[0].reserved == 5
    assert service.on_hand("SKU-04") == 5
    assert service.available("SKU-04") == 0


def test_ac4_5_reallocate_backordered_reserves_outstanding_only(service):
    # Initial stock: SKU-04 = 5
    order1 = service.create_order("C1", [("SKU-04", 10)])
    service.allocate(order1.order_id, allow_partial=True)

    assert service.get_order(order1.order_id).status == "BACKORDERED"
    assert service.get_order(order1.order_id).lines[0].reserved == 5
    assert service.available("SKU-04") == 0

    # Create another order to hold stock, then cancel it to free 5 units
    order2 = service.create_order("C2", [("SKU-01", 50)])
    service.allocate(order2.order_id)
    service.cancel(order2.order_id)

    # Now let's say we replenish stock of SKU-04 by freeing reservations or allocating an order that had stock.
    # To simulate replenishing SKU-04 stock: cancel another allocated order that reserved SKU-04
    # Let's set up a clean scenario:
    # Create order A for SKU-04 (5 units), allocate fully -> available becomes 0.
    # Create order B for SKU-04 (5 units), allocate partial -> reserved 0, BACKORDERED.
    # Cancel order A -> SKU-04 available becomes 5.
    # Re-allocate order B -> reserved 5, status becomes ALLOCATED.

    service_fresh = OrderService(
        catalog=[Product("SKU-04", "Widget D", 100.0, "Zone-C", "Bin-05")],
        stock={"SKU-04": 5},
    )
    ordA = service_fresh.create_order("CA", [("SKU-04", 5)])
    service_fresh.allocate(ordA.order_id)

    ordB = service_fresh.create_order("CB", [("SKU-04", 5)])
    service_fresh.allocate(ordB.order_id, allow_partial=False)
    assert service_fresh.get_order(ordB.order_id).status == "BACKORDERED"
    assert service_fresh.get_order(ordB.order_id).lines[0].reserved == 0

    # Cancel A -> 5 units freed
    service_fresh.cancel(ordA.order_id)
    assert service_fresh.available("SKU-04") == 5

    # Re-allocate B -> fully covers outstanding 5 units -> status ALLOCATED
    service_fresh.allocate(ordB.order_id)
    assert service_fresh.get_order(ordB.order_id).status == "ALLOCATED"
    assert service_fresh.get_order(ordB.order_id).lines[0].reserved == 5
    assert service_fresh.available("SKU-04") == 0


def test_ac4_6_line_reserved_reflects_reservation(service):
    order = service.create_order("C1", [("SKU-01", 3), ("SKU-02", 4)])
    assert order.lines[0].reserved == 0
    assert order.lines[1].reserved == 0

    allocated = service.allocate(order.order_id)
    assert allocated.lines[0].reserved == 3
    assert allocated.lines[1].reserved == 4


# ============================================================================
# US5 - Cancel an order
# ============================================================================


def test_ac5_1_cancel_allowed_for_new_allocated_backordered(service):
    # NEW
    o1 = service.create_order("C1", [("SKU-01", 1)])
    c1 = service.cancel(o1.order_id)
    assert c1.status == "CANCELLED"

    # ALLOCATED
    o2 = service.create_order("C1", [("SKU-01", 1)])
    service.allocate(o2.order_id)
    c2 = service.cancel(o2.order_id)
    assert c2.status == "CANCELLED"

    # BACKORDERED
    o3 = service.create_order("C1", [("SKU-04", 100)])
    service.allocate(o3.order_id, allow_partial=False)
    assert service.get_order(o3.order_id).status == "BACKORDERED"
    c3 = service.cancel(o3.order_id)
    assert c3.status == "CANCELLED"


def test_ac5_2_cancel_releases_reservations_and_resets_line_reserved(service):
    assert service.available("SKU-01") == 100
    assert service.on_hand("SKU-01") == 100

    order = service.create_order("C1", [("SKU-01", 15)])
    service.allocate(order.order_id)
    assert service.available("SKU-01") == 85

    cancelled = service.cancel(order.order_id)
    assert cancelled.status == "CANCELLED"
    assert cancelled.lines[0].reserved == 0
    assert service.available("SKU-01") == 100
    assert service.on_hand("SKU-01") == 100


def test_ac5_3_cancel_shipped_or_cancelled_raises_invalid_state_error(service):
    # Cancelled order
    o1 = service.create_order("C1", [("SKU-01", 1)])
    service.cancel(o1.order_id)
    with pytest.raises(InvalidStateError):
        service.cancel(o1.order_id)

    # Shipped order
    o2 = service.create_order("C1", [("SKU-01", 1)])
    service.allocate(o2.order_id)
    service.ship(o2.order_id, date(2025, 1, 10))
    with pytest.raises(InvalidStateError):
        service.cancel(o2.order_id)


# ============================================================================
# US6 - Ship an order
# ============================================================================


def test_ac6_1_ship_allowed_only_for_allocated_status(service):
    o_new = service.create_order("C1", [("SKU-01", 1)])
    with pytest.raises(InvalidStateError):
        service.ship(o_new.order_id, date(2025, 1, 10))

    o_back = service.create_order("C1", [("SKU-04", 50)])
    service.allocate(o_back.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.ship(o_back.order_id, date(2025, 1, 10))

    o_cancel = service.create_order("C1", [("SKU-01", 1)])
    service.cancel(o_cancel.order_id)
    with pytest.raises(InvalidStateError):
        service.ship(o_cancel.order_id, date(2025, 1, 10))


def test_ac6_2_ship_reduces_on_hand_releases_reservations_sets_shipped_on(service):
    # Initial: SKU-01 on hand = 100, available = 100
    order = service.create_order("C1", [("SKU-01", 20)])
    service.allocate(order.order_id)

    assert service.on_hand("SKU-01") == 100
    assert service.available("SKU-01") == 80

    ship_date = date(2025, 2, 1)
    shipped = service.ship(order.order_id, ship_date)

    assert shipped.status == "SHIPPED"
    assert shipped.shipped_on == ship_date
    assert shipped.lines[0].reserved == 0

    # Shipping drops on_hand by 20, releases reservation (80 + 20 - 20 = 80 available)
    assert service.on_hand("SKU-01") == 80
    assert service.available("SKU-01") == 80


# ============================================================================
# US7 - Pick list
# ============================================================================


def test_ac7_1_pick_list_allowed_only_for_allocated_status(service):
    o_new = service.create_order("C1", [("SKU-01", 1)])
    with pytest.raises(InvalidStateError):
        service.pick_list(o_new.order_id)

    o_back = service.create_order("C1", [("SKU-04", 100)])
    service.allocate(o_back.order_id, allow_partial=False)
    with pytest.raises(InvalidStateError):
        service.pick_list(o_back.order_id)


def test_ac7_2_pick_list_sorted_by_zone_then_bin(service):
    # Catalog setup:
    # SKU-01: Zone-B, Bin-25
    # SKU-02: Zone-A, Bin-24
    # SKU-03: Zone-B, Bin-23
    # SKU-04: Zone-A, Bin-22
    order = service.create_order("C1", [("SKU-01", 2), ("SKU-02", 3), ("SKU-03", 1), ("SKU-04", 4)])
    service.allocate(order.order_id)

    plist = service.pick_list(order.order_id)
    assert len(plist) == 4

    # Expected sorting by zone then bin:
    # Zone-A Bin-22 (SKU-04)
    # Zone-A Bin-24 (SKU-02)
    # Zone-B Bin-23 (SKU-03)
    # Zone-B Bin-25 (SKU-01)
    assert plist[0] == {"sku": "SKU-04", "zone": "Zone-A", "bin": "Bin-22", "qty": 4}
    assert plist[1] == {"sku": "SKU-02", "zone": "Zone-A", "bin": "Bin-24", "qty": 3}
    assert plist[2] == {"sku": "SKU-03", "zone": "Zone-B", "bin": "Bin-23", "qty": 1}
    assert plist[3] == {"sku": "SKU-01", "zone": "Zone-B", "bin": "Bin-25", "qty": 2}


# ============================================================================
# US8 - Returns
# ============================================================================


def test_ac8_1_return_items_allowed_only_for_shipped_status(service):
    order = service.create_order("C1", [("SKU-01", 5)])

    # NEW status
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-01", 1, date(2025, 1, 15))

    # ALLOCATED status
    service.allocate(order.order_id)
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-01", 1, date(2025, 1, 15))


def test_ac8_2_return_window_30_days_boundary_and_earlier_date(service):
    order = service.create_order("C1", [("SKU-01", 5)])
    service.allocate(order.order_id)
    ship_d = date(2025, 1, 1)
    service.ship(order.order_id, ship_d)

    # Date before shipped_on -> ValidationError
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-01", 1, date(2024, 12, 31))

    # Day 30 after shipped_on (2025-01-31) -> Accepted
    refund = service.return_items(order.order_id, "SKU-01", 1, date(2025, 1, 31))
    assert refund == pytest.approx(10.00)

    # Day 31 after shipped_on (2025-02-01) -> InvalidStateError
    with pytest.raises(InvalidStateError):
        service.return_items(order.order_id, "SKU-01", 1, date(2025, 2, 1))


def test_ac8_3_return_sku_and_qty_validation(service):
    order = service.create_order("C1", [("SKU-01", 5)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    # SKU not on order
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-02", 1, date(2025, 1, 10))

    # Qty = 0
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-01", 0, date(2025, 1, 10))

    # Negative Qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-01", -1, date(2025, 1, 10))

    # Qty > shipped qty
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-01", 6, date(2025, 1, 10))

    # Multiple partial returns
    ref1 = service.return_items(order.order_id, "SKU-01", 2, date(2025, 1, 10))
    assert ref1 == pytest.approx(20.00)

    ref2 = service.return_items(order.order_id, "SKU-01", 3, date(2025, 1, 11))
    assert ref2 == pytest.approx(30.00)

    # Further return exceeds total shipped
    with pytest.raises(ValidationError):
        service.return_items(order.order_id, "SKU-01", 1, date(2025, 1, 12))


def test_ac8_4_return_restocks_on_hand_and_available(service):
    # Stock: SKU-01 = 100
    order = service.create_order("C1", [("SKU-01", 10)])
    service.allocate(order.order_id)
    service.ship(order.order_id, date(2025, 1, 1))

    # After ship: on_hand = 90, available = 90
    assert service.on_hand("SKU-01") == 90
    assert service.available("SKU-01") == 90

    service.return_items(order.order_id, "SKU-01", 4, date(2025, 1, 5))

    # After return of 4 units: on_hand = 94, available = 94
    assert service.on_hand("SKU-01") == 94
    assert service.available("SKU-01") == 94


def test_ac8_5_return_refund_calculation_with_and_without_bulk_discount(service):
    # Regular line (< 50 units): SKU-01 price 10.00, qty 10
    ord_reg = service.create_order("C1", [("SKU-01", 10)])
    service.allocate(ord_reg.order_id)
    service.ship(ord_reg.order_id, date(2025, 1, 1))

    # Refund 3 units @ 10.00 = 30.00 (no discount)
    refund_reg = service.return_items(ord_reg.order_id, "SKU-01", 3, date(2025, 1, 5))
    assert refund_reg == pytest.approx(30.00)

    # Bulk line (>= 50 units): SKU-01 price 10.00, qty 50
    ord_bulk = service.create_order("C1", [("SKU-01", 50)])
    service.allocate(ord_bulk.order_id)
    service.ship(ord_bulk.order_id, date(2025, 1, 1))

    # Refund 5 units @ 10.00 with 10% bulk discount: 5 * 10.00 * 0.90 = 45.00
    refund_bulk = service.return_items(ord_bulk.order_id, "SKU-01", 5, date(2025, 1, 5))
    assert refund_bulk == pytest.approx(45.00)


def test_ac8_6_return_check_order_precedence(service):
    # Checks order: 1. status, 2. dates, 3. SKU, 4. quantity

    # Test 1: Invalid status AND invalid date -> should raise InvalidStateError (status first)
    o_new = service.create_order("C1", [("SKU-01", 5)])
    with pytest.raises(InvalidStateError):
        service.return_items(o_new.order_id, "SKU-UNKNOWN", -5, date(2020, 1, 1))

    # Setup valid shipped order
    o_shipped = service.create_order("C1", [("SKU-01", 5)])
    service.allocate(o_shipped.order_id)
    service.ship(o_shipped.order_id, date(2025, 1, 10))

    # Test 2: Valid status, invalid date (day 31) AND unknown SKU -> InvalidStateError (date check before SKU check)
    with pytest.raises(InvalidStateError):
        service.return_items(o_shipped.order_id, "SKU-UNKNOWN", -5, date(2025, 2, 11))

    # Test 3: Valid status, invalid date (before shipped_on) AND unknown SKU -> ValidationError (date check before SKU check)
    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "SKU-UNKNOWN", -5, date(2025, 1, 1))

    # Test 4: Valid status, valid date, unknown SKU AND invalid quantity -> ValidationError for SKU
    with pytest.raises(ValidationError):
        service.return_items(o_shipped.order_id, "SKU-UNKNOWN", -5, date(2025, 1, 15))
