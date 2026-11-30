# Store analytics

Open **Admin → Analytics** or `/admin/analytics/`. There is a prominent dashboard link on Store overview and a persistent entry in the Admin sidebar. The report has nine section shortcuts: Overview, Sales, Products, Customers, Orders, Inventory, Coupons, Shopping funnel and Profit.

The page includes summary cards, a daily sales line chart, product/coupon/funnel/margin bar charts, order/customer/inventory donut charts, keyboard tooltips, detailed figures, CSV export and responsive light/dark layouts. Charts are rendered locally without a CDN or analytics vendor. Tables and numerical summaries remain available without JavaScript. Product links and order-management links respect the existing model permissions.

## Setup and access

Run `manage.py migrate` with the project's configured interpreter to apply `0024_store_analytics`; deploy static assets using the existing build process. The local store database was backed up under `.local-backups/before-analytics-*.sqlite3` and migrated during implementation. No sample records were added to the store database.

Superusers have access automatically. Other staff need **Shop → Order → Can view store analytics and export reports** in their user or group permissions. This permission intentionally grants access to the full store's financial aggregates and exports. Ordinary product/order permissions alone do not grant analytics access. Reporting is read-only, and responses use Django Admin's login and no-cache protection.

## Reporting definitions

- **Dates:** 7, 30 or 90 days, inclusive of today; custom ranges support up to 366 days. Boundaries use Django's configured timezone, which is displayed beside the reporting range. No future end dates are accepted. The previous period has the same number of calendar days.
- **Delivered order value:** `total_price` of orders currently delivered, grouped by their placement date. Includes shipping; before refunds. It is not verified payment collections or an immutable accounting ledger. Changing fulfillment status changes historical cohort totals. Average order value uses this same delivered cohort.
- **Refunds:** completed refund records created within the selected period, including refunds for older orders. Return counts are requests submitted within the period, not completed returns or a return rate.
- **Products:** delivered item snapshots, ranked by units. Merchandise value excludes shipping and allocates each order's coupon discount proportionally across its line values. Historical deleted-product names are retained. Current category and brand filters affect Products and Inventory only; the rest of the store report remains unfiltered. The review list shows up to 20 current products with no delivered sales in the period, including potentially new products.
- **Customers:** accepted orders exclude cancelled and awaiting-payment states. Registered buyers are grouped by account ID; guest buyers by trimmed, case-normalized email. A new buyer's earliest accepted order falls within the selected range. Returning buyers have an earlier accepted order. Repeat buyers placed at least two accepted orders within the range. Guest/account identities are not merged. Top buyers rank by delivered value; customer emails are never exported or displayed in analytics.
- **Orders:** current status of orders placed within the range. Cancellation rate is cancelled orders divided by all placed orders. Payment status is displayed separately from fulfillment.
- **Inventory:** current SKU snapshot, independent of reporting dates. Each variant counts once; parent stock is ignored when variants exist. Low stock means positive stock at or below the product's threshold. Zero is out of stock; null is untracked. The attention list and its CSV section show up to 50 SKUs, ordered out-of-stock, low, then untracked. The inventory summary covers all matching SKUs.
- **Coupons:** codes and discount snapshots from accepted orders in the range. Usage includes orders still in progress. This is descriptive performance, not proof that a coupon caused a purchase.
- **Profit:** a gross margin estimate for delivered items with recorded purchase cost. Deducts proportionally allocated coupon discounts and snapshot unit cost × quantity. **Excludes refunds, shipping income/cost, fees, tax and operating expenses; it is not net profit.** Unknown costs are excluded and disclosed with unit coverage and excluded merchandise value. Zero cost is a known cost; blank is unknown.

## Purchase costs

Set **Purchase cost** in the Product's base pricing section, or set the option's cost in Product options. Variants use their own cost without falling back to the parent. Checkout snapshots the locked item's cost onto each OrderItem. Cost changes only affect future orders. Historical orders are intentionally not backfilled using today's costs. Order item cost snapshots are read-only in Admin and are not included in public product or quick-view JSON.

## Shopping journey tracking

The server records successful product/quick views, successful cart additions (including bundles, buy-again and PC Builder), non-empty checkout page openings, and saved orders. Consecutive identical actions within 30 seconds are suppressed. Order events are unique per order; checkout retries do not duplicate them. A tracking failure is logged and does not break shopping or undo a saved order.

