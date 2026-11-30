import csv
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse
from django.db import connection, transaction
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.http import require_GET
from django.utils import timezone
from .analytics import AnalyticsFilters, build_report


def csv_value(value):
    if not isinstance(value, str):
        return value
    text = str(value)
    # Spreadsheet exports must not turn catalog/coupon labels into formulas.
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text


@require_GET
def analytics_dashboard(request, admin_site):
    if not request.user.has_perm('shop.view_store_analytics'):
        raise PermissionDenied
    data = request.GET.copy()
    if not data.get('period'):
        data['period'] = '30'
    form = AnalyticsFilters(data)
    if not form.is_valid():
        return TemplateResponse(request, 'admin/shop/analytics.html', {
            **admin_site.each_context(request), 'title': 'Analytics', 'filter_form': form,
            'analytics_error': True}, status=400)
    export_format = request.GET.get('export', '')
    if export_format not in ('', 'csv', 'xlsx'):
        return HttpResponse('Choose Excel (.xlsx) or CSV export.', status=400, content_type='text/plain')
    # Keep data used by the workbook consistent while orders may be changing.
    already_atomic = connection.in_atomic_block
    with transaction.atomic():
        if export_format and connection.vendor == 'postgresql' and not already_atomic:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        report = build_report(form.cleaned_data, complete=bool(export_format))
        if export_format == 'xlsx':
            from .analytics_excel import export_excel
            try:
                workbook = export_excel(report, form.cleaned_data)
            except ValueError as error:
                return HttpResponse(str(error), status=400, content_type='text/plain')
            return FileResponse(workbook,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                as_attachment=True, filename=f'gadgetflow-analytics-{report["start"]}-{report["end"]}.xlsx')
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="gadgetflow-analytics-{report["start"]}-{report["end"]}.csv"'
        response.write('\ufeff')
        writer = csv.writer(response)
        def row(*values):
            writer.writerow([csv_value(v) for v in values])
        row('GadgetFlow Analytics', report['start'], report['end'])
        row('Scope', 'Sales/orders/customers/profit: all store; product/inventory: selected category/brand')
        row('Sales definition', 'Currently delivered orders grouped by placement date; includes shipping; before refunds')
        for stat in report['summary']:
            row(stat['label'], stat['value'])
        row('Date', 'Delivered order value BDT', 'Delivered orders')
        for r in report['daily_rows']:
            row(r['date'], r['value'], r['orders'])
        row('Product', 'Delivered units', 'Merchandise BDT after allocated coupon discount')
        for r in report['product_rows']:
            row(r['name'], r['units'], round(r['revenue'], 2))
        row('Order status', 'Count')
        for r in report['status_rows']:
            row(r['label'], r['count'])
        row('Buyers', 'Count')
        row('New buyers', report['new_customers'])
        row('Returning buyers', report['returning_customers'])
        row('Repeat buyers within range', report['repeat_customers'])
        row('Top buyer', 'Accepted orders in period', 'Delivered order value BDT')
        for r in report['customer_rows']:
            row(r['name'], r['orders'], r['value'])
        row('Current stock health', 'SKUs')
        for r in report['stock_summary']:
            row(r['label'], r['count'])
        row('Inventory attention (current snapshot; all matching attention rows)', 'Option', 'Quantity', 'State')
        for r in report['stock_rows']:
            row(r['name'], r['option'], r['stock'] if r['stock'] is not None else 'Untracked', r['state'])
        row('Coupon', 'Uses', 'Discount BDT', 'Order value BDT')
        for r in report['coupon_rows']:
            row(r['coupon_code'], r['uses'], r['discount'], r['order_value'])
        row('Sequential session funnel', 'Count', 'Percent of product viewers')
        for r in report['funnel_rows']:
            row(r['label'], r['count'], r['percent'])
        row('Gross margin estimate BDT (known costs only; before refunds, shipping and operating costs)', round(report['profit']['margin'], 2) if report['profit']['available'] else 'Unknown')
        row('Cost coverage percent by units', report['profit']['coverage'])
        row('Known-cost merchandise BDT', round(report['profit']['known_revenue'], 2))
        row('Recorded purchase costs BDT', report['profit']['costs'])
        row('Units missing purchase cost', report['profit']['unknown_units'])
        row('Merchandise excluded for unknown costs BDT', round(report['profit']['unknown_revenue'], 2))
        return response
    export = data.copy()
    export['export'] = 'xlsx'
    export_url = reverse('admin:analytics') + '?' + export.urlencode()
    export['export'] = 'csv'
    return TemplateResponse(request, 'admin/shop/analytics.html', {
        **admin_site.each_context(request), **report, 'title': 'Analytics',
        'TIME_ZONE': timezone.get_current_timezone_name(),
        'filter_form': form, 'export_url': export_url,
        'csv_export_url': reverse('admin:analytics') + '?' + export.urlencode()})
