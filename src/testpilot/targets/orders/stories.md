# Warehouse Order Service - Specification

Module: `orders`. Main class: `OrderService(catalog: list[Product], stock: dict[str, int])`.
`stock` maps SKU -> units on hand; a catalog SKU missing from `stock` has 0 units.
All errors derive from `OrderError`: `ValidationError`, `NotFoundError`, `InvalidStateError`.
Order statuses: `NEW`, `ALLOCATED`, `BACKORDERED`, `SHIPPED`, `CANCELLED`.

Stock terms: **on hand** = units physically in the warehouse (`on_hand(sku)`);
**available** = on hand minus units reserved by orders (`available(sku)`).
`on_hand` / `available` raise `ValidationError` for a SKU that is not in the catalog.

## US1 - Create an order
As a sales clerk I want to create an order for a customer so that it can be fulfilled.

- **AC1.1** `create_order(customer_id, lines, priority="STANDARD")` returns an `Order` with status `NEW`.
  Order ids are sequential per service instance: `"ORD-0001"`, `"ORD-0002"`, ... A rejected request does not use up an id.
- **AC1.2** `lines` is a list of `(sku, qty)` pairs. A SKU repeated in the request is merged into one line whose qty is
  the sum; lines keep the order in which each SKU first appears. Each line's `unit_price` is copied from the catalog.
- **AC1.3** Every qty must be an `int` >= 1 (`bool` is not accepted). Otherwise `ValidationError`.
- **AC1.4** A SKU that is not in the catalog, an empty `lines` list, or more than 20 distinct SKUs raise
  `ValidationError`. Exactly 20 distinct SKUs is allowed.
- **AC1.5** `customer_id` must be a string that is non-empty after stripping whitespace, otherwise `ValidationError`.
  It is stored stripped (`"  C1 "` is stored as `"C1"`).
- **AC1.6** `priority` must be `"STANDARD"` or `"EXPRESS"`, otherwise `ValidationError`.
- **AC1.7** Creating an order does not reserve stock: `available` and `on_hand` are unchanged.

## US2 - Look up an order
As a clerk I want to look up an order by id.

- **AC2.1** `get_order(order_id)` returns the order created earlier (same id, customer, lines, priority, status).
- **AC2.2** An unknown order id raises `NotFoundError` - in `get_order` and in every other method that takes an
  `order_id` (`quote`, `allocate`, `cancel`, `ship`, `pick_list`, `return_items`).

## US3 - Price quote
As a customer I want a price quote so that I know what I will pay.

- **AC3.1** `quote(order_id)` returns a dict with keys `subtotal`, `discount`, `shipping`, `total`.
  `subtotal` = sum over lines of `unit_price * qty`.
- **AC3.2** Bulk discount: a line with qty >= 50 gets 10% off that line's amount. `discount` is the sum of these
  line discounts (0 if no line qualifies). A line with qty 49 gets no discount; qty 50 does.
- **AC3.3** Shipping: standard shipping costs 9.99. It is free (0.00) when `subtotal - discount` is at least 500.00
  (exactly 500.00 ships free). The threshold uses the amount **after** the bulk discount.
- **AC3.4** EXPRESS orders add a 15.00 surcharge to shipping, also when standard shipping is free
  (so EXPRESS shipping is 24.99, or 15.00 when free shipping applies).
- **AC3.5** `total = subtotal - discount + shipping`. All four values are rounded to 2 decimal places.
- **AC3.6** A quote can be requested in any status and does not change the order or stock.

## US4 - Allocate stock
As a warehouse planner I want to reserve stock for orders so that pickers can fulfil them.

- **AC4.1** Only `NEW` or `BACKORDERED` orders can be allocated; any other status raises `InvalidStateError`.
- **AC4.2** If available stock covers every line's outstanding qty, all of it is reserved and the status becomes
  `ALLOCATED`. `available` drops by the reserved units; `on_hand` does not change.
- **AC4.3** `allocate(order_id, allow_partial=False)`: if any line cannot be fully covered, **nothing** is reserved
  and the status becomes `BACKORDERED`. This holds for every priority, EXPRESS included.
- **AC4.4** `allocate(order_id, allow_partial=True)`: if any line cannot be fully covered, each line reserves
  `min(available, outstanding qty)` and the status becomes `BACKORDERED`.
- **AC4.5** Outstanding qty of a line = `qty - reserved`. Re-allocating a `BACKORDERED` order reserves only the
  outstanding units; once every line is fully reserved the status becomes `ALLOCATED`.
- **AC4.6** `line.reserved` shows the units currently reserved for each line.

## US5 - Cancel an order
As a clerk I want to cancel orders so that stock is freed for other customers.

- **AC5.1** `NEW`, `ALLOCATED` and `BACKORDERED` orders can be cancelled; the status becomes `CANCELLED`.
- **AC5.2** Cancelling releases every reservation of the order: `available` goes back up by the reserved units and
  each `line.reserved` becomes 0. `on_hand` does not change.
- **AC5.3** Cancelling a `SHIPPED` or `CANCELLED` order raises `InvalidStateError`.

## US6 - Ship an order
As a dispatcher I want to ship allocated orders.

- **AC6.1** `ship(order_id, ship_date)` works only for `ALLOCATED` orders; any other status raises `InvalidStateError`.
- **AC6.2** Shipping reduces `on_hand` by each line's qty and releases the reservations, so `available` is unchanged
  by shipping. The status becomes `SHIPPED`, `shipped_on` is set to `ship_date` (a `datetime.date`), and every
  `line.reserved` becomes 0.

## US7 - Pick list
As a picker I want a pick list sorted by location so that I walk the warehouse once.

- **AC7.1** `pick_list(order_id)` works only for `ALLOCATED` orders; any other status raises `InvalidStateError`.
- **AC7.2** It returns one dict per line with keys `sku`, `zone`, `bin`, `qty` (zone and bin from the catalog),
  sorted by zone, then by bin (plain string order).

## US8 - Returns
As a customer-service agent I want to process returns of shipped goods.

- **AC8.1** `return_items(order_id, sku, qty, return_date)` works only for `SHIPPED` orders; any other status raises
  `InvalidStateError`.
- **AC8.2** Returns are accepted up to and including 30 days after `shipped_on` (day 30 is accepted, day 31 raises
  `InvalidStateError`). A `return_date` before `shipped_on` raises `ValidationError`.
- **AC8.3** The SKU must be on the order, otherwise `ValidationError`. qty must be an `int` >= 1 and at most the
  shipped qty minus units already returned for that line, otherwise `ValidationError`. Several partial returns
  of the same line are allowed.
- **AC8.4** Returned units go back on hand: `on_hand` and `available` rise by qty.
- **AC8.5** The method returns the refund: `qty * unit_price`, less 10% if the line qty was >= 50 (the bulk
  discount), rounded to 2 decimal places. Shipping is not refunded.
- **AC8.6** Checks happen in this order: status, dates, SKU, quantity.
