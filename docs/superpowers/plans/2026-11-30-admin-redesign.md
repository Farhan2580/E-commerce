# Admin Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the GadgetFlow admin the storefront's Sunset look, an informative Store overview, ৳-formatted money and filters that surface data problems, with every figure matching Analytics.

**Architecture:** Keep Django admin. Add `shop/admin_dashboard.py` (pure data functions for the overview), new list filters and money columns in `shop/admin_helpers.py`/`shop/admin.py`, a rewritten `admin/index.html`, and a theme layer `shop/static/shop/admin/theme.css` loaded after `workspace.css`.

**Tech Stack:** Django 6.1 admin, plain CSS, inline SVG; tests with Django `TestCase` via `manage.py test shop --parallel 1`.

**Spec:** `docs/superpowers/specs/2026-11-30-admin-redesign-design.md`

## Global Constraints

- No new packages, models, migrations or permission changes. Commit only when the owner asks.
- Money text: `৳` + Western thousands grouping, paisa only when non-zero: `৳86,500`, `৳1,450.50` (same as storefront `floatformat:'-2g'`).
- "This month" delivered value = sum of `Order.total_price` where `status='delivered'`, by `date_ordered`, includes shipping, before refunds — identical to `shop.analytics.build_report`.
- Pending fulfilment = statuses `received, confirmed, processing, packed` (existing `FulfillmentFilter`).
- Days and months use `settings.TIME_ZONE` (`Asia/Dhaka`) via `shop.analytics.bounds`.
- Every overview block is shown only if the user can view the model (`shop.admin_site.can_view`).
- Palette: `#C2410C`, `#C2255C`, `#9C36B5`, `#6741D9`, ink `#182230`, page `#FBF8F6`; white text ≥ 4.5:1.

## Review Focus

- Empty store (no orders/products) → every block shows a friendly empty state; no crash, no division by zero. (Task 3 `test_empty_store`)
- Staff user with only product permissions → no order/support blocks and no links to pages they cannot open. (Task 4 `test_limited_staff_sees_only_permitted_blocks`)
- Order placed 00:30 Dhaka time (18:30 UTC the day before) counts as today. (Task 3 `test_today_uses_store_time_zone`)
- Products with options: "no stock number" ignores them; "below cost" checks the option's own cost and price. (Task 2 `test_options_are_judged_by_their_own_numbers`)
- Large and fractional amounts format correctly (`৳399,999`, `৳1,450.50`, `৳0`). (Task 1 `test_taka_formats`)

---

### Task 1: ৳ money columns

**Files:**
- Modify: `shop/admin_helpers.py` (add `taka`), `shop/admin.py` (`ProductAdmin.list_display`, `OrderAdmin.list_display`)
- Test: `shop/test_admin_redesign.py`

**Interfaces:**
- Produces: `taka(value: Decimal | int | None) -> str` in `shop/admin_helpers.py` (`None` → `'—'`); `ProductAdmin.price_display`, `OrderAdmin.total_display` (`@admin.display(description='Price'|'Total', ordering='price'|'total_price')`).

- [ ] **Step 1: Write failing tests** `test_taka_formats` (`taka(Decimal('399999'))=='৳399,999'`, `taka(Decimal('1450.50'))=='৳1,450.50'`, `taka(0)=='৳0'`, `taka(None)=='—'`) and `test_lists_show_taka` (superuser GET product and order changelists contain `৳86,500` / `৳1,450`).
- [ ] **Step 2:** Run `.venv-new/Scripts/python.exe manage.py test shop.test_admin_redesign --parallel 1` → fails (ImportError).
- [ ] **Step 3:** Implement `taka` with `floatformat(value, '-2g')`; replace `'price'` / `'total_price'` in the two `list_display` tuples with the display methods (keep column position).
- [ ] **Step 4:** Re-run → pass.

### Task 2: Data-check list filters

**Files:**
- Modify: `shop/admin_helpers.py`, `shop/admin.py` (`ProductAdmin.list_filter`, `OrderAdmin.list_filter`, `OfferAdmin.list_filter`)
- Test: `shop/test_admin_redesign.py`

**Interfaces:**
- Produces (all `admin.SimpleListFilter`):
  - `ProductAttentionFilter`, `parameter_name='attention'`, values `no_photo` (image blank/null), `no_stock` (no variants, stock null), `no_cost` (cost_price null), `below_cost` (no variants and cost_price > price, OR any variant cost_price > variant price).
  - `OrderCheckFilter`, `parameter_name='check'`, value `zero_total` (total_price = 0, status ≠ cancelled).
  - `OfferEndFilter`, `parameter_name='end_date'`, value `none` (is_active and ends_at null).
  - Module function `attention_querysets() -> dict[str, QuerySet]` keyed `no_photo, no_stock, no_cost, below_cost, open_offers, zero_orders`, used by both the filters and Task 3 so counts and links can never disagree.

- [ ] **Step 1: Write failing tests** `test_attention_filters_return_flagged_rows` (for each value, changelist `?attention=…` / `?check=zero_total` / `?end_date=none` lists exactly the crafted flagged objects) and `test_options_are_judged_by_their_own_numbers` (product with a variant and blank product stock is not `no_stock`; variant cost 900 > price 800 is `below_cost`).
- [ ] **Step 2:** Run → fails.
- [ ] **Step 3:** Implement `attention_querysets` and the three filters; append filters to the three `list_filter` tuples.
- [ ] **Step 4:** Re-run → pass.

### Task 3: Overview data

**Files:**
- Create: `shop/admin_dashboard.py`
- Modify: `shop/admin_site.py` (`StoreAdminSite.index` passes `dashboard_context(request)`; keep `store_admin_stats` key for existing tests, now produced by `stat_cards`)
- Test: `shop/test_admin_redesign.py`

