"""Warehouse order service - an in-memory order-management API.

Create orders, quote prices, allocate stock, ship, cancel, build pick lists and process returns.
The required behaviour is specified in stories.md (user stories + acceptance criteria).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

BULK_QTY = 50                     # a line with at least this many units gets the bulk discount
BULK_DISCOUNT = 0.10              # 10 % off that line's amount
STANDARD_SHIPPING = 9.99
EXPRESS_SURCHARGE = 15.00
FREE_SHIPPING_THRESHOLD = 500.00
RETURN_WINDOW_DAYS = 30
MAX_LINES = 20
PRIORITIES = ("STANDARD", "EXPRESS")


class OrderError(Exception):
    """Base class for every error raised by OrderService."""


class ValidationError(OrderError):
    """The request is malformed (bad customer, SKU, quantity, priority, date, ...)."""


class NotFoundError(OrderError):
    """No order with the given id."""


class InvalidStateError(OrderError):
    """The operation is not allowed in the order's current status."""


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    unit_price: float
    zone: str        # warehouse zone, e.g. "A"
    bin: str         # bin location, e.g. "A-03-2"


@dataclass
class OrderLine:
    sku: str
    qty: int
    unit_price: float
    reserved: int = 0     # units currently reserved for this line
    returned: int = 0     # units returned after shipping


@dataclass
class Order:
    order_id: str
    customer_id: str
    lines: list[OrderLine]
    priority: str = "STANDARD"
    status: str = "NEW"               # NEW, ALLOCATED, BACKORDERED, SHIPPED, CANCELLED
    shipped_on: date | None = None


