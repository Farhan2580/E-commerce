"""Admin redesign: ৳ money columns, data-check filters, Store overview data and page."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .admin_helpers import taka
from .models import Category, Offer, Order, OrderItem, Product, ProductVariant


def make_order(status='received', total=100, **extra):
    return Order.objects.create(full_name='Buyer', email='buyer@example.test', address='Dhaka',
                                phone='01700000000', status=status, total_price=total, **extra)


class AdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('redesign-admin', password='test-password')
        cls.category = Category.objects.create(name='Tablets')

    def setUp(self):
        self.client.force_login(self.admin)

    def product(self, name='Tab', price='1000', **extra):
        return Product.objects.create(name=name, category=self.category, price=Decimal(price), **extra)


class MoneyTests(AdminTestCase):
    def test_taka_formats(self):
        self.assertEqual(taka(Decimal('399999')), '৳399,999')
        self.assertEqual(taka(Decimal('1450.50')), '৳1,450.50')
        self.assertEqual(taka(0), '৳0')
        self.assertEqual(taka(None), '—')

    def test_lists_show_taka(self):
        self.product('Galaxy Tab', '86500')
        make_order(total=Decimal('1450'))
        self.assertContains(self.client.get(reverse('admin:shop_product_changelist')), '৳86,500')
        self.assertContains(self.client.get(reverse('admin:shop_order_changelist')), '৳1,450')


class AttentionFilterTests(AdminTestCase):
    def listed(self, url_name, query):
        response = self.client.get(reverse(url_name) + query)
        return {obj.pk for obj in response.context['cl'].result_list}

    def test_attention_filters_return_flagged_rows(self):
        photo = self.product('With photo', image='product_images/x.webp', stock=3, cost_price=500)
        bare = self.product('Bare', stock=None)
        below = self.product('Below cost', price='800', cost_price=900, image='product_images/y.webp', stock=1)
        products = 'admin:shop_product_changelist'
        self.assertEqual(self.listed(products, '?attention=no_photo'), {bare.pk})
        self.assertEqual(self.listed(products, '?attention=no_stock'), {bare.pk})
        self.assertEqual(self.listed(products, '?attention=no_cost'), {bare.pk})
        self.assertEqual(self.listed(products, '?attention=below_cost'), {below.pk})
        self.assertNotIn(photo.pk, self.listed(products, '?attention=no_cost'))
        zero = make_order(total=0)
        make_order(total=0, status='cancelled')
        make_order(total=500)
        self.assertEqual(self.listed('admin:shop_order_changelist', '?check=zero_total'), {zero.pk})
        open_offer = Offer.objects.create(title='Eid', description='Sale')
        Offer.objects.create(title='Dated', description='Sale', ends_at=timezone.now() + timedelta(days=3))
        Offer.objects.create(title='Off', description='Sale', is_active=False)
        self.assertEqual(self.listed('admin:shop_offer_changelist', '?end_date=none'), {open_offer.pk})

    def test_options_are_judged_by_their_own_numbers(self):
        phone = self.product('Phone with options', stock=None, cost_price=100, image='product_images/z.webp')
        ProductVariant.objects.create(product=phone, name='128GB', price=Decimal('800'), cost_price=Decimal('900'), stock=4)
        products = 'admin:shop_product_changelist'
        self.assertNotIn(phone.pk, self.listed(products, '?attention=no_stock'))
        self.assertIn(phone.pk, self.listed(products, '?attention=below_cost'))


class OverviewDataTests(AdminTestCase):
    def at(self, order, when):
        Order.objects.filter(pk=order.pk).update(date_ordered=when)

    def card(self, label, today):
        from .admin_dashboard import stat_cards
        return next(card for card in stat_cards(self.admin, today) if card['label'] == label)

    def test_today_uses_store_time_zone(self):
        self.at(make_order(total=500), datetime(2026, 11, 30, 18, 30, tzinfo=dt_timezone.utc))  # 00:30 on 1 Dec in Dhaka
        self.at(make_order(total=700), datetime(2026, 11, 30, 17, 30, tzinfo=dt_timezone.utc))  # 23:30 on 30 Nov in Dhaka
        card = self.card('Today', date(2026, 12, 1))
        self.assertEqual(card['value'], '1 order')
        self.assertIn('৳500 placed', card['note'])

    def test_cancelled_orders_not_counted_today(self):
        make_order(total=900, status='cancelled')
        card = self.card('Today', timezone.localdate())
        self.assertEqual(card['value'], '0 orders')
        self.assertIn('৳0 placed', card['note'])

    def test_month_value_matches_analytics(self):
        from .analytics import build_report
        make_order(total=Decimal('1200.50'), status='delivered')
        make_order(total=800, status='delivered')
        make_order(total=5000, status='received')
        today = timezone.localdate()
        report = build_report({'start': today.replace(day=1), 'end': today})
        delivered = next(item['value'] for item in report['summary'] if item['label'] == 'Delivered order value')
        card = self.card('This month', today)
        self.assertEqual(card['value'], taka(delivered))
        self.assertEqual(card['value'], '৳2,000.50')
        self.assertIn('3 orders placed', card['note'])

    def test_attention_counts_match_filters(self):
        from .admin_dashboard import attention_items
        self.product('Bare', stock=None)
        self.product('Below', price='800', cost_price=900, image='product_images/y.webp', stock=2)
        make_order(total=0)
        Offer.objects.create(title='Eid', description='Sale')
        items = attention_items(self.admin)
        self.assertEqual({item['key'] for item in items}, {'no_photo', 'no_stock', 'no_cost', 'below_cost', 'open_offers', 'zero_orders'})
        for item in items:
            listed = self.client.get(item['url']).context['cl'].result_count
            self.assertEqual(listed, item['count'], item['key'])
        self.assertIn('product has no photo', [item['label'] for item in items])

    def test_sales_chart_without_sales(self):
        from .admin_dashboard import sales_30_days
        make_order(total=400, status='received')
        self.assertFalse(sales_30_days(timezone.localdate())['has_sales'])
        make_order(total=400, status='delivered')
        sales = sales_30_days(timezone.localdate())
        self.assertTrue(sales['has_sales'])
        self.assertEqual(sales['total'], Decimal('400'))
        self.assertEqual(len(sales['points'].split()), 30)

    def test_best_sellers_use_delivered_units(self):
        from .admin_dashboard import best_sellers
        tab = self.product('Delivered Tab')
        other = self.product('Pending Tab')
        OrderItem.objects.create(order=make_order(status='delivered'), product=tab, product_name='Delivered Tab', price=10, quantity=3)
        OrderItem.objects.create(order=make_order(status='received'), product=other, product_name='Pending Tab', price=10, quantity=10)
        self.assertEqual(best_sellers(timezone.localdate()), [{'name': 'Delivered Tab', 'units': 3}])

    def test_empty_store(self):
        from django.test import RequestFactory
        from .admin_dashboard import dashboard_context
        request = RequestFactory().get('/admin/')
        request.user = self.admin
        context = dashboard_context(request)
        self.assertEqual(context['attention_items'], [])
        self.assertEqual(context['latest_orders'], [])
        self.assertFalse(context['sales']['has_sales'])
        self.assertEqual(context['best_sellers'], [])
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)


class OverviewPageTests(AdminTestCase):
    def test_greeting_follows_store_hours(self):
        from .admin_dashboard import greeting
        self.assertEqual(greeting(9), 'Good morning')
        self.assertEqual(greeting(14), 'Good afternoon')
        self.assertEqual(greeting(20), 'Good evening')
        self.assertEqual(greeting(3), 'Good evening')

    def test_overview_shows_blocks(self):
        self.product('Bare', stock=None)
        make_order(total=1450)
        html = self.client.get(reverse('admin:index')).content.decode()
        for heading in ('Needs your attention', 'Latest orders', 'Sales, last 30 days', 'Best sellers this month',
                        'Discount line now', 'New activity', 'GADGETFLOW · STORE OVERVIEW'):
            self.assertIn(heading, html)
        for url in (reverse('admin:shop_product_add'), reverse('admin:shop_tickermessage_add'), reverse('admin:analytics')):
            self.assertIn(f'href="{url}"', html)
        self.assertIn('৳1,450', html)
        self.assertIn('id="overview-activity"', html)

    def test_sidebar_counts_and_bell(self):
        from .admin_dashboard import sidebar_counts
        from .models import Preorder
        self.product('One')
        make_order(status='received')
        Preorder.objects.create(name='A', email='a@example.test', phone='1', address='Dhaka', product_name='Pixel', product_details='Blue')
        self.assertEqual(sidebar_counts(self.admin), {'Product': 1, 'Order': 1, 'Preorder': 1})
        html = self.client.get(reverse('admin:shop_product_changelist')).content.decode()
        self.assertIn('<em class="gf-nav-count">1</em>', html)
        self.assertIn('class="gf-admin-bell"', html)

    def test_limited_staff_sees_only_permitted_blocks(self):
        staff = User.objects.create_user('catalog-staff', password='test-password', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_product'))
        self.product('Bare', stock=None)
        make_order(total=1450)
        self.client.force_login(staff)
        html = self.client.get(reverse('admin:index')).content.decode()
        self.assertIn('Needs your attention', html)
        self.assertNotIn('Latest orders', html)
        self.assertNotIn(reverse('admin:shop_order_changelist'), html)
        self.assertNotIn('৳1,450', html)


class ThemeAndOperationsTests(AdminTestCase):
    def test_admin_pages_load_theme(self):
        self.assertContains(self.client.get(reverse('admin:index')), 'shop/admin/theme.css')
        self.assertContains(self.client.get(reverse('admin:shop_product_changelist')), 'shop/admin/theme.css')

    def test_store_operations_formats_money(self):
        make_order(status='delivered', payment_status='paid', subtotal=Decimal('1500'), total=Decimal('1560'))
        html = self.client.get(reverse('store_dashboard')).content.decode()
        self.assertIn('৳1,500', html)
        self.assertIn('৳1,560', html)
        self.assertIn('৳0', html)


class StatLinkTests(AdminTestCase):
    def test_today_card_links_to_exactly_todays_orders(self):
        from .admin_dashboard import stat_cards
        make_order(total=100)
        old = make_order(total=200)
        Order.objects.filter(pk=old.pk).update(date_ordered=timezone.now() - timedelta(days=3))
        card = next(c for c in stat_cards(self.admin, timezone.localdate()) if c['label'] == 'Today')
        self.assertEqual(self.client.get(card['url']).context['cl'].result_count, 1)

    def test_month_card_without_analytics_links_to_this_months_delivered_orders(self):
        from .admin_dashboard import stat_cards
        staff = User.objects.create_user('orders-staff', password='test-password', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_order'))
        make_order(status='delivered')
        old = make_order(status='delivered')
        Order.objects.filter(pk=old.pk).update(date_ordered=timezone.now() - timedelta(days=40))
        card = next(c for c in stat_cards(staff, timezone.localdate()) if c['label'] == 'This month')
        self.client.force_login(staff)
        self.assertEqual(self.client.get(card['url']).context['cl'].result_count, 1)


class OrderStepTests(AdminTestCase):
    def test_order_steps_counts_and_links(self):
        from .admin_dashboard import order_steps
        make_order(status='received')
        make_order(status='received')
        make_order(status='packed')
        make_order(status='delivered')
        steps = {step['code']: step for step in order_steps()}
        self.assertEqual(list(steps), ['awaiting_payment', 'received', 'confirmed', 'processing', 'packed', 'shipped'])
        self.assertEqual((steps['received']['count'], steps['packed']['count'], steps['shipped']['count']), (2, 1, 0))
        listed = self.client.get(steps['received']['url']).context['cl'].result_count
        self.assertEqual(listed, 2)

    def test_latest_orders_offer_the_right_next_step(self):
        from .admin_dashboard import latest_orders
        for status in ('awaiting_payment', 'received', 'confirmed', 'processing', 'packed', 'shipped', 'delivered', 'cancelled'):
            make_order(status=status)
        rows = {row['status_code']: row for row in latest_orders(limit=8)}
        self.assertEqual(rows['received']['next_code'], 'confirmed')
        self.assertEqual(rows['received']['next_label'], 'Confirm')
        self.assertEqual(rows['confirmed']['next_code'], 'processing')
        self.assertEqual(rows['processing']['next_code'], 'packed')
        self.assertEqual(rows['shipped']['next_code'], 'delivered')
        self.assertIsNone(rows['packed']['next_code'])
        self.assertEqual(rows['packed']['ship_url'], reverse('admin:shop_order_change', args=[rows['packed']['pk']]))
        for done in ('awaiting_payment', 'delivered', 'cancelled'):
            self.assertIsNone(rows[done]['next_code'])
            self.assertIsNone(rows[done]['ship_url'])


class NextStepTests(AdminTestCase):
    def advance(self, order, shown, follow=True):
        return self.client.post(reverse('admin:order_next_step', args=[order.pk]), {'from': shown}, follow=follow)

    def test_next_step_moves_order_and_records_history(self):
        from django.contrib.admin.models import LogEntry
        from .models import OrderStatusEvent
        order = make_order(status='received')
        response = self.advance(order, 'received')
        self.assertRedirects(response, reverse('admin:index'))
        order.refresh_from_db()
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(order.payment_status, 'pending')
        self.assertTrue(OrderStatusEvent.objects.filter(order=order, status='confirmed').exists())
        entry = LogEntry.objects.get(object_id=str(order.pk))
        self.assertIn('Received → Confirmed', entry.get_change_message())
        self.assertIn('Order #%d: Received → Confirmed' % order.pk, [str(m) for m in response.context['messages']])

    def test_stale_click_is_refused(self):
        from .models import OrderStatusEvent
        order = make_order(status='confirmed')
        response = self.advance(order, 'received')
        order.refresh_from_db()
        self.assertEqual(order.status, 'confirmed')
        self.assertFalse(OrderStatusEvent.objects.filter(order=order).exists())
        self.assertIn('changed since the page loaded', ' '.join(str(m) for m in response.context['messages']))

    def test_view_only_staff_cannot_advance(self):
        staff = User.objects.create_user('viewer', password='test-password', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_order'))
        order = make_order(status='received')
        self.client.force_login(staff)
        self.assertNotIn(reverse('admin:order_next_step', args=[order.pk]), self.client.get(reverse('admin:index')).content.decode())
        self.assertEqual(self.advance(order, 'received', follow=False).status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, 'received')

    def test_unpaid_online_order_is_refused(self):
        order = make_order(status='received', payment_method='CARD', payment_status='pending')
        response = self.advance(order, 'received')
        order.refresh_from_db()
        self.assertEqual(order.status, 'received')
        self.assertIn('verified payment', ' '.join(str(m) for m in response.context['messages']))

    def test_get_is_not_allowed(self):
        order = make_order(status='received')
        self.assertEqual(self.client.get(reverse('admin:order_next_step', args=[order.pk])).status_code, 405)
        order.refresh_from_db()
        self.assertEqual(order.status, 'received')


class ShopperInsightTests(AdminTestCase):
    def event(self, visitor, kind, product=None, when=None):
        from .models import AnalyticsEvent
        event = AnalyticsEvent.objects.create(visitor=visitor, kind=kind, product=product)
        if when:
            AnalyticsEvent.objects.filter(pk=event.pk).update(created_at=when)
        return event

    def test_shoppers_today_matches_analytics_journey(self):
        from .admin_dashboard import shoppers_today
        from .analytics import build_report
        tab = self.product('Tab')
        for kind in ('product_view', 'cart_add', 'checkout'):
            self.event('full', kind, tab)
        self.event('looker', 'product_view', tab)
        self.event('skipper', 'cart_add', tab)  # bag without a view first is not a journey step
        self.event('yesterday', 'product_view', tab, when=timezone.now() - timedelta(days=1, hours=1))
        today = timezone.localdate()
        data = shoppers_today(today)
        report = build_report({'start': today, 'end': today})
        self.assertEqual([step['count'] for step in data['steps']], [row['count'] for row in report['funnel_rows']])
        self.assertEqual([step['count'] for step in data['steps']], [2, 1, 1, 0])
        self.assertEqual([step['label'] for step in data['steps']], ['Product viewed', 'Added to bag', 'Checkout opened', 'Order placed'])
        self.assertEqual(data['steps'][1]['percent'], 50)
        self.assertTrue(data['has_data'])

    def test_no_events_today(self):
        from .admin_dashboard import shoppers_today
        data = shoppers_today(timezone.localdate())
        self.assertFalse(data['has_data'])
        self.assertEqual([step['percent'] for step in data['steps']], [0, 0, 0, 0])

    def test_most_viewed_counts_visitors_and_units(self):
        from .admin_dashboard import most_viewed
        tab, phone, old = self.product('Tab'), self.product('Phone'), self.product('Old')
        for visitor in ('a', 'b', 'c'):
            self.event(visitor, 'product_view', tab)
        self.event('a', 'product_view', tab)  # same visitor again counts once
        self.event('a', 'product_view', phone)
        self.event('z', 'product_view', old, when=timezone.now() - timedelta(days=9))
        OrderItem.objects.create(order=make_order(), product=phone, product_name='Phone', price=10, quantity=2)
        OrderItem.objects.create(order=make_order(status='cancelled'), product=tab, product_name='Tab', price=10, quantity=5)
        rows = most_viewed(timezone.localdate())
        self.assertEqual([(r['name'], r['viewers'], r['units']) for r in rows], [('Tab', 3, 0), ('Phone', 1, 2)])
        self.assertEqual(rows[0]['url'], reverse('admin:shop_product_change', args=[tab.pk]))


class InsightBlocksPageTests(AdminTestCase):
    def test_overview_shows_steps_shoppers_and_most_viewed(self):
        from .models import AnalyticsEvent
        order = make_order(status='received')
        packed = make_order(status='packed')
        AnalyticsEvent.objects.create(visitor='v1', kind='product_view', product=self.product('Viewed Tab'))
        html = self.client.get(reverse('admin:index')).content.decode()
        for heading in ('Order steps', "Today's shoppers", 'Most viewed this week'):
            self.assertIn(heading, html)
        self.assertIn(f'action="{reverse("admin:order_next_step", args=[order.pk])}"', html)
        self.assertIn('name="from" value="received"', html)
        self.assertIn('Add courier &amp; ship', html)
        self.assertIn(f'href="{reverse("admin:shop_order_change", args=[packed.pk])}"', html)
        self.assertIn('Viewed Tab', html)