The funnel counts session identities that progress in order **product view → bag addition → checkout opening → placed order**, all inside the selected time range. Each session contributes at most once to each stage. It is a session funnel, not unique people, paid orders or an abandoned-cart census. Browser/session changes and steps before the selected period are outside the funnel.

Tracking begins after installation, with no invented historical visitors. It uses a hashed random session token and event timestamps/product/order references, without IP addresses, contact details or fingerprinting. Staff browsing and requests with `DNT: 1` or `Sec-GPC: 1` are excluded. Set `STORE_ANALYTICS_ENABLED=0` to stop new event collection while keeping existing reports available. No external tracking requests are made.

## Validation

The full existing/new Django suite passed (232 tests at the first full run); additional checkout idempotency and tracking-disable tests cover the final flow. Browser checks cover 1440, 1024, 768, 390 and 320 pixel widths in light/dark mode, all eight charts, overflow, period filters, CSV, empty states, keyboard tooltips and no-JavaScript tables. Visual fixtures and screenshots live only in the ignored `.browser-preview` directory and use a separate sample database.

## Complete Excel downloads

Use **Download Excel (.xlsx)** in Analytics. The selected dates, category and brand are preserved in the download URL. CSV remains a separate alternative. Install the `openpyxl>=3.1.5,<4` dependency from `requirements.txt` when deploying. No new database migration is needed for Excel exports.

The workbook contains 21 sheets: Overview, Charts, Daily Sales, Products, Customers, Orders, Order Items, Order Status, Payments, Inventory, Stock Summary, No-sales Products, Coupons, Funnel, Profit Summary, Profit Detail, Refunds, Return Requests, Data Checks and Definitions. Overview contains links to the report tabs; Charts contains up to eight charts referencing workbook data, with an explicit no-records message when a source table is empty. The charts summarize the relevant tables while every matching data row remains in the data sheets.

Excel exports remove dashboard top-10/top-20/top-50 display caps. Inventory includes healthy, low, zero and untracked SKUs; Customers and No-sales Products include all matches. Orders and Order Items include every order status inside the reporting dates. Profit Detail is delivered-only. Refunds and return requests use their own recorded/submission dates and may reference orders outside the order-date cohort. Contact details, customer addresses and staff notes are outside this financial analytics export.

Each data sheet includes its scope, timezone, generated timestamp, reporting range, readable widths, wrapped headers, frozen headings, striped filterable tables and print settings. Dates are native Excel dates in store-local time; amounts/counts/percentages are numeric. Currency uses two decimal places, percentages use ratios, and negative amounts retain numeric values with a red accounting-style display. IDs, SKUs, coupon codes and references remain text, preserving leading zeroes and preventing spreadsheet formula execution. Totals are calculated on the server and stored as numbers so they are available immediately without a spreadsheet formula recalculation.

Coupon allocation now uses cumulative half-up cent rounding in item-ID order, shared by dashboard and Excel calculations. This prevents fractional-cent product totals drifting away from the order coupon amount. Missing historical costs remain blank in detailed sheets and are excluded from gross margin; known zero costs remain numeric zero. **Gross margin is not net profit**, as described above.

Data Checks reconciles delivered order value against Overview and Daily Sales, checks order item gross minus coupon plus shipping against recorded order totals, and flags missing item snapshots, invalid coupon amounts and unknown cost coverage. Recorded inconsistencies are disclosed, not rewritten. SQLite exports use a read transaction; PostgreSQL exports started outside an existing transaction use a repeatable-read, read-only transaction. The generated workbook is streamed from a spooled temporary file. If a sheet would exceed Excel capacity, the request asks for a narrower filter rather than silently truncating records.

Validation: 243 Django tests pass, including workbook round-trip checks for all 21 sheets, chart references, complete export rows, penny reconciliation, unknown/zero costs, negative margins, Unicode names, text/formula safety, leading-zero SKUs, date boundaries, local timestamps, empty ranges, permissions and filter preservation. Browser checks at 1440, 768, 390 and 320 pixels verify the actual download response, `.xlsx` MIME type, file name and responsive download controls. Native Microsoft Excel automation was unavailable in the noninteractive session; workbook validation used `openpyxl` and actual HTTP download checks.

No commit or push was performed.
