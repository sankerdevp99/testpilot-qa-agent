import pytest
from orders import OrderService, Product, ValidationError


@pytest.fixture
def default_catalog():
    return [
        Product(sku="SKU1", name="Item 1", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU2", name="Item 2", unit_price=20.0, zone="A", bin="02"),
        Product(sku="SKU3", name="Item 3", unit_price=15.5, zone="B", bin="01"),
    ]


@pytest.fixture
def default_stock():
    return {
        "SKU1": 10,
        "SKU2": 20,
        "SKU3": 5,
    }


@pytest.fixture
def service(default_catalog, default_stock):
    return OrderService(catalog=default_catalog, stock=default_stock)


def test_ac1_1_create_standard_order_sequential_ids(service):
    order1 = service.create_order("CUST-1", [("SKU1", 2)], priority="STANDARD")
    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "CUST-1"
    assert order1.priority == "STANDARD"
    assert order1.status == "NEW"

    order2 = service.create_order("CUST-2", [("SKU1", 1)], priority="STANDARD")
    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "CUST-2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_order_does_not_consume_id(service):
    order1 = service.create_order("CUST-1", [("SKU1", 1)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("CUST-2", [("INVALID_SKU", 1)])

    order2 = service.create_order("CUST-3", [("SKU1", 1)])
    assert order2.order_id == "ORD-0002"


def test_ac1_2_merge_duplicate_skus_preserve_order_and_price(service):
    order = service.create_order("C1", [("SKU1", 2), ("SKU2", 3), ("SKU1", 4)])
    assert len(order.lines) == 2

    line0 = order.lines[0]
    assert line0.sku == "SKU1"
    assert line0.qty == 6
    assert line0.unit_price == pytest.approx(10.0)

    line1 = order.lines[1]
    assert line1.sku == "SKU2"
    assert line1.qty == 3
    assert line1.unit_price == pytest.approx(20.0)


def test_ac1_3_min_valid_qty_one(service):
    order = service.create_order("C1", [("SKU1", 1)])
    assert len(order.lines) == 1
    assert order.lines[0].sku == "SKU1"
    assert order.lines[0].qty == 1


def test_ac1_3_zero_qty_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 0)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", -1)])


def test_ac1_3_non_int_or_bool_qty_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", True)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", False)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 2.5)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", "2")])


def test_ac1_4_exactly_20_distinct_skus_accepted():
    catalog_20 = [
        Product(sku=f"SKU_{i}", name=f"Product {i}", unit_price=1.0 + i, zone="A", bin=f"{i:02d}")
        for i in range(20)
    ]
    stock_20 = {f"SKU_{i}": 10 for i in range(20)}
    srv = OrderService(catalog=catalog_20, stock=stock_20)

    lines_20 = [(f"SKU_{i}", 1) for i in range(20)]
    order = srv.create_order("C1", lines_20)
    assert len(order.lines) == 20
    assert order.lines[0].sku == "SKU_0"
    assert order.lines[19].sku == "SKU_19"


def test_ac1_4_more_than_20_distinct_skus_raises_validation_error():
    catalog_21 = [
        Product(sku=f"SKU_{i}", name=f"Product {i}", unit_price=1.0 + i, zone="A", bin=f"{i:02d}")
        for i in range(21)
    ]
    stock_21 = {f"SKU_{i}": 10 for i in range(21)}
    srv = OrderService(catalog=catalog_21, stock=stock_21)

    lines_21 = [(f"SKU_{i}", 1) for i in range(21)]
    with pytest.raises(ValidationError):
        srv.create_order("C1", lines_21)


def test_ac1_4_empty_lines_or_uncataloged_sku_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("NON_EXISTENT_SKU", 1)])

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1), ("NON_EXISTENT_SKU", 2)])


def test_ac1_5_customer_id_whitespace_stripped(service):
    order = service.create_order("  CUST123  ", [("SKU1", 1)])
    assert order.customer_id == "CUST123"


def test_ac1_5_empty_or_whitespace_customer_id_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU1", 1)])

    with pytest.raises(ValidationError):
        service.create_order("\t\n", [("SKU1", 1)])


def test_ac1_6_valid_priority_standard_and_express(service):
    order_std = service.create_order("C1", [("SKU1", 1)], priority="STANDARD")
    assert order_std.priority == "STANDARD"

    order_exp = service.create_order("C1", [("SKU1", 1)], priority="EXPRESS")
    assert order_exp.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="URGENT")

    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU1", 1)], priority="standard")


def test_ac1_7_create_order_does_not_reserve_stock(service):
    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10

    service.create_order("C1", [("SKU1", 5)])

    assert service.on_hand("SKU1") == 10
    assert service.available("SKU1") == 10
