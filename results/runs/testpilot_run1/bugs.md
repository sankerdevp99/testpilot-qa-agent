# Bug reports

## BUG-01 - AC1.3 violated (high)

**Expected (spec):** create_order must raise ValidationError when a line quantity is less than 1 (e.g. 0 or negative)

**Actual:** create_order completed without raising ValidationError when given a line quantity of 0

**Analysis:** AC1.3 specifies that every qty must be an int >= 1, otherwise raise ValidationError. The implementation allowed quantity 0.

**Failing tests:** `test_us1.py::test_ac1_3_zero_qty_raises_validation_error`

```text
test_us1.py:75: in test_ac1_3_zero_qty_raises_validation_error
    with pytest.raises(ValidationError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E   Failed: DID NOT RAISE ValidationError
```

## BUG-02 - AC3.2 violated (high)

**Expected (spec):** discount of 50.00 for order line with qty 50 (10% off 500.00)

**Actual:** discount returned 0.0

**Analysis:** AC3.2 specifies that a line with qty >= 50 receives a 10% discount on that line's amount, but the service calculated 0 discount.

**Failing tests:** `test_us3.py::test_ac3_2_bulk_discount_boundary_50_units`, `test_us3.py::test_ac3_2_bulk_discount_multiple_lines`, `test_us3.py::test_ac3_3_free_shipping_at_exact_threshold_500_00`, `test_us3.py::test_ac3_3_free_shipping_threshold_uses_net_after_discount`

```text
test_us3.py:64: in test_ac3_2_bulk_discount_boundary_50_units
    assert res["discount"] == pytest.approx(50.00)
E   assert 0.0 == 50.0 ± 5.0e-05
E     
E     comparison failed
E     Obtained: 0.0
E     Expected: 50.0 ± 5.0e-05
```

## BUG-03 - AC4.3 violated (high)

**Expected (spec):** When allow_partial=False, an order with insufficient stock must reserve 0 units and set status to BACKORDERED regardless of priority.

**Actual:** The EXPRESS order reserved 3 units (partially allocated) instead of 0 units.

**Analysis:** AC4.3 explicitly states that when allow_partial=False and any line cannot be fully covered, nothing is reserved, and this holds for every priority including EXPRESS.

**Failing tests:** `test_us4.py::test_ac4_3_allow_partial_false_express_priority_insufficient_stock_reserves_nothing`

```text
test_us4.py:102: in test_ac4_3_allow_partial_false_express_priority_insufficient_stock_reserves_nothing
    assert result.lines[0].reserved == 0
E   AssertionError: assert 3 == 0
E    +  where 3 = OrderLine(sku='SKU1', qty=5, unit_price=10.0, reserved=3, returned=0).reserved
```

## BUG-04 - AC5.2 violated (high)

**Expected (spec):** available('SKU1') returns 2 after cancelling temp_order (which had 2 units reserved).

**Actual:** available('SKU1') returned 0.

**Analysis:** Cancelling an order must release its reserved units back to available stock per AC5.2, but cancel() did not increase available stock when temp_order was cancelled.

**Failing tests:** `test_us4.py::test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty`, `test_us5.py::test_ac5_2_release_reservations_allocated`

```text
test_us4.py:154: in test_ac4_5_reallocate_backordered_order_reserves_outstanding_qty
    assert service.available("SKU1") == 2
E   AssertionError: assert 0 == 2
E    +  where 0 = available('SKU1')
E    +    where available = <orders.OrderService object at 0x00000214259284A0>.available
```

## BUG-05 - AC8.2 violated (medium)

**Expected (spec):** return_items allows returns up to and including 30 days after shipped_on (day 30 accepted) and returns refund of 10.00

**Actual:** InvalidStateError ('return window has closed') was raised for a return exactly 30 days after shipping

**Analysis:** AC8.2 explicitly states that returns are accepted up to and including 30 days after shipped_on (day 30 is accepted), but the implementation rejects day 30 with InvalidStateError.

**Failing tests:** `test_us8.py::test_ac8_2_return_at_exact_30_day_boundary_succeeds`

```text
test_us8.py:93: in test_ac8_2_return_at_exact_30_day_boundary_succeeds
    refund = service.return_items(order_id, "SKU1", 1, return_date=day_30)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
orders.py:195: in return_items
    raise InvalidStateError("return window has closed")
E   orders.InvalidStateError: return window has closed
```
