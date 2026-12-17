"""Seeded defects. The agent tests `buggy` = reference with ALL of these applied; it never sees this file.

Each bug is a one-line patch that breaks exactly one acceptance criterion. The grader also builds one
variant per bug (reference + that bug only) to decide which bugs a test suite can detect.
"""

BUGS = [
    {"id": "B1", "ac": "AC3.2", "title": "Bulk discount starts at 51 units instead of 50",
     "old": "if line.qty >= BULK_QTY:", "new": "if line.qty > BULK_QTY:"},
    {"id": "B2", "ac": "AC3.3", "title": "Free-shipping threshold uses the subtotal before the bulk discount",
     "old": "shipping = 0.0 if net >= FREE_SHIPPING_THRESHOLD", "new": "shipping = 0.0 if subtotal >= FREE_SHIPPING_THRESHOLD"},
    {"id": "B3", "ac": "AC4.3", "title": "EXPRESS orders are partially allocated even when allow_partial=False",
     "old": "elif allow_partial:", "new": "elif allow_partial or order.priority == \"EXPRESS\":"},
    {"id": "B4", "ac": "AC5.2", "title": "Cancelling an ALLOCATED order does not release its reserved stock",
     "old": "if order.status in (\"ALLOCATED\", \"BACKORDERED\"):", "new": "if order.status == \"BACKORDERED\":"},
    {"id": "B5", "ac": "AC8.2", "title": "Returns on day 30 after shipping are rejected",
     "old": "days > RETURN_WINDOW_DAYS", "new": "days >= RETURN_WINDOW_DAYS"},
    {"id": "B6", "ac": "AC1.3", "title": "Order lines with quantity 0 are accepted",
     "old": "or qty < 1:\n                raise ValidationError(f\"quantity for",
     "new": "or qty < 0:\n                raise ValidationError(f\"quantity for"},
]
