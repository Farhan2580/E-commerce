"""Figures for the admin Store overview. Definitions match Analytics: days and months use the store
time zone, and "delivered" value is the sum of delivered orders' totals by order date (shipping
included, refunds not subtracted). Each block is returned only to users who may view its model."""
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from .admin_helpers import attention_querysets, taka
from .admin_site import can_view
from .analytics import bounds

PENDING = ['received', 'confirmed', 'processing', 'packed']

# key: (model whose view permission is needed, singular label, plural label, reason, list URL, query)
ATTENTION = (
    ('no_photo', 'product', 'product has no photo', 'products have no photo', 'Shown in the shop with “Photo coming soon”', 'admin:shop_product_changelist', '?attention=no_photo'),
    ('no_stock', 'product', 'product has no stock number', 'products have no stock number', 'The shop shows “Availability confirmed with order”', 'admin:shop_product_changelist', '?attention=no_stock'),
    ('no_cost', 'product', 'product has no cost price', 'products have no cost price', 'Needed to work out profit in Analytics', 'admin:shop_product_changelist', '?attention=no_cost'),
    ('below_cost', 'product', 'product is priced below cost', 'products are priced below cost', 'Each sale loses money', 'admin:shop_product_changelist', '?attention=below_cost'),
    ('open_offers', 'offer', 'active offer has no end date', 'active offers have no end date', 'Check it is still running', 'admin:shop_offer_changelist', '?end_date=none'),
    ('zero_orders', 'order', 'order has a ৳0 total', 'orders have a ৳0 total', 'Check its items and amounts', 'admin:shop_order_changelist', '?check=zero_total'),
)


def plural(count, word):
    return f'{count} {word}' + ('' if count == 1 else 's')


def _orders_between(start, end):
    from .models import Order
    lo, hi = bounds(start, end)
    return Order.objects.filter(date_ordered__gte=lo, date_ordered__lt=hi)


def _order_list_url(start, end, **filters):
    """Order list showing exactly the orders a card counts: same store-time dates and statuses."""
    lo, hi = bounds(start, end)
    return reverse('admin:shop_order_changelist') + '?' + urlencode({**filters, 'date_ordered__gte': str(lo), 'date_ordered__lt': str(hi)})


def stat_cards(user, today):
    from .models import Order, Product
    cards = []
    if can_view(user, 'order'):
        placed = _orders_between(today, today).exclude(status='cancelled')
        total = placed.aggregate(total=Sum('total_price'))['total'] or Decimal('0')
        cards.append({'label': 'Today', 'icon': 'bag', 'value': plural(placed.count(), 'order'),
                      'note': f'{taka(total)} placed · cancelled not counted',
                      'url': _order_list_url(today, today, status__in=','.join(code for code, _ in Order.STATUS_CHOICES if code != 'cancelled')),
                      'attention': False})
        waiting = Order.objects.filter(status__in=PENDING).count()
        cards.append({'label': 'Waiting orders', 'icon': 'box', 'value': str(waiting), 'note': 'Received, not yet shipped',
                      'url': reverse('admin:shop_order_changelist') + '?fulfillment=pending', 'attention': waiting > 0})
    if can_view(user, 'product'):
        low = Product.objects.filter(Q(variants__isnull=True, stock__lte=F('low_stock_threshold')) |
                                     Q(variants__stock__lte=F('low_stock_threshold'))).distinct().count()
        cards.append({'label': 'Low stock', 'icon': 'alert', 'value': str(low), 'note': 'At or below their alert level',
                      'url': reverse('admin:shop_product_changelist') + '?inventory=low', 'attention': low > 0})
    if can_view(user, 'order'):
        month = _orders_between(today.replace(day=1), today)
        delivered = month.filter(status='delivered').aggregate(total=Sum('total_price'))['total'] or Decimal('0')
        url = reverse('admin:analytics') if user.has_perm('shop.view_store_analytics') else \
            _order_list_url(today.replace(day=1), today, status__exact='delivered')
        cards.append({'label': 'This month', 'icon': 'spark', 'value': taka(delivered),
                      'note': f'Delivered · {plural(month.count(), "order")} placed this month', 'url': url, 'attention': False})
    return cards


def attention_items(user):
    querysets = attention_querysets()
    items = []
    for key, model, singular, many, reason, url_name, query in ATTENTION:
        if not can_view(user, model):
            continue
        count = querysets[key].count()
        if count:
            items.append({'key': key, 'count': count, 'label': singular if count == 1 else many,
                          'reason': reason, 'url': reverse(url_name) + query})
    return items


# One-click fulfilment steps. Packed → shipped opens the order so courier details can be added.
NEXT_STEP = {'received': ('confirmed', 'Confirm'), 'confirmed': ('processing', 'Start processing'),
             'processing': ('packed', 'Mark packed'), 'shipped': ('delivered', 'Mark delivered')}
STEP_CODES = ('awaiting_payment', 'received', 'confirmed', 'processing', 'packed', 'shipped')


def order_steps():
    from .models import Order
    labels = dict(Order.STATUS_CHOICES)
    counts = dict(Order.objects.filter(status__in=STEP_CODES).order_by().values_list('status').annotate(n=Count('pk')))
    return [{'code': code, 'label': labels[code], 'count': counts.get(code, 0),
             'url': reverse('admin:shop_order_changelist') + f'?status__exact={code}'} for code in STEP_CODES]


def latest_orders(limit=5):
    from .models import Order
    rows = []
    for order in Order.objects.order_by('-date_ordered', '-pk')[:limit]:
        next_code, next_label = NEXT_STEP.get(order.status, (None, None))
        change_url = reverse('admin:shop_order_change', args=[order.pk])
        rows.append({'pk': order.pk, 'name': order.full_name, 'total': taka(order.total_price), 'status': order.get_status_display(),
                     'status_code': order.status, 'method': order.get_payment_method_display() if order.payment_method else '—',
                     'date': timezone.localtime(order.date_ordered), 'url': change_url,
                     'next_code': next_code, 'next_label': next_label,
                     'ship_url': change_url if order.status == 'packed' else None})
    return rows


def sales_30_days(today):
    start = today - timedelta(days=29)
    delivered = _orders_between(start, today).filter(status='delivered')
    daily = dict(delivered.order_by().annotate(day=TruncDate('date_ordered')).values('day')
                 .annotate(value=Sum('total_price')).values_list('day', 'value'))
    values = [daily.get(start + timedelta(days=n), Decimal('0')) for n in range(30)]
    total, peak = sum(values, Decimal('0')), max(values)
    points = ' '.join(f'{n * 300 / 29:.1f},{76 - (float(value / peak) * 72 if peak else 0):.1f}' for n, value in enumerate(values))
    return {'total': total, 'total_text': taka(total), 'has_sales': total > 0, 'points': points,
            'first_label': start.strftime('%d %b'), 'last_label': today.strftime('%d %b')}


def best_sellers(today, limit=5):
    from .models import OrderItem
    lo, hi = bounds(today.replace(day=1), today)
    rows = (OrderItem.objects.filter(order__status='delivered', order__date_ordered__gte=lo, order__date_ordered__lt=hi)
            .values('product_name').annotate(units=Sum('quantity')).order_by('-units', 'product_name')[:limit])
    return [{'name': row['product_name'], 'units': row['units']} for row in rows]


def activity(user):
    from .models import Preorder, ProductQuestion, ServiceClaim, SupportRequest
    from .payment_models import ManualPaymentClaim
    checks = (
        ('serviceclaim', ServiceClaim.objects.exclude(status__in=['resolved', 'rejected']), 'return or warranty request open', 'return or warranty requests open', 'admin:shop_serviceclaim_changelist', '?open_requests=yes'),
        ('preorder', Preorder.objects.filter(status='requested'), 'preorder waiting for review', 'preorders waiting for review', 'admin:shop_preorder_changelist', '?status__exact=requested'),
        ('productquestion', ProductQuestion.objects.filter(answer=''), 'question waiting for an answer', 'questions waiting for an answer', 'admin:shop_productquestion_changelist', ''),
        ('supportrequest', SupportRequest.objects.filter(status='new'), 'new support request', 'new support requests', 'admin:shop_supportrequest_changelist', '?status__exact=new'),
        ('manualpaymentclaim', ManualPaymentClaim.objects.filter(status='awaiting'), 'payment waiting for review', 'payments waiting for review', 'admin:shop_manualpaymentclaim_changelist', '?status__exact=awaiting'),
    )
    items = []
    for model, queryset, singular, many, url_name, query in checks:
        if can_view(user, model):
            count = queryset.count()
            if count:
                items.append({'key': model, 'count': count, 'label': singular if count == 1 else many, 'url': reverse(url_name) + query})
    return items


def latest_reviews(user, limit=3):
    from .models import Review
    if not can_view(user, 'review'):
        return []
    return [{'rating': review.rating, 'product': review.product.name, 'date': timezone.localtime(review.created_at),
             'url': reverse('admin:shop_review_change', args=[review.pk])}
            for review in Review.objects.select_related('product')[:limit]]


def discount_line_summary(user):
    from .discount_line import discounted_products, live_messages
    from .services import settings_for_store
    if not can_view(user, 'tickermessage'):
        return None
    store = settings_for_store()
    products = discounted_products(limit=None)
    messages = live_messages(timezone.now())
    return {'on': store.show_discount_line, 'items': (messages + products[:8]) if store.show_discount_line else [],
            'shown': min(len(products), 8), 'discounted': len(products), 'messages': len(messages),
            'add_url': reverse('admin:shop_tickermessage_add')}


def dashboard_context(request):
    user, today = request.user, timezone.localdate()
    can_orders = can_view(user, 'order')
    activity_items = activity(user)
    return {
        'store_admin_stats': stat_cards(user, today),
        'attention_items': attention_items(user),
        'latest_orders': latest_orders() if can_orders else [],
        'sales': sales_30_days(today) if can_orders else None,
        'best_sellers': best_sellers(today) if can_orders else [],
        'activity_items': activity_items,
        'activity_total': sum(item['count'] for item in activity_items),
        'latest_reviews': latest_reviews(user),
        'discount_line_summary': discount_line_summary(user),
        'order_steps': order_steps() if can_orders else [],
        'can_advance_orders': user.has_perm('shop.change_order'),
        'shoppers': shoppers_today(today) if user.has_perm('shop.view_store_analytics') else None,
        'most_viewed': most_viewed(today) if user.has_perm('shop.view_store_analytics') else None,
        'overview_today': today,
        'overview_greeting': greeting(timezone.localtime().hour),
    }


def greeting(hour):
    """Time-of-day greeting for the store's local hour (0–23)."""
    if 5 <= hour < 12:
        return 'Good morning'
    if 12 <= hour < 17:
        return 'Good afternoon'
    return 'Good evening'


def sidebar_counts(user):
    """Badges beside sidebar entries: all products, orders waiting to ship, preorders to review."""
    from .models import Order, Preorder, Product
    counts = {}
    if can_view(user, 'product'):
        counts['Product'] = Product.objects.count()
    if can_view(user, 'order'):
        counts['Order'] = Order.objects.filter(status__in=PENDING).count()
    if can_view(user, 'preorder'):
        counts['Preorder'] = Preorder.objects.filter(status='requested').count()
    return counts


def order_next_step(request, pk, admin_site):
    """POST-only: move one order to its next fulfilment step, with the same rules as editing it by hand."""
    from django.contrib import messages
    from django.core.exceptions import PermissionDenied
    from django.db import transaction
    from django.http import HttpResponseNotAllowed
    from django.shortcuts import get_object_or_404, redirect
    from .admin_helpers import ONLINE_PAYMENT_METHODS, ONLINE_UNPAID_MESSAGE
    from .models import Order, OrderStatusEvent
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if not request.user.has_perm('shop.change_order'):
        raise PermissionDenied
    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), pk=pk)
        if order.status != request.POST.get('from') or order.status not in NEXT_STEP:
            messages.warning(request, f'Order #{order.pk} changed since the page loaded (now {order.get_status_display()}). Nothing was changed.')
            return redirect('admin:index')
        if order.payment_method in ONLINE_PAYMENT_METHODS and order.payment_status != 'paid':
            messages.error(request, f'Order #{order.pk}: {ONLINE_UNPAID_MESSAGE}')
            return redirect('admin:index')
        before = order.get_status_display()
        order.status = NEXT_STEP[order.status][0]
        order.save(update_fields=['status'])
        OrderStatusEvent.objects.create(order=order, status=order.status)
        change = f'{before} → {order.get_status_display()}'
        admin_site._registry[Order].log_change(request, order, f'Status changed from the Store overview: {change}')
    messages.success(request, f'Order #{order.pk}: {change}')
    return redirect('admin:index')


def shoppers_today(today):
    """Today's shopping journey (store time), exactly as Analytics → Shopping journey counts it."""
    from .analytics import journey_counts
    from .models import AnalyticsEvent
    counts = journey_counts(*bounds(today, today))
    viewers = counts[0]
    steps = [{'label': label, 'count': count, 'percent': round(count / viewers * 100) if viewers else 0}
             for (_, label), count in zip(AnalyticsEvent.KINDS, counts)]
    return {'steps': steps, 'has_data': viewers > 0}


def most_viewed(today, limit=5):
    """Last 7 days including today: products by distinct visitors who viewed them, with units ordered in
    the same days (cancelled orders excluded)."""
    from .models import AnalyticsEvent, OrderItem
    lo, hi = bounds(today - timedelta(days=6), today)
    rows = list(AnalyticsEvent.objects.filter(kind='product_view', product__isnull=False, created_at__gte=lo, created_at__lt=hi)
                .values('product_id', 'product__name').annotate(viewers=Count('visitor', distinct=True))
                .order_by('-viewers', 'product__name')[:limit])
    units = dict(OrderItem.objects.filter(product_id__in=[row['product_id'] for row in rows], order__date_ordered__gte=lo,
                                          order__date_ordered__lt=hi).exclude(order__status='cancelled')
                 .values('product_id').annotate(units=Sum('quantity')).values_list('product_id', 'units'))
    return [{'name': row['product__name'], 'viewers': row['viewers'], 'units': units.get(row['product_id'], 0),
             'url': reverse('admin:shop_product_change', args=[row['product_id']])} for row in rows]
