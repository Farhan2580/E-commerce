"""Staff analytics from order snapshots. No forecast or historical cost backfill."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.db.models import (Case, CharField, Count, F, Min, Q, Sum, Value, When)
from django.db.models.functions import Cast, Concat, Lower, Trim, TruncDate
from django.utils import timezone
from django.utils.crypto import salted_hmac
from .models import (AnalyticsEvent, Brand, Category, Order, OrderItem, Product,
                     ProductVariant, RefundRecord, ServiceClaim)

ZERO = Decimal('0')
CENT = Decimal('0.01')


class AnalyticsFilters(forms.Form):
    period = forms.ChoiceField(choices=[('7', 'Last 7 days'), ('30', 'Last 30 days'),
        ('90', 'Last 90 days'), ('custom', 'Custom dates')], required=False)
    start = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    category = forms.ModelChoiceField(Category.objects.all(), required=False, empty_label='All categories')
    brand = forms.ModelChoiceField(Brand.objects.all(), required=False, empty_label='All brands')

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        if data.get('period') == 'custom':
            start, end = data.get('start'), data.get('end')
            if not start or not end:
                raise forms.ValidationError('Choose both start and end dates for a custom range.')
        else:
            end = today
            start = end - timedelta(days=int(data.get('period') or 30) - 1)
        if end < start:
            raise forms.ValidationError('End date must be on or after start date.')
        if (end - start).days > 365:
            raise forms.ValidationError('Choose a range of up to 366 days.')
        if end > today:
            raise forms.ValidationError('End date cannot be in the future.')
        data.update(start=start, end=end)
        return data


def bounds(start, end):
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(start, time.min), tz),
            timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz))


def money_sum(qs, field):
    return qs.aggregate(total=Sum(field))['total'] or ZERO


def chart(title, kind, labels, values, unit='count', **kwargs):
    return {'title': title, 'type': kind, 'labels': labels,
            'values': [float(value) for value in values], 'unit': unit, **kwargs}


def delivered_lines(orders):
    """Allocate coupon pennies cumulatively, so every order reconciles exactly."""
    lines = OrderItem.objects.filter(order__in=orders)
    totals = dict(lines.order_by().values('order_id').annotate(
        gross=Sum(F('price') * F('quantity'))).values_list('order_id', 'gross'))
    previous_order, cumulative, allocated = None, ZERO, ZERO
    fields = ('id', 'order_id', 'product_id', 'product_name', 'variant_name', 'sku',
              'price', 'quantity', 'cost_price', 'order__coupon_discount')
    for row in lines.order_by('order_id', 'pk').values(*fields).iterator():
        if row['order_id'] != previous_order:
            previous_order, cumulative, allocated = row['order_id'], ZERO, ZERO
        gross = (row['price'] * row['quantity']).quantize(CENT)
        cumulative += gross
        total = totals.get(row['order_id']) or ZERO
        discount = max(ZERO, min(row['order__coupon_discount'], total))
        target = (discount * cumulative / total).quantize(CENT, rounding=ROUND_HALF_UP) if total else ZERO
        line_discount, allocated = target - allocated, target
        net = gross - line_discount
        cost = row['cost_price'] * row['quantity'] if row['cost_price'] is not None else None
        yield {**row, 'gross': gross, 'discount': line_discount, 'net': net,
               'cost': cost, 'margin': net - cost if cost is not None else None}


def journey_counts(lo, hi):
    """Shopping journey: visitors reaching each stage in order (view → bag → checkout → order) within
    [lo, hi), counted per visitor, not unrelated totals. Shared by Analytics and the Store overview."""
    events = AnalyticsEvent.objects.filter(created_at__gte=lo, created_at__lt=hi).order_by('created_at', 'pk')
    stages = ['product_view', 'cart_add', 'checkout', 'order']
    visitors, counts = {}, [0, 0, 0, 0]
    for visitor, kind in events.values_list('visitor', 'kind').iterator():
        stage = visitors.get(visitor, 0)
        if stage < len(stages) and kind == stages[stage]:
            counts[stage] += 1
            visitors[visitor] = stage + 1
    return counts


def build_report(filters, complete=False):
    start, end = filters['start'], filters['end']
    lo, hi = bounds(start, end)
    days = (end - start).days + 1
    previous_lo = lo - timedelta(days=days)
    orders = Order.objects.filter(date_ordered__gte=lo, date_ordered__lt=hi)
    delivered = orders.filter(status='delivered')
    previous = Order.objects.filter(date_ordered__gte=previous_lo, date_ordered__lt=lo, status='delivered')
    revenue = money_sum(delivered, 'total_price')
    previous_revenue = money_sum(previous, 'total_price')
    delivered_count, order_count = delivered.count(), orders.count()
    refunds = money_sum(RefundRecord.objects.filter(created_at__gte=lo, created_at__lt=hi), 'amount')
    change = ((revenue - previous_revenue) / previous_revenue * 100) if previous_revenue else None
    summary = [
        {'label': 'Delivered order value', 'value': revenue, 'money': True, 'note': 'Includes shipping; before refunds', 'accent': 'orange'},
        {'label': 'Orders placed', 'value': order_count, 'note': f'{delivered_count} currently delivered', 'accent': 'blue'},
        {'label': 'Average delivered order', 'value': revenue / delivered_count if delivered_count else ZERO, 'money': True, 'note': 'Delivered value ÷ delivered orders', 'accent': 'green'},
        {'label': 'Completed refunds', 'value': refunds, 'money': True, 'note': 'Refunds recorded in this period', 'accent': 'purple'},
    ]
    daily = {r['day']: r for r in delivered.order_by().annotate(day=TruncDate('date_ordered'))
             .values('day').annotate(value=Sum('total_price'), orders=Count('pk'))}
    dates = [start + timedelta(days=n) for n in range(days)]
    daily_rows = [{'date': day.isoformat(), 'value': daily.get(day, {}).get('value', ZERO),
                   'orders': daily.get(day, {}).get('orders', 0)} for day in dates]
    sales_chart = chart('Delivered order value', 'line', [d.strftime('%d %b') for d in dates],
                        [r['value'] for r in daily_rows], 'BDT')
    status_counts = dict(orders.values_list('status').order_by().annotate(n=Count('pk')))
    status_rows = [{'label': label, 'count': status_counts.get(code, 0), 'code': code}
                   for code, label in Order.STATUS_CHOICES]
    order_chart = chart('Order status', 'donut', [r['label'] for r in status_rows], [r['count'] for r in status_rows])
    cancelled = status_counts.get('cancelled', 0)
    return_count = ServiceClaim.objects.filter(created_at__gte=lo, created_at__lt=hi, kind='return').count()
    payments = list(orders.order_by().values('payment_method', 'payment_status').annotate(count=Count('pk')).order_by('-count'))

    # Product filters intentionally apply only to product and stock reports.
    products = Product.objects.all()
    for key in ('category', 'brand'):
        if filters.get(key):
            products = products.filter(**{key: filters[key]})
    scoped_ids = products.values('pk')
    product_data = {}
    profit_lines = []
    known_revenue, costs, unknown_revenue, known_units, unknown_units = ZERO, ZERO, ZERO, 0, 0
    # Stream snapshots so current catalog price/cost never rewrites historical profit.
    for row in delivered_lines(delivered):
        net = row['net']
        if complete:
            profit_lines.append(row)
        if row['cost_price'] is None:
            unknown_units += row['quantity']
            unknown_revenue += net
        else:
            known_units += row['quantity']
            known_revenue += net
            costs += row['cost_price'] * row['quantity']
        # Preserve deleted product snapshots as their own historical names.
        key = row['product_id'] or ('deleted', row['product_name'])
        item = product_data.setdefault(key, {'id': row['product_id'], 'name': row['product_name'] or 'Unnamed historical item', 'units': 0, 'revenue': ZERO})
        item['units'] += row['quantity']
        item['revenue'] += net
    allowed_ids = set(products.values_list('pk', flat=True))
    scoped = bool(filters.get('category') or filters.get('brand'))
    product_rows = sorted((r for r in product_data.values() if not scoped or r['id'] in allowed_ids), key=lambda r: (-r['units'], r['name']))
    top_products = product_rows[:10]
    product_chart = chart('Best-selling products', 'bar', [r['name'] for r in top_products], [r['units'] for r in top_products])
    sold_ids = set(OrderItem.objects.filter(order__in=delivered, product_id__in=scoped_ids).values_list('product_id', flat=True))
    slow_query = products.exclude(pk__in=sold_ids).order_by('name').values('id', 'name')
    slow_products = list(slow_query if complete else slow_query[:20])

    # Each option is a stock keeping unit. Parent stock is ignored when options exist.
    stock_counts = defaultdict(int)
    stock_rows = []
    inventory_rows = []
    inventory = products.select_related('category', 'brand').prefetch_related('variants').order_by('name')
    sku_count = 0
    for product in inventory.iterator(chunk_size=500):
        for item in list(product.variants.all()) or [product]:
            sku_count += 1
            stock = item.stock
            state = 'untracked' if stock is None else ('out' if stock == 0 else ('low' if stock <= product.low_stock_threshold else 'healthy'))
            stock_counts[state] += 1
            if complete:
                inventory_rows.append({'product_id': product.pk, 'name': product.name,
                    'variant_id': item.pk if isinstance(item, ProductVariant) else None,
                    'option': item.name if isinstance(item, ProductVariant) else 'Base product',
                    'sku': item.sku if isinstance(item, ProductVariant) else '',
                    'category': product.category.name, 'brand': product.brand.name if product.brand_id else '',
                    'stock': stock, 'state': state, 'threshold': product.low_stock_threshold,
                    'price': item.price, 'cost_price': item.cost_price})
            if state != 'healthy':
                stock_rows.append({'product_id': product.pk, 'name': product.name,
                    'option': item.name if isinstance(item, ProductVariant) else 'Base product',
                    'stock': stock, 'state': state, 'threshold': product.low_stock_threshold})
    stock_rows.sort(key=lambda r: ({'out': 0, 'low': 1, 'untracked': 2}[r['state']], r['name']))
    stock_labels = [('healthy', 'Healthy'), ('low', 'Low stock'), ('out', 'Out of stock'), ('untracked', 'Untracked')]
    stock_chart = chart('Inventory health', 'donut', [r[1] for r in stock_labels], [stock_counts[r[0]] for r in stock_labels])
    stock_summary = [{'label': label, 'count': stock_counts[key]} for key, label in stock_labels]

    # Account identity is stable; guest buyers are grouped by normalized email.
    identity = Case(When(user_id__isnull=False, then=Concat(Value('user:'), Cast('user_id', CharField()))),
        When(email='', then=Concat(Value('unknown:'), Cast('pk', CharField()))),
        default=Concat(Value('guest:'), Lower(Trim('email'))), output_field=CharField())
    accepted = Order.objects.exclude(status__in=['cancelled', 'awaiting_payment'])
    period_q = Q(date_ordered__gte=lo, date_ordered__lt=hi)
    customer_groups = accepted.annotate(identity=identity).values('identity').annotate(
        first=Min('date_ordered'), count=Count('pk', filter=period_q),
        value=Sum('total_price', filter=period_q & Q(status='delivered'))).filter(count__gt=0)
    new_customers = returning_customers = repeat_customers = 0
    customer_rows = []
    for row in customer_groups.iterator():
        if row['first'] >= lo:
            new_customers += 1
        else:
            returning_customers += 1
        repeat_customers += row['count'] > 1
        label = ('Account #' + row['identity'].split(':')[1] if row['identity'].startswith('user:')
                 else 'Guest #' + salted_hmac('analytics-buyer', row['identity']).hexdigest()[:6].upper())
        customer_rows.append({'name': label, 'orders': row['count'], 'value': row['value'] or ZERO,
            'first_order_at': row['first'], 'segment': 'New' if row['first'] >= lo else 'Returning',
            'repeat': row['count'] > 1})
    customer_rows.sort(key=lambda r: (-r['value'], -r['orders']))
    customer_chart = chart('New and returning buyers', 'donut', ['New buyers', 'Returning buyers'], [new_customers, returning_customers])

    coupon_rows = list(orders.exclude(status__in=['cancelled', 'awaiting_payment']).exclude(coupon_code='').order_by()
        .values('coupon_code').annotate(uses=Count('pk'), discount=Sum('coupon_discount'),
            order_value=Sum('total_price')).order_by('-uses', 'coupon_code'))
    coupon_chart = chart('Coupon usage', 'bar', [r['coupon_code'] for r in coupon_rows[:10]], [r['uses'] for r in coupon_rows[:10]])

    funnel_counts = journey_counts(lo, hi)
    funnel_labels = [label for _, label in AnalyticsEvent.KINDS]
    funnel_rows = [{'label': label, 'count': n,
        'percent': round(n / funnel_counts[0] * 100, 1) if funnel_counts[0] else 0}
        for label, n in zip(funnel_labels, funnel_counts)]
    funnel_chart = chart('Shopping journey', 'bar', funnel_labels, funnel_counts)
    first_event = AnalyticsEvent.objects.order_by('created_at').values_list('created_at', flat=True).first()
    profit = {'known_revenue': known_revenue, 'costs': costs, 'margin': known_revenue - costs,
              'unknown_revenue': unknown_revenue, 'known_units': known_units, 'unknown_units': unknown_units,
              'coverage': round(known_units / (known_units + unknown_units) * 100, 1) if known_units + unknown_units else 0,
              'available': known_units > 0}
    profit_chart = chart('Costed merchandise only', 'bar', ['Net merchandise value', 'Purchase cost', 'Gross margin'],
        [known_revenue, costs, known_revenue - costs], 'BDT')
    return dict(start=start, end=end, previous_start=(start - timedelta(days=days)), previous_end=(start - timedelta(days=1)),
        summary=summary, revenue_change=change, previous_revenue=previous_revenue,
        sales_chart=sales_chart, daily_rows=daily_rows, order_chart=order_chart, status_rows=status_rows,
        cancelled_rate=round(cancelled / order_count * 100, 1) if order_count else 0, return_count=return_count, payments=payments,
        product_chart=product_chart, product_rows=product_rows, top_products=top_products, slow_products=slow_products,
        stock_chart=stock_chart, stock_summary=stock_summary, stock_rows=stock_rows if complete else stock_rows[:50],
        inventory_rows=inventory_rows, stock_total=sku_count, stock_attention=len(stock_rows),
        customer_chart=customer_chart, customer_rows=customer_rows if complete else customer_rows[:10], customer_total=new_customers + returning_customers,
        repeat_customers=repeat_customers, new_customers=new_customers, returning_customers=returning_customers,
        coupon_chart=coupon_chart, coupon_rows=coupon_rows, funnel_chart=funnel_chart, funnel_rows=funnel_rows,
        first_event=first_event, profit=profit, profit_lines=profit_lines, profit_chart=profit_chart, product_scoped=scoped)
