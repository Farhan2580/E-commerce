"""Items for the moving discount line at the top of every page."""
from django.db.models import F, Q
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone

from .models import Product, TickerMessage

PRODUCT_LIMIT = 8
# Below this the percentage looks tiny ("1% off"), so the line shows the taka saved.
PERCENT_FROM = 5


def taka(value):
    return '৳' + floatformat(value, '-2g')


def live_messages(now):
    return [{'kind': 'message', 'text': message.text, 'url': message.link}
            for message in TickerMessage.objects.filter(is_active=True)
            .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
            .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))]


def discounted_products(limit=PRODUCT_LIMIT):
    """In-stock products whose shown price (the cheapest option, as on product
    cards) is below its original price, biggest discount first."""
    candidates = (Product.objects.filter(Q(compare_at_price__gt=F('price')) |
                                         Q(variants__compare_at_price__gt=F('variants__price')))
                  .distinct().prefetch_related('variants'))
    deals = [product for product in candidates if product.discount_amount > 0 and product.can_purchase]
    deals.sort(key=lambda product: (-product.discount_percent, -product.discount_amount, product.pk))
    items = []
    for product in (deals if limit is None else deals[:limit]):
        percent = product.discount_percent
        items.append({'kind': 'product', 'text': product.name,
                      'url': reverse('product_detail', args=[product.pk]),
                      'label': f'{percent}% off' if percent >= PERCENT_FROM else f'Save {taka(product.discount_amount)}',
                      'price': taka(product.selling_price), 'from': product.has_variants})
    return items


def discount_line(store, now=None):
    if not store.show_discount_line:
        return []
    return live_messages(now or timezone.now()) + discounted_products()
