# Admin panel redesign — design

Date: 2026-11-30 · Status: approved by the owner ("koro taile") after the dashboard sketch.

## Intent

The owner wants the GadgetFlow admin to look as polished as the storefront, be easy to use day to day,
and show only accurate information. Today the admin works but uses a dark-green look unrelated to the
shop, has visual defects (clipped "ADD PRODUCT" button, solid black checkboxes, unformatted prices,
underlined links everywhere, near-invisible Analytics section headings, plain Store operations page,
tables wider than a phone screen), and its home page shows only four numbers and a tool directory.

## Goals

1. One visual system across every admin page, using the storefront's Sunset palette, in light and dark.
2. A home page (Store overview) that answers "what needs me now?" at a glance.
3. Accurate numbers that agree with Analytics, with problems in the data surfaced, never hidden.
4. Comfortable on phones.

## Non-goals and anti-goals

- No new packages, models or permission changes; Django admin forms, actions and permissions stay.
- No changes to customer data (e.g. test orders #45/#46 are flagged, not edited).
- Anti-goal: any dashboard figure that disagrees with Analytics, or a label that overstates what a
  number means (e.g. calling placed orders "sales").

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| Restyle the existing Django admin (new theme stylesheet, updated templates, richer index view) | Keeps the custom sidebar/workspace, permissions and tests; moderate effort | **Chosen** (owner handed over the how) |
| Third-party admin theme (Jazzmin/Unfold) | New dependency, conflicts with the custom sidebar and workspace templates | Rejected |
| Separate custom staff dashboard app | Re-implements permissions and forms; largest effort and risk | Rejected |

## Design

### Visual theme (all admin pages)
- New `shop/static/shop/admin/theme.css`, loaded after `workspace.css`, maps Django admin variables to
  the Sunset palette: primary `#C2410C`, accent `#C2255C`, violet `#6741D9`, ink `#182230`,
  page `#FBF8F6`; dark-mode set using the storefront's dark tokens. White text keeps ≥4.5:1 contrast.
- Links not underlined (underline on hover/focus); visible focus rings.
- Fieldset headers become light tinted bars, not dark slabs; cards 16px radius, soft shadows.
- Buttons: rounded, readable; fix the object-tools "ADD …" label colliding with its icon.
- Native checkboxes with `accent-color` (no black squares); boolean icons visible.
- Change lists: row hover, ৳ prices, tables scroll inside their card on narrow screens (no page
  overflow); filter panel collapses under the list on phones.
- Analytics: headings readable; its cards follow the same palette (charts/JS unchanged).
- Store operations: card layout, ৳ amounts with thousands separators.

### Chosen look (owner picked the "mix" mockup, both modes kept)
- **Light mode:** a Sunset gradient hero banner on the overview (eyebrow "GADGETFLOW · STORE OVERVIEW",
  time-of-day greeting in store time, date, quick buttons) holding the four stat cards as frosted glass
  cards with small icons; white content cards below with a 3px gradient left edge and icon chips.
- **Dark mode:** same layout in midnight navy (`#111827` page, `#182033` cards) with brighter gradient
  stops and a soft pink glow on cards; toggled by the existing admin theme button.
- **Sidebar:** an icon per menu item, the current page as a gradient pill, count badges on Products
  (total), Orders (waiting) and Preorders (awaiting review).
- **Header:** gradient "G" mark, bell showing the number of new-activity items linking to the overview's
  activity block.
- Attention rows: coloured icon, label, one-line reason, count, chevron. Discount line block shows a
  mini live strip and "On/Off · showing N of M discounted products · K messages".
- Mockup: `.superpowers/brainstorm/3279-1796055305/content/admin-home-mix.html`.

### Money formatting
- `Product` list shows price as `৳86,500` (and `৳1,450.50` when there are paisa) via a display
  column; ordering by price kept. `Order` list shows total the same way. Edit forms keep plain numbers.

### Store overview (admin home)
Every block appears only when the user may view the underlying model.
1. **Stat cards**: *Today* — orders placed today and their value (cancelled excluded), labelled
   "placed", not "sales"; *Waiting orders* — current pending-fulfilment count (same filter as today);
   *Low stock* — same query as today; *This month* — delivered order value, using exactly the
   Analytics definition (status delivered, by order date, includes shipping, before refunds), plus the
   count of orders placed this month. Dates use the store time zone (Asia/Dhaka).
2. **Needs your attention**: counts with links to filtered lists, shown only when non-zero; "All
   clear" when nothing is flagged. Items: products without a photo; products without a stock number
   (no options, stock blank); products without a cost price; products priced below cost; active offers
   with no end date; non-cancelled orders with a ৳0 total. Links use new list filters
   (Product "Needs attention", Order "Data check", Offer "Has end date").
3. **Latest orders**: five newest with number, customer, ৳ total, status chip, date.
4. **Sales, last 30 days**: daily delivered order value (Analytics definition) as an inline SVG chart
   with the 30-day total; when every day is zero, a plain sentence instead of a flat line.
5. **Best sellers this month**: top 5 by delivered units (Analytics definition); friendly empty state.
6. **Discount line now**: the items currently in the moving strip, whether it is switched on, and a
   link to add a message.
7. **New activity**: preorders awaiting review, unanswered product questions, new support requests,
   payment claims awaiting review, latest reviews.
8. **Quick buttons**: Add product, Add discount message, Analytics, View shop.
9. The existing tool directory and recent actions stay at the bottom, restyled.

## Testing
- Unit tests for each dashboard figure against crafted data (including time-zone day boundaries,
  cancelled exclusion, delivered-only month value matching `analytics.build_report`), attention counts
  and that each link's filter returns exactly the flagged rows, permission gating, ৳ formatting.
- Existing suite (307 tests, incl. admin workspace tests) stays green.
- Browser check of index, lists, change form, Analytics and Store operations on desktop and phone,
  light and dark.

## Left to the builder
Exact spacing, icon glyphs, chart drawing details and copy polish, within the rules above.
