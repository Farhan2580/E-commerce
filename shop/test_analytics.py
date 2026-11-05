import csv
import io
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.db import OperationalError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .analytics import AnalyticsFilters, build_report
from .models import (AnalyticsEvent, Category, Brand, Order, OrderItem, Product,
                     ProductVariant, RefundRecord, ServiceClaim)
from .services import create_order


class AnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('analytics-admin', password='test-password')
        cls.staff = User.objects.create_user('analytics-staff', is_staff=True)
        cls.buyer = User.objects.create_user('analytics-buyer')
        cls.category = Category.objects.create(name='Analytics category')
        cls.brand = Brand.objects.create(name='Analytics brand')
        cls.product = Product.objects.create(name='Analytics phone', category=cls.category, brand=cls.brand,
            price=100, cost_price=60, stock=3)
        cls.other = Product.objects.create(name='=HYPERLINK("unsafe")', category=cls.category, price=50, stock=None)
        cls.options = Product.objects.create(name='Analytics options', category=cls.category, price=70, stock=0)
        cls.variant = ProductVariant.objects.create(product=cls.options, name='Blue', price=70, cost_price=40, stock=20)
        cls.zero_variant = ProductVariant.objects.create(product=cls.options, name='Red', price=70, stock=0)
        cls.order = cls.make_order(status='delivered', total=300, coupon_discount=20)
        OrderItem.objects.create(order=cls.order, product=cls.product, product_name=cls.product.name,
            price=100, quantity=2, cost_price=60)
        OrderItem.objects.create(order=cls.order, product=cls.other, product_name=cls.other.name,
            price=50, quantity=2, cost_price=None)
        cls.cancelled = cls.make_order(status='cancelled', total=1000)
        OrderItem.objects.create(order=cls.cancelled, product=cls.product, price=1000, quantity=1, cost_price=1)
        cls.pending = cls.make_order(status='received', total=200, coupon_code='SAVE', coupon_discount=10)

    @classmethod
    def make_order(cls, status='received', total=100, **kwargs):
        return Order.objects.create(user=cls.buyer, full_name='Buyer', email='buyer@example.test',
            address='Dhaka', phone='01700000000', status=status, total_price=total, **kwargs)

    def report(self, **filters):
        today = timezone.localdate()
        return build_report({'start': today-timedelta(days=29), 'end': today, **filters})

    def test_access_and_navigation_are_permission_gated(self):
        url = reverse('admin:analytics')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('admin:index')), url)
        self.staff.user_permissions.add(Permission.objects.get(codename='view_store_analytics'))
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Follow the shopping journey')
        self.assertContains(page, 'ga-sales-data')
        self.assertContains(self.client.get(reverse('admin:index')), url)
        self.assertEqual(self.client.get(url+'?export=csv').status_code, 200)
        response = self.client.post(url)
        self.assertEqual(response.status_code, 405)

    def test_sales_and_profit_use_delivered_snapshots_and_distinguish_missing_costs(self):
        report = self.report()
        self.assertEqual(report['summary'][0]['value'], Decimal('300'))
        self.assertEqual(report['summary'][1]['value'], 3)
        self.assertEqual(sum(row['value'] for row in report['daily_rows']), Decimal('300'))
        profit = report['profit']
        self.assertEqual(profit['known_units'], 2)
        self.assertEqual(profit['unknown_units'], 2)
        self.assertEqual(profit['costs'], Decimal('120'))
        self.assertEqual(profit['margin'], Decimal('66.67'))
        self.assertEqual(profit['coverage'], 50)
        Product.objects.filter(pk=self.product.pk).update(cost_price=99, price=999)
        self.assertEqual(self.report()['profit'], profit)
        self.assertEqual(report['coupon_rows'][0]['coupon_code'], 'SAVE')

    def test_inventory_counts_variants_not_parent_stock_and_preserves_unknown(self):
        report = self.report()
        self.assertEqual(report['stock_total'], 4)
        self.assertEqual(report['stock_chart']['values'], [1,1,1,1])
        self.assertEqual(report['stock_rows'][0]['option'], 'Red')
        filtered = self.report(brand=self.brand)
        self.assertEqual(filtered['stock_total'], 1)
        self.assertEqual(len(filtered['product_rows']), 1)
        self.assertEqual(filtered['summary'][0]['value'], Decimal('300'))

    def test_previous_period_and_date_boundaries(self):
        today = timezone.localdate()
        lo = timezone.make_aware(datetime.combine(today-timedelta(days=29), time.min))
        old = self.make_order(status='delivered', total=150)
        Order.objects.filter(pk=old.pk).update(date_ordered=lo-timedelta(seconds=1))
        future = self.make_order(status='delivered', total=999)
        Order.objects.filter(pk=future.pk).update(date_ordered=lo+timedelta(days=30))
        report = self.report()
        self.assertEqual(report['summary'][0]['value'], Decimal('300'))
        self.assertEqual(report['previous_revenue'], Decimal('150'))
        self.assertEqual(report['revenue_change'], Decimal('100'))

    def test_customer_counts_use_first_accepted_order_and_normalized_guest_identity(self):
        old = self.make_order(total=30)
        Order.objects.filter(pk=old.pk).update(date_ordered=timezone.now()-timedelta(days=60))
        guest = self.make_order(total=20)
        Order.objects.filter(pk=guest.pk).update(user=None, email=' Guest@Example.test ')
        guest2 = self.make_order(total=20)
        Order.objects.filter(pk=guest2.pk).update(user=None, email='guest@example.test')
        report = self.report()
        self.assertEqual(report['new_customers'], 1)
        self.assertEqual(report['returning_customers'], 1)
        self.assertEqual(report['customer_total'], 2)
        self.assertEqual(report['repeat_customers'], 2)

    def test_refunds_and_return_requests_are_counted_on_their_own_dates(self):
        RefundRecord.objects.create(order=self.order, amount=25, reference='actual-refund', note='Completed')
        ServiceClaim.objects.create(order=self.order, item=self.order.items.first(), kind='return', reason='Review')
        report = self.report()
        self.assertEqual(report['summary'][3]['value'], Decimal('25'))
        self.assertEqual(report['return_count'], 1)
        self.assertEqual(report['summary'][0]['value'], Decimal('300'))

    def test_filter_validation_and_empty_reports(self):
        self.client.force_login(self.admin)
        url = reverse('admin:analytics')
        for params in ({'period':'custom'}, {'period':'nonsense'}, {'category':'999999'},
                       {'period':'custom','start':'2020-01-01','end':'2025-01-01'},
                       {'period':'custom','start':'2026-01-02','end':'2026-01-01'}):
            self.assertEqual(self.client.get(url,params).status_code, 400)
        report = build_report({'start':timezone.localdate()-timedelta(days=100), 'end':timezone.localdate()-timedelta(days=99)})
        self.assertEqual(report['summary'][0]['value'], 0)
        self.assertFalse(report['profit']['available'])
        self.assertEqual(report['customer_total'], 0)

    def test_csv_escapes_formulas_and_contains_every_report(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:analytics'), {'export':'csv'})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode('utf-8-sig')
        rows = list(csv.reader(io.StringIO(body)))
        formula_row = next(row for row in rows if row and 'HYPERLINK' in row[0])
        self.assertTrue(formula_row[0].startswith("'="))
        for label in ['Order status','Coupon','Sequential session funnel','Buyers']:
            self.assertIn(label,[row[0] for row in rows if row])
        self.assertIn('attachment;',response['Content-Disposition'])

    def test_checkout_snapshots_cost_including_variant_unknown_cost(self):
        for index, (product, variant, expected) in enumerate([(self.product,None,Decimal('60')),
                (self.options,self.variant,Decimal('40'))]):
            token=uuid4()
            key=f'{product.pk}:{variant.pk}' if variant else str(product.pk)
            session={'cart':{key:1},'checkout_token':str(token)}
            order=create_order(self.buyer,session,{'checkout_token':token,'full_name':'Buyer',
                'email':'buyer@example.test','address':'Dhaka','phone':'01700000000','payment_method':'COD'})
            self.assertEqual(order.items.get().cost_price,expected)
        self.variant.cost_price=None
        self.variant.save(update_fields=['cost_price'])
        token=uuid4()
        order=create_order(self.buyer,{'cart':{f'{self.options.pk}:{self.variant.pk}':1},'checkout_token':str(token)},
            {'checkout_token':token,'full_name':'Buyer','email':'buyer@example.test','address':'Dhaka','phone':'01700000000','payment_method':'COD'})
        self.assertIsNone(order.items.get().cost_price)

    def test_tracking_excludes_staff_opt_outs_failures_and_deduplicates(self):
        detail=reverse('product_detail',args=[self.product.pk])
        cart=reverse('add_to_cart',args=[self.product.pk])
        self.client.get(detail)
        self.client.get(detail)
        self.assertEqual(AnalyticsEvent.objects.count(),1)
        self.client.post(cart,{'quantity':99})
        self.assertFalse(AnalyticsEvent.objects.filter(kind='cart_add').exists())
        self.client.post(cart,{'quantity':1})
        self.client.get(reverse('checkout'))
        self.assertEqual([row['count'] for row in self.report()['funnel_rows']],[1,1,1,0])
        for headers in ({'HTTP_DNT':'1'},{'HTTP_SEC_GPC':'1'}):
            Client().get(detail,**headers)
        self.client.force_login(self.admin)
        self.client.get(detail)
        self.assertEqual(AnalyticsEvent.objects.count(),3)
        with self.assertLogs('shop.analytics_tracking',level='WARNING'), patch('shop.analytics_tracking.AnalyticsEvent.objects.create',side_effect=OperationalError('unavailable')):
            self.assertEqual(Client().get(detail).status_code,200)

    def test_order_event_is_recorded_once_after_successful_checkout(self):
        self.client.get(reverse('product_detail',args=[self.product.pk]))
        self.client.post(reverse('add_to_cart',args=[self.product.pk]),{'quantity':1})
        self.client.get(reverse('checkout'))
        token=self.client.session['checkout_token']
        data={'checkout_token':token,'full_name':'Guest Buyer','email':'guest@example.test',
            'address':'Dhaka','phone':'01700000000','payment_method':'COD'}
        response=self.client.post(reverse('checkout'),data)
        self.assertEqual(response.status_code,302)
        event=AnalyticsEvent.objects.get(kind='order')
        self.assertEqual(event.order.items.get().cost_price,Decimal('60'))
        self.assertEqual([row['count'] for row in self.report()['funnel_rows']],[1,1,1,1])
        self.client.post(reverse('checkout'),data)
        self.assertEqual(AnalyticsEvent.objects.filter(kind='order').count(),1)

    def test_funnel_requires_ordered_same_session_stages(self):
        for kind in ('cart_add','product_view','checkout','order'):
            AnalyticsEvent.objects.create(visitor='wrong-order',kind=kind)
        for kind in ('product_view','cart_add','checkout','order'):
            AnalyticsEvent.objects.create(visitor='complete',kind=kind)
        AnalyticsEvent.objects.create(visitor='other',kind='checkout')
        self.assertEqual([row['count'] for row in self.report()['funnel_rows']],[2,1,1,1])

    @override_settings(STORE_ANALYTICS_ENABLED=False)
    def test_tracking_can_be_disabled_without_disabling_reports(self):
        self.client.get(reverse('product_detail',args=[self.product.pk]))
        self.assertFalse(AnalyticsEvent.objects.exists())
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin:analytics')).status_code,200)
