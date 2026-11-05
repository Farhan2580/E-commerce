"""Typed, styled, complete Excel reports from the same analytics calculations."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from tempfile import SpooledTemporaryFile

from django.db.models import Count, F, Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, DoughnutChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from .analytics import bounds, delivered_lines
from .models import Order, RefundRecord, ServiceClaim

MONEY = '"BDT "#,##0.00;[Red]("BDT "#,##0.00)'
COUNT = '#,##0'
PERCENT = '0.0%'
DATE = 'dd mmm yyyy'
DATETIME = 'dd mmm yyyy, hh:mm:ss'
NAVY, ORANGE, PALE = '182230', 'FF7A18', 'FFF0E5'
HEADER_ROW = 7
FIRST_ROW = 8


def local_datetime(value):
    return timezone.localtime(value).replace(tzinfo=None) if value is not None else None


def text_cell(cell, value):
    """Explicit string type prevents labels, SKUs and references becoming formulas."""
    cell.value = ILLEGAL_CHARACTERS_RE.sub('\ufffd', value)
    cell.data_type = 's'


class ExcelReport:
    def __init__(self, report, filters):
        self.book = Workbook()
        self.book.remove(self.book.active)
        self.report = report
        self.filters = filters
        self.generated = timezone.localtime()
        self.book.properties.creator = 'GadgetFlow'
        self.book.properties.title = 'GadgetFlow Store Analytics'
        self.book.properties.description = 'Business reports with explicit scope, complete rows and recorded costs.'
        self.tables = 0

    def heading(self, sheet, title, columns, scope, note):
        last = get_column_letter(max(columns, 3))
        headings = [(1, title, NAVY, 'FFFFFF', 20, 36),
                    (2, f'Generated: {self.generated:%d %b %Y, %H:%M:%S} | Timezone: {timezone.get_current_timezone_name()}', None, '65748B', 10, 25),
                    (3, f'Reporting period: {self.report["start"]:%d %b %Y} to {self.report["end"]:%d %b %Y} (inclusive)', PALE, NAVY, 11, 26),
                    (4, scope, None, 'A84408', 10, 32),
                    (5, note, None, '65748B', 10, 44)]
        for row, value, background, color, size, height in headings:
            sheet.merge_cells(f'A{row}:{last}{row}')
            cell = sheet.cell(row, 1)
            text_cell(cell, value)
            cell.font = Font(name='Calibri', size=size, color=color, bold=row in (1, 3))
            cell.alignment = Alignment(vertical='center', wrap_text=True)
            if background:
                for cells in sheet.iter_rows(min_row=row, max_row=row, max_col=max(columns, 3)):
                    for c in cells:
                        c.fill = PatternFill('solid', fgColor=background)
            sheet.row_dimensions[row].height = height
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.sheet_properties.tabColor = ORANGE
        sheet.page_setup.orientation = 'landscape' if columns > 5 else 'portrait'
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.oddFooter.center.text = 'GadgetFlow | Page &P of &N'
        sheet.oddFooter.right.text = self.generated.strftime('%d %b %Y')
        sheet.print_title_rows = '1:7'

    def sheet(self, name, headers, rows, formats=None, totals=(), note='', product_scope=False, widths=None):
        sheet = self.book.create_sheet(name)
        scope = 'Whole store. Product category/brand filters do not apply.'
        if product_scope:
            scope = f'Product scope: category = {self.filters.get("category") or "All"}; brand = {self.filters.get("brand") or "All"}. Current catalog assignments.'
        self.heading(sheet, f'GadgetFlow | {name}', len(headers), scope, note)
        formats = formats or {}
        for index, label in enumerate(headers, 1):
            cell = sheet.cell(HEADER_ROW, index, label)
            cell.fill = PatternFill('solid', fgColor=NAVY)
            cell.font = Font(name='Calibri', bold=True, color='FFFFFF', size=11)
            cell.alignment = Alignment(vertical='center', wrap_text=True)
            sheet.column_dimensions[get_column_letter(index)].width = (widths or {}).get(index, min(42, max(18, len(label) + 2)))
        sheet.row_dimensions[HEADER_ROW].height = 34
        sums = {col: Decimal('0') for col in totals}
        last_row = HEADER_ROW
        for row_index, row in enumerate(rows, FIRST_ROW):
            # Never silently discard records at Excel's worksheet limit.
            if row_index >= 1048576:
                raise ValueError('This report exceeds Excel worksheet capacity. Choose a shorter date range or a narrower product filter.')
            last_row = row_index
            for col, value in enumerate(row, 1):
                cell = sheet.cell(row_index, col)
                if formats.get(col) == MONEY and isinstance(value, (Decimal, float, int)):
                    value = Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                if isinstance(value, str):
                    text_cell(cell, value)
                else:
                    cell.value = value
                cell.font = Font(name='Calibri', size=11, color=NAVY)
                cell.alignment = Alignment(vertical='top', wrap_text=True)
                cell.number_format = formats.get(col, DATETIME if hasattr(value, 'hour') else DATE if isinstance(value, date) else COUNT if isinstance(value, int) else 'General')
                if col in sums and isinstance(value, (Decimal, int, float)) and not isinstance(value, bool):
                    sums[col] += Decimal(str(value))
            sheet.row_dimensions[row_index].height = 30
        sheet.freeze_panes = 'A8'
        if last_row >= FIRST_ROW:
            self.tables += 1
            table = Table(displayName=f'AnalyticsTable{self.tables}', ref=f'A7:{get_column_letter(len(headers))}{last_row}')
            table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
            sheet.add_table(table)
            if totals:
                total_row = last_row + 1
                sheet.cell(total_row, 1, 'TOTAL')
                for col, value in sums.items():
                    sheet.cell(total_row, col, value).number_format = formats.get(col, COUNT)
                for cell in sheet[total_row][:len(headers)]:
                    cell.font = Font(name='Calibri', bold=True, color=NAVY)
                    cell.fill = PatternFill('solid', fgColor=PALE)
                    cell.border = Border(top=Side(style='thin', color=ORANGE))
                sheet.row_dimensions[total_row].height = 26
        else:
            sheet.cell(FIRST_ROW, 1, 'No matching records for this selection.')
            sheet.cell(FIRST_ROW, 1).font = Font(name='Calibri', italic=True, color='65748B')
        sheet.print_options.horizontalCentered = True
        sheet.print_area = f'A1:{get_column_letter(max(len(headers),3))}{sheet.max_row}'
        return sheet, last_row


def export_excel(report, filters):
    excel = ExcelReport(report, filters)
    r = report
    summary = [(stat['label'], stat['value'], 'BDT' if stat.get('money') else 'Count', stat['note']) for stat in r['summary']]
    summary += [
        ('Previous delivered value', r['previous_revenue'], 'BDT', f'{r["previous_start"]} to {r["previous_end"]}'),
        ('Sales change', r['revenue_change'] / 100 if r['revenue_change'] is not None else None, 'Ratio', 'Blank when previous period has no delivered sales.'),
        ('New buyers', r['new_customers'], 'Count', 'First accepted order falls in this period.'),
        ('Returning buyers', r['returning_customers'], 'Count', 'Has an earlier accepted order.'),
        ('Repeat buyers in period', r['repeat_customers'], 'Count', 'At least two accepted orders in range.'),
        ('Cancellation rate', r['cancelled_rate'] / 100, 'Ratio', 'Cancelled / all orders placed.'),
        ('Return requests opened', r['return_count'], 'Count', 'Submission date; not completed returns.'),
        ('Inventory SKUs', r['stock_total'], 'Count', 'Current snapshot; selected product filters apply.'),
        ('Cost coverage by units', r['profit']['coverage'] / 100, 'Ratio', 'Delivered units with recorded cost / delivered units.'),
    ]
    overview, _ = excel.sheet('Overview', ['Metric', 'Value', 'Unit', 'How to read it'], summary,
        note='Use the sheet tabs for complete records. Financial amounts are BDT. Blank costs mean unknown, never zero.', widths={1:34,2:26,3:16,4:75})
    for row_index, row in enumerate(summary, FIRST_ROW):
        overview.cell(row_index, 2).number_format = MONEY if row[2] == 'BDT' else PERCENT if row[2] == 'Ratio' else COUNT
        if row[2] == 'BDT' and row[1] is not None:
            overview.cell(row_index, 2, Decimal(str(row[1])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    overview.cell(23,1,'OPEN A REPORT')
    for row_index, name in enumerate(['Charts','Daily Sales','Products','Customers','Orders','Order Items','Order Status','Payments','Inventory','Stock Summary','No-sales Products','Coupons','Funnel','Profit Summary','Profit Detail','Refunds','Return Requests','Data Checks','Definitions'],24):
        cell=overview.cell(row_index,1,name)
        cell.hyperlink=f"#'{name}'!A1"
        cell.font=Font(name='Calibri',color='A84408',underline='single')
    overview.print_area='A1:D43'

    daily, daily_end = excel.sheet('Daily Sales', ['Date','Delivered orders','Delivered order value (BDT)'],
        ((date.fromisoformat(x['date']),x['orders'],x['value']) for x in r['daily_rows']),
        formats={1:DATE,2:COUNT,3:MONEY},totals=(2,3),
        note='Currently delivered orders grouped by placement date. Includes shipping; before refunds. Zero-activity dates are included.')
    products, product_end = excel.sheet('Products',['Product ID','Product snapshot name','Delivered units','Net merchandise (BDT)'],
        ((str(x['id']) if x['id'] else '',x['name'],x['units'],x['revenue']) for x in r['product_rows']),
        formats={1:'@',3:COUNT,4:MONEY},totals=(3,4),product_scope=True,
        note='All matching sold products, not just the top 10. Item snapshots; excludes shipping, after allocated coupon discount.',widths={2:48})
    customers, customer_end = excel.sheet('Customers',['Buyer reference','Segment','First accepted order','Accepted orders in range','Delivered value (BDT)','Repeat buyer in range'],
        ((x['name'],x['segment'],local_datetime(x['first_order_at']),x['orders'],x['value'],'Yes' if x['repeat'] else 'No') for x in r['customer_rows']),
        formats={3:DATETIME,4:COUNT,5:MONEY},totals=(4,5),
        note='All matching buyers. Accounts by ID, guests by normalized email with a private reference. Guest/account identities are not merged. Excludes cancelled and awaiting-payment orders.')

    lo, hi = bounds(filters['start'],filters['end'])
    orders = Order.objects.filter(date_ordered__gte=lo,date_ordered__lt=hi).order_by('date_ordered','pk')
    order_rows = orders.annotate(line_count=Count('items'),units=Sum('items__quantity'),
        item_gross=Sum(F('items__price')*F('items__quantity')))
    checks=[]
    delivered_raw_total=Decimal('0')
    missing_lines=0
    mismatch=0
    def order_values():
        nonlocal delivered_raw_total,missing_lines,mismatch
        for order in order_rows.iterator():
            if order.status=='delivered':
                delivered_raw_total+=order.total_price
            if not order.line_count:
                missing_lines+=1
                checks.append(('Order #'+str(order.pk),'Needs review','No order item snapshots. Merchandise/profit reports cannot reconstruct missing items.'))
            if not Decimal('0') <= order.coupon_discount <= (order.item_gross or Decimal('0')):
                checks.append(('Order #'+str(order.pk),'Needs review','Recorded coupon discount is outside 0 to item gross. Allocation is limited to that valid range; recorded order values are preserved.'))
            calculated=(order.item_gross or Decimal('0'))-order.coupon_discount+order.shipping_price
            if calculated!=order.total_price:
                mismatch+=1
                checks.append(('Order #'+str(order.pk),'Needs review',f'Item gross minus coupon plus shipping = {calculated:.2f}; recorded total = {order.total_price:.2f}. Recorded amounts are preserved.'))
            yield (str(order.pk),local_datetime(order.date_ordered),str(order.user_id) if order.user_id else '',
                order.get_status_display(),order.get_payment_method_display(),order.get_payment_status_display(),
                order.line_count,order.units or 0,order.item_gross,order.subtotal,order.shipping_price,
                order.coupon_code,order.coupon_discount,order.savings,order.total_price)
    order_sheet, order_end = excel.sheet('Orders',['Order ID','Placed at','Account ID','Fulfillment','Payment method','Payment status','Item lines','Units','Calculated item gross (BDT)','Recorded subtotal (BDT)','Shipping (BDT)','Coupon code','Coupon discount (BDT)','Recorded savings (BDT)','Order total (BDT)'],
        order_values(),formats={1:'@',2:DATETIME,3:'@',**{i:MONEY for i in (9,10,11,13,14,15)}},totals=(7,8,9,10,11,13,14,15),
        note='All orders placed in range, including cancelled and unpaid orders. These totals are not delivered sales or cash collections. Contact details are not part of this analytics workbook.')
    item_sheet,item_end=excel.sheet('Order Items',['Item ID','Order ID','Product ID','Product snapshot name','Option snapshot','SKU snapshot','Quantity','Unit price (BDT)','Line gross (BDT)','Allocated coupon (BDT)','Net merchandise (BDT)','Unit cost snapshot (BDT)','Line purchase cost (BDT)','Cost status'],
        ((str(x['id']),str(x['order_id']),str(x['product_id']) if x['product_id'] else '',x['product_name'],x['variant_name'],x['sku'],
          x['quantity'],x['price'],x['gross'],x['discount'],x['net'],x['cost_price'],x['cost'],'Recorded' if x['cost_price'] is not None else 'Unknown') for x in delivered_lines(orders)),
        formats={1:'@',2:'@',3:'@',6:'@',**{i:MONEY for i in range(8,14)}},totals=(7,9,10,11,13),
        note='All order statuses. Coupon allocation uses exact cent rounding shared with the dashboard. Unknown costs stay blank. This sheet is not the delivered-profit report.', widths={4:44,5:32})
    status,status_end=excel.sheet('Order Status',['Fulfillment status','Orders'],((x['label'],x['count']) for x in r['status_rows']),totals=(2,),note='Current status of orders placed in the range.')
    excel.sheet('Payments',['Payment method','Recorded payment status','Orders'],((x['payment_method'],x['payment_status'],x['count']) for x in r['payments']),totals=(3,),note='Order counts by recorded payment status. This is not a payment-provider settlement report.')
    stock,stock_end=excel.sheet('Stock Summary',['Stock status','SKUs'],((x['label'],x['count']) for x in r['stock_summary']),totals=(2,),product_scope=True,note='Current snapshot, independent of reporting dates. Parent stock is ignored when options exist.')
    state_names={'out':'Out of stock','low':'Low stock','healthy':'Healthy','untracked':'Untracked'}
    inventory,inventory_end=excel.sheet('Inventory',['Product ID','Product','Variant ID','Option','SKU','Category','Brand','Stock quantity','Stock status','Low-stock threshold','Current unit price (BDT)','Current unit cost (BDT)','Cost status'],
        ((str(x['product_id']),x['name'],str(x['variant_id']) if x['variant_id'] else '',x['option'],x['sku'],x['category'],x['brand'],
          x['stock'],state_names[x['state']],x['threshold'],x['price'],x['cost_price'],'Unknown' if x['cost_price'] is None else 'Recorded') for x in r['inventory_rows']),
        formats={1:'@',3:'@',5:'@',11:MONEY,12:MONEY},totals=(8,),product_scope=True,
        note='Every matching SKU, including healthy stock; no 50-row cap. Blank stock is untracked. Quantity total sums tracked SKUs only. Current costs do not rewrite order snapshots.', widths={2:40,4:32})
    excel.sheet('No-sales Products',['Product ID','Product'],((str(x['id']),x['name']) for x in r['slow_products']),formats={1:'@'},product_scope=True,
        note='All current matching products without delivered sales in this period, including potentially new products. No top-20 cap.',widths={2:60})
    coupons,coupon_end=excel.sheet('Coupons',['Coupon code','Accepted uses','Discount (BDT)','Order value (BDT)'],
        ((x['coupon_code'],x['uses'],x['discount'],x['order_value']) for x in r['coupon_rows']),formats={1:'@',3:MONEY,4:MONEY},totals=(2,3,4),note='Accepted orders: excludes cancelled and awaiting payment; includes orders in progress. Order value includes shipping.')
    funnel,funnel_end=excel.sheet('Funnel',['Stage','Sequential sessions','Share of product viewers'],
        ((x['label'],x['count'],x['percent']/100) for x in r['funnel_rows']),formats={3:PERCENT},
        note='Same-session ordered steps inside this date range. Stages overlap, so they must not be summed. Placed orders do not mean paid orders.')
    p=r['profit']
    profit,profit_end=excel.sheet('Profit Summary',['Metric','Value','Unit','Meaning'],[
        ('Known-cost merchandise',p['known_revenue'],'BDT','After allocated coupon discounts.'),
        ('Recorded purchase costs',p['costs'],'BDT','Historical unit costs multiplied by quantities.'),
        ('Known-cost gross margin',p['margin'] if p['available'] else None,'BDT','Blank if no costed units; not net profit.'),
        ('Known-cost units',p['known_units'],'Count','Zero cost counts as known.'),
        ('Unknown-cost units',p['unknown_units'],'Count','Not included in margin.'),
        ('Excluded merchandise',p['unknown_revenue'],'BDT','Delivered merchandise with unknown cost.'),
        ('Cost coverage',p['coverage']/100,'Ratio','By delivered units, not revenue.')],
        note='Delivered items only. Gross margin excludes refunds, shipping income/cost, tax, fees and operating expenses.',widths={1:34,2:26,3:16,4:65})
    for row_index in (8,9,10,13):
        profit.cell(row_index,2).number_format=MONEY
    profit.cell(14,2).number_format=PERCENT
    excel.sheet('Profit Detail',['Item ID','Order ID','Product snapshot','Option snapshot','SKU','Delivered units','Line gross (BDT)','Allocated coupon (BDT)','Net merchandise (BDT)','Unit cost (BDT)','Line cost (BDT)','Gross margin (BDT)','Cost status'],
        ((str(x['id']),str(x['order_id']),x['product_name'],x['variant_name'],x['sku'],x['quantity'],x['gross'],x['discount'],x['net'],x['cost_price'],x['cost'],x['margin'],'Recorded' if x['cost_price'] is not None else 'Unknown') for x in r['profit_lines']),
        formats={1:'@',2:'@',5:'@',**{i:MONEY for i in range(7,13)}},totals=(6,7,8,9,11,12),
        note='Delivered lines only, whole store. Unknown line cost and margin remain blank. Margin total includes known-cost rows only.',widths={3:44,4:32})
    refund_qs=RefundRecord.objects.filter(created_at__gte=lo,created_at__lt=hi).order_by('created_at','pk')
    excel.sheet('Refunds',['Refund ID','Order ID','Recorded at','Amount (BDT)','Completed refund reference'],
        ((str(x.pk),str(x.order_id),local_datetime(x.created_at),x.amount,x.reference) for x in refund_qs.iterator()),
        formats={1:'@',2:'@',3:DATETIME,4:MONEY,5:'@'},totals=(4,),note='Completed refund records by recorded date. May refer to orders placed before this period.',widths={5:48})
    claims=ServiceClaim.objects.filter(created_at__gte=lo,created_at__lt=hi,kind='return').order_by('created_at','pk')
    excel.sheet('Return Requests',['Request ID','Order ID','Item ID','Submitted at','Current status','Updated at'],
        ((str(x.pk),str(x.order_id),str(x.item_id),local_datetime(x.created_at),x.get_status_display(),local_datetime(x.updated_at)) for x in claims.iterator()),
        formats={1:'@',2:'@',3:'@',4:DATETIME,6:DATETIME},note='Return requests opened in range. A request is not proof of a completed return or refund.')

    checks[:0]=[
        ('Delivered value reconciliation','OK' if delivered_raw_total==r['summary'][0]['value'] else 'Needs review',f'Orders sheet delivered rows: {delivered_raw_total:.2f}; Overview: {r["summary"][0]["value"]:.2f}.'),
        ('Daily sales reconciliation','OK' if sum(x['value'] for x in r['daily_rows'])==delivered_raw_total else 'Needs review','Daily Sales total must equal delivered order value.'),
        ('Missing order item snapshots','Needs review' if missing_lines else 'OK',f'{missing_lines} orders have no item snapshots.'),
        ('Order total reconciliation','Needs review' if mismatch else 'OK',f'{mismatch} orders differ from item gross - coupon + shipping.'),
        ('Historical purchase costs','Partial data' if p['unknown_units'] else 'OK',f'{p["unknown_units"]} delivered units have unknown cost; these are excluded from gross margin.'),
        ('Inventory export coverage','OK' if len(r['inventory_rows'])==r['stock_total'] else 'Needs review',f'{len(r["inventory_rows"])} rows exported; {r["stock_total"]} matching SKUs.'),
        ('Untracked stock','Information',f'{sum(x["stock"] is None for x in r["inventory_rows"])} SKUs have blank stock, not zero.'),
    ]
    excel.sheet('Data Checks',['Check / record','Result','Explanation'],checks,note='Source inconsistencies are disclosed, never silently corrected or filled with invented values.',widths={1:38,2:22,3:100})
    definitions=[
        ('Date range','Inclusive dates in the configured store timezone; order cohorts use placement date. Inventory uses the current snapshot.'),
        ('Product filters','Category and brand affect Products, Inventory, Stock Summary and No-sales Products only. All other sheets cover the whole store.'),
        ('Delivered value','Current delivered order total, including shipping and before refunds. Not a cash-collection or settlement report. Status updates can change historical totals.'),
        ('Order and item totals','Orders and Order Items include every status. Do not compare their whole-sheet totals to delivered-only sales without filtering fulfillment.'),
        ('Discount allocation','Coupons are allocated proportionally with cumulative half-up cent rounding in item-ID order. Allocated cents sum exactly to the order coupon discount for valid orders.'),
        ('Profit','Known-cost delivered merchandise minus recorded item costs. Excludes refunds, shipping, fees, tax and operating costs. Not net profit.'),
        ('Missing costs','Blank cost/margin means unknown; a numeric zero is a known zero. Historical orders are not backfilled with current product costs.'),
        ('Customers','Accepted orders exclude cancelled and awaiting-payment orders. Accounts group by account ID; guests by normalized email using private buyer references. No contact details are exported.'),
        ('Refunds and returns','Refunds use recorded date; return requests use submission date. They may relate to orders outside this period. A return request is not a completed return.'),
        ('Funnel','Sessions must complete product view, bag addition, checkout and placed order in sequence within the period. Stages overlap: do not total them. Staff and privacy opt-out requests are excluded.'),
        ('Tracking starts',timezone.localtime(r['first_event']).isoformat() if r['first_event'] else 'No tracked sessions yet; no historical visits were invented.'),
        ('Complete exports','All matching data rows are exported; dashboard top-10/top-20/top-50 display limits do not apply. Excel capacity errors require a smaller filter rather than silent truncation.'),
        ('Safe text','Labels, SKUs and references are explicit text, including those starting with =, +, - or @. XML-invalid control characters are replaced with a visible replacement character.'),
        ('Totals','Totals are stored numeric values, not unevaluated spreadsheet formulas. Financial amounts are BDT; percentages are numeric ratios. Units, rates and unit prices are not summed.'),
    ]
    excel.sheet('Definitions',['Topic','Definition'],definitions,note='Read these definitions before interpreting or sharing this report.',widths={1:30,2:110})
    charts=excel.book.create_sheet('Charts',1)
    excel.heading(charts,'GadgetFlow | Visual dashboard',20,'Same reporting period and scope as the data sheets.','Charts link to workbook data; source tables and all matching rows remain in the report tabs.')
    for col in range(1,21):
        charts.column_dimensions[get_column_letter(col)].width=10
    def attach(kind,title,source,label_col,value_col,end,anchor,maximum=None):
        if end<FIRST_ROW:
            charts[anchor]='No matching records: '+title
            return
        obj=LineChart() if kind=='line' else DoughnutChart() if kind=='donut' else BarChart()
        obj.title=title
        obj.style=10
        obj.width=17
        obj.height=7.4
        limit=min(end,FIRST_ROW+maximum-1) if maximum else end
        obj.add_data(Reference(source,min_col=value_col,min_row=HEADER_ROW,max_row=limit),titles_from_data=True)
        obj.set_categories(Reference(source,min_col=label_col,min_row=FIRST_ROW,max_row=limit))
        if kind!='donut':
            obj.legend=None
            obj.y_axis.title='BDT' if 'BDT' in title else 'Count'
        else:
            obj.holeSize=65
        charts.add_chart(obj,anchor)
    attach('line','Delivered value (BDT)',daily,1,3,daily_end,'A7')
    attach('bar','Top 10 products by units',products,2,3,product_end,'K7',10)
    attach('donut','Order status',status,1,2,status_end,'A23')
    buyer_chart, buyer_end=excel.sheet('Buyer Summary',['Buyer segment','Buyers'],[('New',r['new_customers']),('Returning',r['returning_customers'])],totals=(2,),note='Customer segments use first accepted order date. Full buyer rows are in Customers.')
    attach('donut','New vs returning buyers',buyer_chart,1,2,buyer_end,'K23')
    attach('donut','Current stock health',stock,1,2,stock_end,'A39')
    attach('bar','Top 10 coupons by uses',coupons,1,2,coupon_end,'K39',10)
    attach('bar','Sequential shopping funnel',funnel,1,2,funnel_end,'A55')
    attach('bar','Known-cost margin (BDT)',profit,1,2,10 if p['available'] else 9,'K55')
    charts.freeze_panes='A7'
    charts.print_area='A1:T71'
    output=SpooledTemporaryFile(max_size=8*1024*1024,mode='w+b')
    try:
        excel.book.save(output)
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise
