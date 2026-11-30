# Overview Insights Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add order steps with one-click next-step buttons, today's shopper journey and most viewed products to the admin Store overview.

**Architecture:** Data functions in `shop/admin_dashboard.py`; the journey rule extracted from `shop/analytics.build_report` into `shop.analytics.journey_counts(lo, hi)` so both screens share it; one POST view registered in `StoreAdminSite.get_urls` as `admin:order_next_step`.

**Tech Stack:** Django 6.1 admin; tests via `.venv-new/Scripts/python.exe manage.py test shop --parallel 1`.

**Spec:** `docs/superpowers/specs/2026-11-30-overview-insights-design.md`

## Global Constraints
- No models, migrations or packages. Commit only when the owner asks.
- Step changes never touch `payment_status`; CARD / ONLINE_BKASH / BKASH need `payment_status == 'paid'`.
- Store time zone via `shop.analytics.bounds`; journey numbers equal Analytics for the same range.

## Review Focus
- Two staff click the same order's button → second click is refused, no double step. (Task 2 `test_stale_click_is_refused`)
- Staff with view but not change permission → sees steps, no buttons; direct POST is 403. (Task 2 `test_view_only_staff_cannot_advance`)
- Unpaid online order → refused with the existing message. (Task 2 `test_unpaid_online_order_is_refused`)
- GET to the step URL → 405, nothing changes. (Task 2 `test_get_is_not_allowed`)
- No shopper events today → friendly empty state, no division by zero. (Task 3 `test_no_events_today`)

---

### Task 1: Order steps data
**Files:** Modify `shop/admin_dashboard.py`; Test `shop/test_admin_redesign.py`
**Interfaces — Produces:** `order_steps() -> list[dict]` keys `code, label, count, url` for awaiting_payment, received, confirmed, processing, packed, shipped; `NEXT_STEP = {'received': ('confirmed', 'Confirm'), 'confirmed': ('processing', 'Start processing'), 'processing': ('packed', 'Mark packed'), 'shipped': ('delivered', 'Mark delivered')}`; `latest_orders()` rows gain `next_code`, `next_label`, `ship_url` (packed only).
- [ ] Failing tests `test_order_steps_counts_and_links`, `test_latest_orders_offer_the_right_next_step` → implement → pass.

### Task 2: One-click next step
**Files:** Create view in `shop/admin_dashboard.py` (`order_next_step(request, pk)`), register in `shop/admin_site.py` `get_urls` as `orders/<int:pk>/next-step/` name `order_next_step`; Test `shop/test_admin_redesign.py`
**Interfaces — Consumes:** `NEXT_STEP`. POST fields: `from` (status shown on the page).
- [ ] Failing tests `test_next_step_moves_order_and_records_history` (status, OrderStatusEvent, LogEntry, payment unchanged, redirect to index with message), `test_stale_click_is_refused`, `test_view_only_staff_cannot_advance`, `test_unpaid_online_order_is_refused`, `test_get_is_not_allowed` → implement → pass.

### Task 3: Today's shoppers and most viewed
**Files:** Modify `shop/analytics.py` (extract `journey_counts(lo, hi) -> list[int]` used by `build_report`), `shop/admin_dashboard.py` (`shoppers_today(today) -> dict` keys `steps` [{label, count, percent}], `has_data`; `most_viewed(today, limit=5) -> list[dict]` keys `name, viewers, units, url`); Test `shop/test_admin_redesign.py`
- [ ] Failing tests `test_shoppers_today_matches_analytics_journey`, `test_no_events_today`, `test_most_viewed_counts_visitors_and_units` → implement → pass; `shop.test_analytics` stays green.

### Task 4: Overview template, styles, verification
**Files:** Modify `shop/templates/admin/index.html`, `shop/static/shop/admin/theme.css`, `dashboard_context`
- [ ] Failing test `test_overview_shows_steps_shoppers_and_most_viewed` (headings `Order steps`, `Today's shoppers`, `Most viewed this week`; a next-step form posting to `admin:order_next_step`) → implement → pass.
- [ ] Full suite green; browser check desktop/phone, light/dark.