class OrderService:
    """In-memory warehouse order service."""

    def __init__(self, catalog: list[Product], stock: dict[str, int]):
        """`catalog`: sellable products. `stock`: SKU -> units on hand (a catalog SKU missing here has 0)."""
        self._catalog = {p.sku: p for p in catalog}
        self._on_hand = {sku: int(stock.get(sku, 0)) for sku in self._catalog}
        self._reserved = {sku: 0 for sku in self._catalog}
        self._orders: dict[str, Order] = {}
        self._next_id = 1

    # ------------------------------------------------------------------ stock
    def on_hand(self, sku: str) -> int:
        """Units physically in the warehouse. Unknown SKU -> ValidationError."""
        self._product(sku)
        return self._on_hand[sku]

    def available(self, sku: str) -> int:
        """Units on hand that are not reserved by any order. Unknown SKU -> ValidationError."""
        self._product(sku)
        return self._on_hand[sku] - self._reserved[sku]

    # ------------------------------------------------------------------ orders
    def create_order(self, customer_id: str, lines: list[tuple[str, int]],
                     priority: str = "STANDARD") -> Order:
        """Create a NEW order from (sku, qty) pairs. See US1."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise ValidationError("customer_id is required")
        if priority not in PRIORITIES:
            raise ValidationError(f"unknown priority {priority!r}")
        if not lines:
            raise ValidationError("an order needs at least one line")
        merged: dict[str, int] = {}
        for sku, qty in lines:
            self._product(sku)
            if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
                raise ValidationError(f"quantity for {sku} must be a positive integer")
            merged[sku] = merged.get(sku, 0) + qty
        if len(merged) > MAX_LINES:
            raise ValidationError(f"at most {MAX_LINES} distinct SKUs per order")
        order_id = f"ORD-{self._next_id:04d}"
        self._next_id += 1
        order = Order(order_id, customer_id.strip(),
                      [OrderLine(sku, qty, self._catalog[sku].unit_price) for sku, qty in merged.items()],
                      priority)
        self._orders[order_id] = order
        return order

    def get_order(self, order_id: str) -> Order:
        """Return the order. Unknown id -> NotFoundError. See US2."""
        try:
            return self._orders[order_id]
        except KeyError:
            raise NotFoundError(f"no order {order_id!r}") from None

    def quote(self, order_id: str) -> dict[str, float]:
        """Price the order: {"subtotal", "discount", "shipping", "total"}. See US3."""
        order = self.get_order(order_id)
        subtotal = 0.0
        discount = 0.0
        for line in order.lines:
            amount = line.unit_price * line.qty
            subtotal += amount
            if line.qty >= BULK_QTY:
                discount += amount * BULK_DISCOUNT
        net = subtotal - discount
        shipping = 0.0 if net >= FREE_SHIPPING_THRESHOLD else STANDARD_SHIPPING
        if order.priority == "EXPRESS":
            shipping += EXPRESS_SURCHARGE
        return {"subtotal": round(subtotal, 2), "discount": round(discount, 2),
                "shipping": round(shipping, 2), "total": round(net + shipping, 2)}

    def allocate(self, order_id: str, allow_partial: bool = False) -> Order:
        """Reserve stock for the order. See US4."""
        order = self.get_order(order_id)
        if order.status not in ("NEW", "BACKORDERED"):
            raise InvalidStateError(f"cannot allocate an order in status {order.status}")
        if all(self.available(line.sku) >= line.qty - line.reserved for line in order.lines):
            for line in order.lines:
                self._reserve(line, line.qty - line.reserved)
            order.status = "ALLOCATED"
        elif allow_partial:
            for line in order.lines:
                self._reserve(line, min(self.available(line.sku), line.qty - line.reserved))
            order.status = "BACKORDERED"
        else:
            order.status = "BACKORDERED"
        return order

    def cancel(self, order_id: str) -> Order:
        """Cancel the order and release its reservations. See US5."""
        order = self.get_order(order_id)
        if order.status in ("SHIPPED", "CANCELLED"):
            raise InvalidStateError(f"cannot cancel an order in status {order.status}")
        if order.status in ("ALLOCATED", "BACKORDERED"):
            self._release(order)
        order.status = "CANCELLED"
        return order

    def ship(self, order_id: str, ship_date: date) -> Order:
        """Ship an ALLOCATED order: stock leaves the warehouse. See US6."""
        order = self.get_order(order_id)
        if order.status != "ALLOCATED":
            raise InvalidStateError(f"cannot ship an order in status {order.status}")
        for line in order.lines:
            self._on_hand[line.sku] -= line.qty
        self._release(order)
        order.status = "SHIPPED"
        order.shipped_on = ship_date
        return order

    def pick_list(self, order_id: str) -> list[dict]:
        """Rows {"sku", "zone", "bin", "qty"} for an ALLOCATED order, sorted by zone then bin. See US7."""
        order = self.get_order(order_id)
        if order.status != "ALLOCATED":
            raise InvalidStateError("pick lists exist only for ALLOCATED orders")
        rows = []
        for line in order.lines:
            p = self._catalog[line.sku]
            rows.append({"sku": line.sku, "zone": p.zone, "bin": p.bin, "qty": line.qty})
        return sorted(rows, key=lambda r: (r["zone"], r["bin"]))

    def return_items(self, order_id: str, sku: str, qty: int, return_date: date) -> float:
        """Return shipped units; restocks them and returns the refund amount. See US8."""
        order = self.get_order(order_id)
        if order.status != "SHIPPED":
            raise InvalidStateError("only SHIPPED orders accept returns")
        if return_date < order.shipped_on:
            raise ValidationError("return_date is before the ship date")
        if (return_date - order.shipped_on).days > RETURN_WINDOW_DAYS:
            raise InvalidStateError("return window has closed")
        line = next((ln for ln in order.lines if ln.sku == sku), None)
        if line is None:
            raise ValidationError(f"{sku} is not on order {order_id}")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1 or qty > line.qty - line.returned:
            raise ValidationError("invalid return quantity")
        line.returned += qty
        self._on_hand[sku] += qty
        rate = (1 - BULK_DISCOUNT) if line.qty >= BULK_QTY else 1.0
        return round(qty * line.unit_price * rate, 2)

    # ------------------------------------------------------------------ internals
    def _product(self, sku: str) -> Product:
        try:
            return self._catalog[sku]
        except (KeyError, TypeError):
            raise ValidationError(f"unknown SKU {sku!r}") from None

    def _reserve(self, line: OrderLine, units: int) -> None:
        self._reserved[line.sku] += units
        line.reserved += units

    def _release(self, order: Order) -> None:
        for line in order.lines:
            self._reserved[line.sku] -= line.reserved
            line.reserved = 0
