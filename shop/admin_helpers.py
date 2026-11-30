"""Presentation helpers for connected Admin forms and actionable status filters."""
from django.contrib import admin
from django.db.models import F, Q
from django.template.defaultfilters import floatformat
from django.urls import reverse


def taka(value):
    """৳ with thousands separators; paisa only when non-zero (৳86,500 · ৳1,450.50). None → —."""
    return '—' if value is None else '৳' + floatformat(value, '-2g')


class WorkspaceAdmin(admin.ModelAdmin):
    change_form_template = 'admin/shop/workspace_change_form.html'
    workspace_title = 'Edit store information'
    workspace_description = 'Changes use the same records as the customer storefront.'
    workspace_links = ()
    list_per_page = 30

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        links = [{'label': label, 'url': reverse(url)} for label, url, permission in self.workspace_links
                 if request.user.has_perm(permission)]
        return super().changeform_view(request, object_id, form_url, {
            **(extra_context or {}), 'workspace_title': self.workspace_title,
            'workspace_description': self.workspace_description, 'workspace_links': links})


class InventoryFilter(admin.SimpleListFilter):
    title = 'inventory'
    parameter_name = 'inventory'

    def lookups(self, request, model_admin):
        return [('low', 'Low or out of stock'), ('untracked', 'Untracked stock')]

    def queryset(self, request, queryset):
        if self.value() == 'low':
            return queryset.filter(Q(variants__isnull=True, stock__lte=F('low_stock_threshold')) |
                                   Q(variants__stock__lte=F('low_stock_threshold'))).distinct()
        if self.value() == 'untracked':
            return queryset.filter(variants__isnull=True, stock__isnull=True)
        return queryset


class FulfillmentFilter(admin.SimpleListFilter):
    title = 'work queue'
    parameter_name = 'fulfillment'

    def lookups(self, request, model_admin):
        return [('pending', 'Pending fulfillment'), ('payment', 'Awaiting payment')]

    def queryset(self, request, queryset):
        if self.value() == 'pending':
            return queryset.filter(status__in=['received', 'confirmed', 'processing', 'packed'])
        if self.value() == 'payment':
            return queryset.filter(status='awaiting_payment')
        return queryset


class OpenClaimFilter(admin.SimpleListFilter):
    title = 'work queue'
    parameter_name = 'open_requests'

    def lookups(self, request, model_admin):
        return [('yes', 'Open requests'), ('no', 'Closed requests')]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.exclude(status__in=['resolved', 'rejected'])
        if self.value() == 'no':
            return queryset.filter(status__in=['resolved', 'rejected'])
        return queryset


def attention_querysets():
    """Records that need the owner's attention. The overview counts and the list filters both use
    these, so a count and the list it links to can never disagree. Products with options are judged
    by each option's own price, cost and stock."""
    from .models import Offer, Order, Product
    products = Product.objects.all()
    return {
        'no_photo': products.filter(Q(image='') | Q(image__isnull=True)),
        'no_stock': products.filter(variants__isnull=True, stock__isnull=True),
        'no_cost': products.filter(Q(variants__isnull=True, cost_price__isnull=True) |
                                   Q(variants__isnull=False, variants__cost_price__isnull=True)).distinct(),
        'below_cost': products.filter(Q(variants__isnull=True, cost_price__gt=F('price')) |
                                      Q(variants__cost_price__gt=F('variants__price'))).distinct(),
        'open_offers': Offer.objects.filter(is_active=True, ends_at__isnull=True),
        'zero_orders': Order.objects.filter(total_price=0).exclude(status='cancelled'),
    }


class _AttentionFilter(admin.SimpleListFilter):
    options = ()  # (url value, label, attention_querysets key)

    def lookups(self, request, model_admin):
        return [(value, label) for value, label, _ in self.options]

    def queryset(self, request, queryset):
        for value, _, key in self.options:
            if self.value() == value:
                return queryset.filter(pk__in=attention_querysets()[key].values('pk'))
        return queryset


class ProductAttentionFilter(_AttentionFilter):
    title = 'needs attention'
    parameter_name = 'attention'
    options = (('no_photo', 'No photo', 'no_photo'), ('no_stock', 'No stock number', 'no_stock'),
               ('no_cost', 'No cost price', 'no_cost'), ('below_cost', 'Priced below cost', 'below_cost'))


class OrderCheckFilter(_AttentionFilter):
    title = 'data check'
    parameter_name = 'check'
    options = (('zero_total', '৳0 total (not cancelled)', 'zero_orders'),)


class OfferEndFilter(_AttentionFilter):
    title = 'end date'
    parameter_name = 'end_date'
    options = (('none', 'Active, no end date', 'open_offers'),)


# Shared by the order form and the overview's next-step button.
ONLINE_PAYMENT_METHODS = {'CARD', 'ONLINE_BKASH', 'BKASH'}
ONLINE_UNPAID_MESSAGE = ('Online orders require verified payment before changing fulfillment status. '
                         'Use payment reconciliation for unpaid orders.')
