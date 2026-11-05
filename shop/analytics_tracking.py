"""First-party, session-scoped shopping events; never store contact details or IPs."""
import logging
from hashlib import sha256
from uuid import uuid4
from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone
from .models import AnalyticsEvent

logger = logging.getLogger(__name__)


def track(request, kind, product=None, order=None):
    if (not getattr(settings, 'STORE_ANALYTICS_ENABLED', True)
            or request.user.is_staff or request.headers.get('DNT') == '1'
            or request.headers.get('Sec-GPC') == '1'):
        return
    # Suppress only consecutive refreshes; later journey steps must still be recorded.
    now = timezone.now().timestamp()
    key = f'{kind}:{product.pk if product else ""}'
    seen = request.session.get('analytics_seen', {})
    if not order and seen.get('key') == key and now - seen.get('at', 0) < 30:
        return
    token = request.session.get('analytics_visitor') or uuid4().hex
    request.session['analytics_visitor'] = token
    visitor = sha256(token.encode()).hexdigest()
    try:
        # Analytics failure must never invalidate a cart or a completed order.
        with transaction.atomic():
            if order:
                AnalyticsEvent.objects.get_or_create(order=order, defaults={'visitor': visitor, 'kind': kind})
            else:
                AnalyticsEvent.objects.create(visitor=visitor, kind=kind, product=product)
    except DatabaseError:
        logger.warning('Shopping analytics event could not be recorded.', exc_info=True)
        return
    request.session['analytics_seen'] = {'key': key, 'at': now}
