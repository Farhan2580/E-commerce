from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .analytics import build_report, delivered_lines
from .models import Brand, Category, Order, OrderItem, Product, ProductVariant, RefundRecord, ServiceClaim


class AnalyticsExcelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser('excel-admin',password='test-password')
        cls.staff=User.objects.create_user('excel-staff',is_staff=True)
        cls.category=Category.objects.create(name='Excel devices')
        cls.other_category=Category.objects.create(name='Other devices')
        cls.brand=Brand.objects.create(name='Excel brand')
        cls.known=Product.objects.create(name='=HYPERLINK("unsafe")',category=cls.category,brand=cls.brand,price=100,cost_price=60,stock=3)
        cls.unknown=Product.objects.create(name='বাংলা পণ্য',category=cls.other_category,price=100,stock=None)
        cls.option_product=Product.objects.create(name='Options',category=cls.category,price=20,stock=0)
        cls.variant=ProductVariant.objects.create(product=cls.option_product,name='Silver',sku='001234',price=20,cost_price=0,stock=20)
        ProductVariant.objects.create(product=cls.option_product,name='Gold',sku='=SKU-REF',price=20,stock=0)
        Product.objects.bulk_create([Product(name=f'Unsold product {n:02}',category=cls.category,price=10,stock=0 if n%2 else 2) for n in range(61)])
        cls.order=cls.make_order(total=200,status='delivered',shipping_price=10,coupon_discount=10,coupon_code='=COUPON',payment_status='paid')
        cls.item=OrderItem.objects.create(order=cls.order,product=cls.known,product_name=cls.known.name,quantity=1,price=100,cost_price=60,sku='000123')
        OrderItem.objects.create(order=cls.order,product=cls.unknown,product_name=cls.unknown.name,quantity=1,price=100)
        cls.rounded=cls.make_order(total=Decimal('.02'),status='delivered',coupon_discount=Decimal('.01'))
        for n in range(3):
            OrderItem.objects.create(order=cls.rounded,product=cls.known,product_name=cls.known.name,quantity=1,price=Decimal('.01'),cost_price=0)
        for n in range(14):
            order=cls.make_order(total=10,email=f'buyer{n}@example.test')
            OrderItem.objects.create(order=order,product=cls.known,product_name=cls.known.name,quantity=1,price=10,cost_price=7)
        cls.cancelled=cls.make_order(total=25,status='cancelled')
        OrderItem.objects.create(order=cls.cancelled,product=cls.known,product_name=cls.known.name,quantity=1,price=25,cost_price=20)
        RefundRecord.objects.create(order=cls.order,amount=20,reference='000REF-1',note='Completed refund')
        ServiceClaim.objects.create(order=cls.order,item=cls.item,kind='return',reason='Review requested')
        cls.old=cls.make_order(total=90,status='delivered',payment_status='paid')
        Order.objects.filter(pk=cls.old.pk).update(date_ordered=timezone.now()-timedelta(days=90))
        RefundRecord.objects.create(order=cls.old,amount=5,reference='=OLD-REFUND',note='Older order refunded now')

    @classmethod
    def make_order(cls,total=10,status='received',email='guest@example.test',**kwargs):
        return Order.objects.create(full_name='Guest',email=email,address='Dhaka',phone='01700000000',total_price=total,status=status,**kwargs)

    def setUp(self):
        self.client.force_login(self.admin)

    def download(self,**params):
        response=self.client.get(reverse('admin:analytics'),{'export':'xlsx',**params})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertIn('.xlsx',response['Content-Disposition'])
        self.assertIn('no-store',response['Cache-Control'])
        body=b''.join(response.streaming_content)
        response.close()
        self.assertTrue(body.startswith(b'PK'))
        return load_workbook(BytesIO(body),data_only=True),body

    def rows(self,sheet):
        return [row for row in sheet.iter_rows(min_row=8,values_only=True)
                if row[0] is not None and row[0]!='TOTAL' and row[0]!='No matching records for this selection.']

    def test_workbook_has_complete_uncapped_rows_and_usable_styles(self):
        book,_=self.download()
        expected={'Overview','Charts','Daily Sales','Products','Customers','Orders','Order Items','Order Status',
            'Payments','Inventory','Stock Summary','No-sales Products','Coupons','Funnel','Profit Summary',
            'Profit Detail','Refunds','Return Requests','Data Checks','Definitions','Buyer Summary'}
        self.assertEqual(set(book.sheetnames),expected)
        self.assertEqual(len(self.rows(book['Customers'])),15)
        self.assertEqual(len(self.rows(book['Inventory'])),65)
        self.assertEqual(len(self.rows(book['No-sales Products'])),62)
        self.assertEqual(len(self.rows(book['Orders'])),17)
        self.assertEqual(len(self.rows(book['Order Items'])),20)
        for name in expected-{'Charts'}:
            self.assertEqual(book[name].freeze_panes,'A8')
            self.assertFalse(book[name].sheet_view.showGridLines)
        self.assertTrue(book['Inventory'].tables)
        self.assertEqual(book['Inventory']['A7'].fill.fgColor.rgb,'00182230')
        self.assertIn('Charts',book['Overview']['A24'].hyperlink.target)
        book.close()

    def test_numeric_cells_dates_and_text_identifiers_round_trip(self):
        book,body=self.download()
        self.assertIsInstance(book['Overview']['B8'].value,(int,float))
        self.assertEqual(book['Overview']['B8'].value,200.02)
        self.assertIn('BDT',book['Overview']['B8'].number_format)
        order_row=next(row for row in self.rows(book['Orders']) if row[0]==str(self.order.pk))
        self.assertTrue(hasattr(order_row[1],'hour'))
        self.assertIsInstance(order_row[0],str)
        items=self.rows(book['Order Items'])
        original=next(row for row in items if row[0]==str(self.item.pk))
        self.assertEqual(original[5],'000123')
        self.assertEqual(original[3],self.known.name)
        self.assertIn('বাংলা পণ্য',[row[3] for row in items])
        typed=load_workbook(BytesIO(body),data_only=False)
        for sheet in typed:
            self.assertFalse(any(cell.data_type=='f' for row in sheet for cell in row))
        self.assertEqual(typed['Products']['B8'].data_type,'s')
        self.assertTrue(any(row[4]=='001234' for row in self.rows(book['Inventory'])))
        self.assertEqual(book['Overview']['B13'].number_format,'0.0%')
        book.close();typed.close()

    def test_allocated_pennies_totals_and_profit_reconcile(self):
        allocations=list(delivered_lines(Order.objects.filter(pk=self.rounded.pk)))
        self.assertEqual(sum(x['discount'] for x in allocations),Decimal('.01'))
        self.assertEqual(sum(x['net'] for x in allocations),Decimal('.02'))
        self.assertTrue(all(x['net'].as_tuple().exponent==-2 for x in allocations))
        book,_=self.download()
        profit=self.rows(book['Profit Detail'])
        self.assertEqual(sum(Decimal(str(row[11])) for row in profit if row[11] is not None),Decimal('35.02'))
        self.assertEqual(book['Profit Summary']['B10'].value,35.02)
        unknown=next(row for row in profit if row[2]=='বাংলা পণ্য')
        self.assertIsNone(unknown[9]);self.assertIsNone(unknown[10]);self.assertIsNone(unknown[11])
        zero=next(row for row in profit if row[9]==0)
        self.assertEqual(zero[12],'Recorded')
        daily=self.rows(book['Daily Sales'])
        self.assertEqual(sum(Decimal(str(row[2])) for row in daily),Decimal('200.02'))
        self.assertEqual(book['Daily Sales'].cell(38,3).value,200.02)
        self.assertEqual(len(self.rows(book['Refunds'])),2)
        self.assertEqual(sum(row[3] for row in self.rows(book['Refunds'])),25)
        self.assertEqual(len(self.rows(book['Return Requests'])),1)
        self.assertTrue(all(row[1]=='OK' for row in self.rows(book['Data Checks'])[:4]))
        book.close()

    def test_product_filters_do_not_silently_change_whole_store_financials(self):
        book,_=self.download(category=self.category.pk,brand=self.brand.pk)
        self.assertEqual(len(self.rows(book['Products'])),1)
        self.assertEqual(len(self.rows(book['Inventory'])),1)
        self.assertEqual(book['Overview']['B8'].value,200.02)
        self.assertEqual(len(self.rows(book['Orders'])),17)
        self.assertIn('Excel brand',book['Products']['A4'].value)
        self.assertIn('Whole store',book['Profit Detail']['A4'].value)
        book.close()

    def test_empty_range_does_not_invent_sales_or_costs(self):
        book,_=self.download(period='custom',start='2020-01-01',end='2020-01-02')
        self.assertEqual(book['Overview']['B8'].value,0)
        self.assertIsNone(book['Profit Summary']['B10'].value)
        self.assertEqual(self.rows(book['Orders']),[])
        self.assertEqual(len(self.rows(book['Daily Sales'])),2)
        self.assertEqual(len(self.rows(book['Inventory'])),65)
        book.close()

    def test_source_inconsistency_is_disclosed_instead_of_silently_corrected(self):
        bad=self.make_order(total=999,status='delivered')
        book,_=self.download()
        issues=[row for row in self.rows(book['Data Checks']) if row[0]=='Order #'+str(bad.pk)]
        self.assertEqual(len(issues),2)
        self.assertTrue(all(row[1]=='Needs review' for row in issues))
        exported=next(row for row in self.rows(book['Orders']) if row[0]==str(bad.pk))
        self.assertEqual(exported[14],999)
        book.close()

    def test_charts_and_workbook_xml_load_without_repair(self):
        _,body=self.download()
        book=load_workbook(BytesIO(body),data_only=False)
        self.assertEqual(len(book['Charts']._charts),8)
        self.assertEqual(book['Charts']._charts[0].series[0].val.numRef.f,"'Daily Sales'!$C$8:$C$37")
        self.assertTrue(all(sheet.title for sheet in book))
        book.close()

    @override_settings(TIME_ZONE='Asia/Dhaka')
    def test_local_datetimes_and_export_security(self):
        book,_=self.download()
        exported=next(row for row in self.rows(book['Orders']) if row[0]==str(self.order.pk))
        self.assertLess(abs((exported[1]-timezone.localtime(self.order.date_ordered).replace(tzinfo=None)).total_seconds()),.001)
        self.assertIn('Asia/Dhaka',book['Orders']['A2'].value)
        book.close()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('admin:analytics'),{'export':'xlsx'}).status_code,403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin:analytics'),{'export':'pdf'}).status_code,400)
        self.assertEqual(self.client.get(reverse('admin:analytics'),{'export':'xlsx','period':'custom'}).status_code,400)

    def test_negative_margins_are_numeric_and_filter_links_preserve_selection(self):
        OrderItem.objects.filter(pk=self.item.pk).update(cost_price=200)
        book,_=self.download()
        self.assertEqual(book['Profit Summary']['B10'].value,-104.98)
        self.assertIn('[Red]',book['Profit Summary']['B10'].number_format)
        book.close()
        response=self.client.get(reverse('admin:analytics'),{'period':'7','brand':self.brand.pk})
        self.assertIn('export=xlsx',response.context['export_url'])
        self.assertIn('period=7',response.context['export_url'])
        self.assertIn('brand='+str(self.brand.pk),response.context['export_url'])
        self.assertIn('export=csv',response.context['csv_export_url'])
        self.assertContains(response,'Download Excel (.xlsx)')
