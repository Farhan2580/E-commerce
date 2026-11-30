from django.contrib.admin import AdminSite

from django.urls import path, reverse
from .admin_navigation import grouped_navigation


def can_view(user, model_name):
    return user.has_perm(f'shop.view_{model_name}') or user.has_perm(f'shop.change_{model_name}')


class StoreAdminSite(AdminSite):
    site_header = 'GadgetFlow'
    site_title = 'GadgetFlow Admin'
    index_title = 'Store overview'
    site_url = '/'

    def get_urls(self):
        from .analytics_views import analytics_dashboard
        def analytics(request):
            return analytics_dashboard(request, self)
        def next_step(request, pk):
            from .admin_dashboard import order_next_step
            return order_next_step(request, pk, self)
        return [path('analytics/', self.admin_view(analytics), name='analytics'),
                path('orders/<int:pk>/next-step/', self.admin_view(next_step), name='order_next_step')] + super().get_urls()

    def each_context(self, request):
        context = super().each_context(request)
        context['store_admin_groups'] = grouped_navigation(context['available_apps'], request.path)
        if request.user.is_active and request.user.is_staff:
            from .admin_dashboard import activity, sidebar_counts
            counts = sidebar_counts(request.user)
            for group in context['store_admin_groups']:
                for model in group['models']:
                    model['count'] = counts.get(model['object_name'])
            context['activity_total'] = sum(item['count'] for item in activity(request.user))
        context['store_admin_tools'] = {
            'analytics': request.user.has_perm('shop.view_store_analytics'),
            'operations': request.user.has_perm('shop.view_product') and request.user.has_perm('shop.view_order'),
            'csv': any(request.user.has_perm(f'shop.{action}_{model}') for model in ('brand', 'product', 'productvariant') for action in ('view', 'add', 'change')),
        }
        return context

    def index(self, request, extra_context=None):
        from .admin_dashboard import dashboard_context
        return super().index(request, {**(extra_context or {}), **dashboard_context(request)})
