# Store overview: order steps, today's shoppers, most viewed — design

Date: 2026-11-30 · Status: approved by the owner ("koro taile" to options 1, 2, 3). Small change on top of
`2026-11-30-admin-redesign-design.md`; same look, permissions model and accuracy rules.

## Intent
Save the owner time on daily order handling and show what shoppers actually do, using data the store
already records (`Order.status`, `AnalyticsEvent` product_view / cart_add / checkout / order).

## Approaches
| Approach | Trade-off | Decision |
|---|---|---|
| Extend `shop/admin_dashboard.py` + overview template, one small POST admin view for the step button | Reuses existing rules; small | **Chosen** (one sensible way) |
| Django admin bulk action on the order list | Already possible but needs several clicks; not on the overview | Rejected |
| Client-side (AJAX) status changes | Extra JS and error states for little gain | Rejected |

## Design
1. **Order steps** (needs `view_order`): counts for Awaiting payment, Received, Confirmed, Processing,
   Packed, Shipped, each linking to the order list filtered by that status.
   **Next-step button** on each Latest-orders row (needs `change_order`): Received→Confirmed ("Confirm"),
   Confirmed→Processing ("Start processing"), Processing→Packed ("Mark packed"), Shipped→Delivered
   ("Mark delivered"). Packed→Shipped links to the order form ("Add courier & ship"). No button for
   Awaiting payment, Delivered, Cancelled. The POST view: CSRF, permission check, refuses if the order's
   status changed since the page loaded, applies the existing rule that CARD / ONLINE_BKASH / BKASH orders
   need `payment_status='paid'` before fulfilment changes, saves the status (activity signals run),
   creates an `OrderStatusEvent`, writes an admin log entry, and returns to the overview with a message.
   Changing the step never changes payment status.
2. **Today's shoppers** (needs `view_store_analytics`): today's journey in store time using exactly the
   Analytics "Shopping journey" rule (ordered stages per visitor), with each step's share of viewers.
3. **Most viewed this week** (needs `view_store_analytics`): last 7 days including today; top 5 products by
   distinct visitors who viewed them, with units ordered in the same window (non-cancelled orders) and a
   "No orders yet" tag when viewed but not ordered.

## Non-goals
No change to payment, stock or customer notification behaviour; no new models or migrations.
