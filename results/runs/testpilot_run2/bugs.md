# Bug reports

## BUG-01 - AC1.3 violated (high)

**Expected (spec):** create_order raises ValidationError when passed line quantity 0, as qty must be an int >= 1.

**Actual:** create_order accepted a line quantity of 0 without raising ValidationError.

**Analysis:** AC1.3 explicitly states every quantity must be an int >= 1 (otherwise raising ValidationError), but the service allowed qty=0.

**Failing tests:** `test_us1.py::test_ac1_3_invalid_qty_raises_validation_error`

```text
test_us1.py:66: in test_ac1_3_invalid_qty_raises_validation_error
    with pytest.raises(ValidationError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E   Failed: DID NOT RAISE ValidationError
```

## BUG-02 - AC3.2 violated (high)

**Expected (spec):** discount of 50.00 for line qty 50 (10% of 500.00)

**Actual:** 0.0

**Analysis:** AC3.2 states that a line with qty >= 50 gets 10% off that line's amount, but the service returned a discount of 0.0.

**Failing tests:** `test_us3.py::test_ac3_2_bulk_discount_qty_49_no_discount_qty_50_gets_ten_percent`, `test_us3.py::test_ac3_2_bulk_discount_multiple_lines_summed`

```text
test_us3.py:57: in test_ac3_2_bulk_discount_qty_49_no_discount_qty_50_gets_ten_percent
    assert quote_50["discount"] == pytest.approx(50.00)
E   assert 0.0 == 50.0 ± 5.0e-05
E     
E     comparison failed
E     Obtained: 0.0
E     Expected: 50.0 ± 5.0e-05
```

## BUG-03 - AC3.3 violated (high)

**Expected (spec):** shipping of 9.99 because subtotal minus discount is 486.00 (< 500.00)

**Actual:** 0.0

**Analysis:** AC3.3 explicitly specifies that the free shipping threshold uses the amount after the bulk discount (540.00 - 54.00 = 486.00). The service improperly evaluated free shipping against the raw subtotal.

**Failing tests:** `test_us3.py::test_ac3_3_free_shipping_threshold_calculated_after_bulk_discount`

```text
test_us3.py:104: in test_ac3_3_free_shipping_threshold_calculated_after_bulk_discount
    assert result["shipping"] == pytest.approx(9.99)
E   assert 0.0 == 9.99 ± 1.0e-05
E     
E     comparison failed
E     Obtained: 0.0
E     Expected: 9.99 ± 1.0e-05
```

## BUG-04 - AC4.3 violated (high)

**Expected (spec):** No units should be reserved for any line (lines[0].reserved == 0) when allow_partial=False and at least one line cannot be fully covered

**Actual:** lines[0].reserved was 5 because the service partially reserved stock for SKU-1 before checking/failing SKU-2

**Analysis:** AC4.3 specifies that if any line cannot be fully covered when allow_partial=False, nothing is reserved across the entire order.

**Failing tests:** `test_us4.py::test_ac4_3_full_allocation_failure_reserves_nothing_sets_backordered`

```text
test_us4.py:77: in test_ac4_3_full_allocation_failure_reserves_nothing_sets_backordered
    assert updated_order.lines[0].reserved == 0
E   AssertionError: assert 5 == 0
E    +  where 5 = OrderLine(sku='SKU-1', qty=5, unit_price=10.0, reserved=5, returned=0).reserved
```

## BUG-05 - AC5.2 violated (high)

**Expected (spec):** Cancelling an order sets line.reserved to 0 for all order lines on the returned order object.

**Actual:** cancelled_order.lines[0].reserved remained 4 after calling cancel().

**Analysis:** AC5.2 explicitly specifies that cancelling releases every reservation of the order and each line.reserved becomes 0.

**Failing tests:** `test_us5.py::test_ac5_2_cancel_allocated_order_releases_reservations_and_resets_line_reserved`

```text
test_us5.py:67: in test_ac5_2_cancel_allocated_order_releases_reservations_and_resets_line_reserved
    assert cancelled_order.lines[0].reserved == 0
E   AssertionError: assert 4 == 0
E    +  where 4 = OrderLine(sku='SKU1', qty=4, unit_price=10.0, reserved=4, returned=0).reserved
```

## BUG-06 - AC8.2 violated (high)

**Expected (spec):** return_items is accepted on day 30 after shipped_on and returns a refund of 10.00

**Actual:** return_items raised InvalidStateError('return window has closed') on day 30

**Analysis:** AC8.2 explicitly states that returns are accepted up to and including 30 days after shipped_on (day 30 is accepted), but the implementation rejects day 30 with InvalidStateError.

**Failing tests:** `test_us8.py::test_ac8_2_return_date_window_boundaries`

```text
test_us8.py:61: in test_ac8_2_return_date_window_boundaries
    refund30 = service.return_items(order.order_id, "SKU1", 1, day_30)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
orders.py:195: in return_items
    raise InvalidStateError("return window has closed")
E   orders.InvalidStateError: return window has closed
```