**Interfaces:**
- Consumes: `taka`, `attention_querysets` (Tasks 1–2); `shop.analytics.bounds`; `shop.discount_line.discount_line`; `shop.services.settings_for_store`.
- Produces in `shop/admin_dashboard.py`:
  - `stat_cards(user, today: date) -> list[dict]` keys `label, value, note, url, attention` — labels exactly `Today`, `Waiting orders`, `Low stock`, `This month`. Today value `"3 orders"`/`"1 order"`, note `"৳X placed · cancelled not counted"`; This month value `taka(delivered value)`, note `"Delivered · N orders placed this month"`.
  - `attention_items(user) -> list[dict]` keys `label, count, url`, only non-zero; labels: `products have no photo`, `products have no stock number`, `products have no cost price`, `products are priced below cost`, `active offers have no end date`, `orders have a ৳0 total` (singular forms for 1).
  - `latest_orders(limit=5) -> list[Order]`.
  - `sales_30_days(today: date) -> dict` keys `total (Decimal)`, `has_sales (bool)`, `points (str, SVG polyline in a 300×80 box)`, `first_label`, `last_label`.
  - `best_sellers(today: date, limit=5) -> list[dict]` keys `name, units` (delivered orders this month, by `OrderItem.quantity`).
  - `activity(user) -> list[dict]` keys `label, count, url` for preorders `status='requested'`, questions with blank answer, support `status='new'`, payment claims `status='awaiting'`; plus `latest_reviews(limit=3)`.
  - `dashboard_context(request) -> dict` combining all of the above plus `discount_line_items` (first 8) and `discount_line_on`.

- [ ] **Step 1: Write failing tests** `test_today_uses_store_time_zone` (order at 2026-11-30 18:30 UTC counts for 2026-12-01 Dhaka), `test_cancelled_orders_not_counted_today`, `test_month_value_matches_analytics` (equals `build_report({'start': first_of_month, 'end': today})` delivered value), `test_attention_counts_match_filters` (each item's count equals the row count at its URL), `test_sales_chart_without_sales` (`has_sales is False`), `test_best_sellers_use_delivered_units`, `test_empty_store` (all functions return empty/zero values, `dashboard_context` renders).
- [ ] **Step 2:** Run → fails (module missing).
- [ ] **Step 3:** Implement the functions; points scale each day's value to the box height (max value → y=4, zero → y=76).
- [ ] **Step 4:** Re-run → pass, plus existing `shop.test_admin_workspace`.

### Task 4: Store overview page

**Files:**
- Modify: `shop/templates/admin/index.html`
- Create: `shop/templates/admin/shop/includes/overview_*.html` only if a block exceeds ~25 lines
- Test: `shop/test_admin_redesign.py`

**Interfaces:**
- Consumes: `dashboard_context` keys from Task 3.

- [ ] **Step 1: Write failing tests** `test_overview_shows_blocks` (superuser sees headings `Needs your attention`, `Latest orders`, `Sales, last 30 days`, `Best sellers this month`, `Discount line now`, `New activity`, and quick links to product add, ticker message add, analytics, site) and `test_limited_staff_sees_only_permitted_blocks` (staff with only `view_product` sees `Needs your attention` product items but no `Latest orders`, no order URLs).
- [ ] **Step 2:** Run → fails.
- [ ] **Step 3:** Rewrite `index.html` per the spec's "Chosen look": gradient hero (eyebrow, greeting from `greeting(now)` → `Good morning` 05–11, `Good afternoon` 12–16, `Good evening` otherwise, date, quick buttons) holding the 4 glass stat cards → two-column grid (left: attention, sales chart, best sellers; right: latest orders, discount line, activity) → existing directory and recent actions. "All clear" when attention list is empty. Sidebar (`nav_sidebar.html`) gets icons and count badges from `sidebar_counts(user) -> dict` (`products`, `orders_waiting`, `preorders_new`) added in Task 3; header bell (`base_site.html` `usertools` block) shows `activity_total` linking to `#overview-activity`.
- [ ] **Step 4:** Re-run → pass.

### Task 5: Theme across admin, Analytics and Store operations

**Files:**
- Create: `shop/static/shop/admin/theme.css`
- Modify: `shop/templates/admin/base_site.html` (link `theme.css` after `workspace.css`), `shop/static/shop/admin/analytics.css` (readable section headings, palette), `shop/templates/admin/shop/store_dashboard.html` + its view (money via `taka`)
- Test: `shop/test_admin_redesign.py`, existing `shop/test_staticfiles.py`

- [ ] **Step 1: Write failing tests** `test_admin_pages_load_theme` (admin index HTML links `shop/admin/theme.css`) and `test_store_operations_formats_money` (page shows `৳0` / `৳` amounts, not bare `0`).
- [ ] **Step 2:** Run → fails.
- [ ] **Step 3:** Write `theme.css` per spec "Visual theme" (variables for light/dark, links, fieldset headers, buttons and object-tools fix, `accent-color` checkboxes, change-list card with `overflow-x:auto`, filter panel below list ≤ 767px, overview layout styles); fix Analytics headings; restyle Store operations.
- [ ] **Step 4:** Re-run tests → pass; `collectstatic` with production settings succeeds.

### Task 6: Verify in the browser and full suite

- [ ] **Step 1:** Run `.venv-new/Scripts/python.exe manage.py test shop --parallel 1` → all pass.
- [ ] **Step 2:** Headless Chrome: index, product list, product change form, order list, Analytics, Store operations at 1440px and 390px, light and dark; no horizontal page overflow, no JS errors, checkboxes visible, "ADD PRODUCT" label clear.
- [ ] **Step 3:** Delete the temporary local admin session used for screenshots.
