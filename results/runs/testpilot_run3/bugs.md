# Bug reports

## BUG-01 - AC1.3 violated (medium)

**Expected (spec):** create_order raises ValidationError when line quantity is 0

**Actual:** create_order accepted quantity 0 without raising ValidationError

**Analysis:** AC1.3 requires every qty to be an int >= 1, raising ValidationError otherwise. Passing 0 should be rejected by the service.

**Failing tests:** `test_us1.py::test_ac1_3_zero_quantity_raises_validation_error`

```text
test_us1.py:79: in test_ac1_3_zero_quantity_raises_validation_error
    with pytest.raises(ValidationError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E   Failed: DID NOT RAISE ValidationError
```

## BUG-02 - AC3.2 violated (high)

**Expected (spec):** discount equal to 50.0 (10% bulk discount for a line with qty >= 50)

**Actual:** discount was 0.0

**Analysis:** AC3.2 states that a line with qty >= 50 gets a 10% bulk discount, but the service returned 0.0 discount for 50 units.

**Failing tests:** `test_us3.py::test_ac3_2_bulk_discount_boundary_50_units`, `test_us3.py::test_ac3_2_bulk_discount_multiple_lines_mixed`

```text
test_us3.py:53: in test_ac3_2_bulk_discount_boundary_50_units
    assert res["discount"] == pytest.approx(50.0, abs=1e-2)
E   assert 0.0 == 50.0 ± 0.01
E     
E     comparison failed
E     Obtained: 0.0
E     Expected: 50.0 ± 0.01
```

## BUG-03 - AC3.3 violated (medium)

**Expected (spec):** shipping equal to 9.99 because net amount after bulk discount (550.0 - 55.0 = 495.0) is below 500.00

**Actual:** shipping was 0.0

**Analysis:** AC3.3 mandates that free shipping threshold evaluates the amount after bulk discount; at 495.00 net, standard shipping of 9.99 applies.

**Failing tests:** `test_us3.py::test_ac3_3_shipping_threshold_uses_net_after_discount`

```text
test_us3.py:94: in test_ac3_3_shipping_threshold_uses_net_after_discount
    assert res["shipping"] == pytest.approx(9.99, abs=1e-2)
E   assert 0.0 == 9.99 ± 0.01
E     
E     comparison failed
E     Obtained: 0.0
E     Expected: 9.99 ± 0.01
```

## BUG-04 - AC4.1 violated (high)

**Expected (spec):** Order status should become 'ALLOCATED' when allocating a BACKORDERED order with sufficient available stock.

**Actual:** Order status remained 'BACKORDERED'.

**Analysis:** AC4.1 specifies BACKORDERED orders can be allocated, and AC4.2/AC4.5 state that if available stock covers outstanding quantity, status becomes ALLOCATED.

**Failing tests:** `test_us4.py::test_ac4_1_allocate_backordered_order_success`

```text
test_us4.py:39: in test_ac4_1_allocate_backordered_order_success
    assert result.status == "ALLOCATED"
E   AssertionError: assert 'BACKORDERED' == 'ALLOCATED'
E     
E     - ALLOCATED
E     + BACKORDERED
```

## BUG-05 - AC4.3 violated (high)

**Expected (spec):** No stock should be reserved (line.reserved == 0) when allow_partial=False and stock is insufficient.

**Actual:** line.reserved was 9.

**Analysis:** AC4.3 states that when allow_partial=False and stock cannot fully cover a line, nothing is reserved even for EXPRESS orders.

**Failing tests:** `test_us4.py::test_ac4_3_allocate_express_order_fails_when_short_allow_partial_false`

```text
test_us4.py:101: in test_ac4_3_allocate_express_order_fails_when_short_allow_partial_false
    assert result.lines[0].reserved == 0
E   AssertionError: assert 9 == 0
E    +  where 9 = OrderLine(sku='SKU-1', qty=10, unit_price=10.0, reserved=9, returned=0).reserved
```

## BUG-06 - AC5.2 violated (high)

**Expected (spec):** available('SKU-1') should return 6 after cancelling an order reserving 6 units.

**Actual:** available('SKU-1') returned 0.

**Analysis:** AC5.2 requires that cancelling an order releases every reservation and available stock increases by the reserved units.

**Failing tests:** `test_us4.py::test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty`, `test_us5.py::test_ac5_2_cancelling_releases_reserved_stock_and_resets_line_reserved`

```text
test_us4.py:141: in test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty
    assert service.available("SKU-1") == 6
E   AssertionError: assert 0 == 6
E    +  where 0 = available('SKU-1')
E    +    where available = <orders.OrderService object at 0x000002A0CC6069F0>.available
```

## BUG-07 - AC8.2 violated (medium)

**Expected (spec):** Returns requested exactly 30 days after shipping (2023-10-31 when shipped on 2023-10-01) should be accepted and processed.

**Actual:** InvalidStateError was raised with message 'return window has closed'.

**Analysis:** AC8.2 states that returns are accepted up to and including 30 days after shipped_on (day 30 is accepted). Returning on 2023-10-31 for an order shipped on 2023-10-01 is exactly 30 days later and should succeed.

**Failing tests:** `test_us8.py::test_ac8_2_return_items_exactly_30_days_after_shipped_on`

```text
test_us8.py:70: in test_ac8_2_return_items_exactly_30_days_after_shipped_on
    refund = service.return_items(order.order_id, "SKU1", 1, date(2023, 10, 31))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
orders.py:195: in return_items
    raise InvalidStateError("return window has closed")
E   orders.InvalidStateError: return window has closed
```
