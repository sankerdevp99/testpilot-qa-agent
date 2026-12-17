import pytest
from orders import (
    OrderService,
    Product,
    ValidationError,
)


@pytest.fixture
def sample_catalog() -> list[Product]:
    return [
        Product(sku="SKU-001", name="Widget A", unit_price=10.0, zone="A", bin="01"),
        Product(sku="SKU-002", name="Widget B", unit_price=20.0, zone="A", bin="02"),
        Product(sku="SKU-003", name="Widget C", unit_price=15.5, zone="B", bin="01"),
    ]


@pytest.fixture
def sample_stock() -> dict[str, int]:
    return {
        "SKU-001": 100,
        "SKU-002": 50,
        "SKU-003": 200,
    }


@pytest.fixture
def service(sample_catalog: list[Product], sample_stock: dict[str, int]) -> OrderService:
    return OrderService(catalog=sample_catalog, stock=sample_stock)


# AC1.1: Sequential order IDs and rejected request sequence handling
def test_ac1_1_create_order_sequential_ids(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)], "STANDARD")
    order2 = service.create_order("C2", [("SKU-001", 1)], "STANDARD")

    assert order1.order_id == "ORD-0001"
    assert order1.customer_id == "C1"
    assert order1.status == "NEW"

    assert order2.order_id == "ORD-0002"
    assert order2.customer_id == "C2"
    assert order2.status == "NEW"


def test_ac1_1_rejected_request_does_not_consume_id(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)])
    assert order1.order_id == "ORD-0001"

    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])

    order2 = service.create_order("C2", [("SKU-001", 1)])
    assert order2.order_id == "ORD-0002"


# AC1.2: Duplicate SKUs merged, order of first appearance preserved, prices copied from catalog
def test_ac1_2_duplicate_skus_merged_preserving_order_and_price(service: OrderService):
    order = service.create_order("C1", [("SKU-002", 2), ("SKU-001", 1), ("SKU-002", 3)])

    assert len(order.lines) == 2

    assert order.lines[0].sku == "SKU-002"
    assert order.lines[0].qty == 5
    assert order.lines[0].unit_price == pytest.approx(20.0)

    assert order.lines[1].sku == "SKU-001"
    assert order.lines[1].qty == 1
    assert order.lines[1].unit_price == pytest.approx(10.0)


# AC1.3: Quantity validation (int >= 1, bool rejected)
def test_ac1_3_min_valid_quantity_one(service: OrderService):
    order = service.create_order("C1", [("SKU-001", 1)])
    assert order.lines[0].qty == 1


def test_ac1_3_zero_quantity_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", 0)])


def test_ac1_3_negative_quantity_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", -5)])


def test_ac1_3_bool_quantity_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", True)])  # type: ignore[arg-type]


# AC1.4: SKUs catalog check, lines count limit (1..20 distinct SKUs)
def test_ac1_4_exactly_20_distinct_skus_allowed():
    catalog = [
        Product(sku=f"SKU-{i:02d}", name=f"Item {i}", unit_price=10.0, zone="A", bin=f"{i:02d}")
        for i in range(1, 21)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"SKU-{i:02d}", 1) for i in range(1, 21)]

    order = svc.create_order("C1", lines)
    assert len(order.lines) == 20


def test_ac1_4_more_than_20_distinct_skus_raises_validation_error():
    catalog = [
        Product(sku=f"SKU-{i:02d}", name=f"Item {i}", unit_price=10.0, zone="A", bin=f"{i:02d}")
        for i in range(1, 22)
    ]
    svc = OrderService(catalog=catalog, stock={})
    lines = [(f"SKU-{i:02d}", 1) for i in range(1, 22)]

    with pytest.raises(ValidationError):
        svc.create_order("C1", lines)


def test_ac1_4_empty_lines_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [])


def test_ac1_4_unknown_sku_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("UNKNOWN-SKU", 1)])


# AC1.5: customer_id validation and trimming
def test_ac1_5_customer_id_whitespace_stripped(service: OrderService):
    order = service.create_order("  C100 ", [("SKU-001", 1)])
    assert order.customer_id == "C100"


def test_ac1_5_single_character_customer_id(service: OrderService):
    order = service.create_order(" A ", [("SKU-001", 1)])
    assert order.customer_id == "A"


def test_ac1_5_empty_or_whitespace_customer_id_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("", [("SKU-001", 1)])

    with pytest.raises(ValidationError):
        service.create_order("   ", [("SKU-001", 1)])


# AC1.6: priority validation
def test_ac1_6_valid_priorities_accepted(service: OrderService):
    order1 = service.create_order("C1", [("SKU-001", 1)], "STANDARD")
    assert order1.priority == "STANDARD"

    order2 = service.create_order("C1", [("SKU-001", 1)], "EXPRESS")
    assert order2.priority == "EXPRESS"


def test_ac1_6_invalid_priority_raises_validation_error(service: OrderService):
    with pytest.raises(ValidationError):
        service.create_order("C1", [("SKU-001", 1)], priority="OVERNIGHT")


# AC1.7: Stock reservation check on creation
def test_ac1_7_create_order_does_not_change_stock(service: OrderService):
    initial_on_hand = service.on_hand("SKU-001")
    initial_available = service.available("SKU-001")

    assert initial_on_hand == 100
    assert initial_available == 100

    service.create_order("C1", [("SKU-001", 10)])

    assert service.on_hand("SKU-001") == 100
    assert service.available("SKU-001") == 100
