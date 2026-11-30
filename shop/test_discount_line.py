import re
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Category, Product, ProductVariant, StoreSettings, TickerMessage


class DiscountLineTests(TestCase):
    """The moving strip above the header: owner messages first, then discounted products."""

    def setUp(self):
        self.category = Category.objects.create(name='Phones')

    def product(self, name, price, compare=None, **extra):
        return Product.objects.create(name=name, category=self.category, price=Decimal(price),
                                      compare_at_price=Decimal(compare) if compare else None, **extra)

    def strip(self):
        html = self.client.get(reverse('home')).content.decode()
        match = re.search(r'<aside class="gf-ticker".*?</aside>', html, re.S)
        return match.group(0) if match else ''

    def first_copy(self):
        return self.strip().split('data-ticker-copy')[0]

    def test_discounted_product_shows_percent_price_and_link(self):
        tv = self.product('LG NanoCell TV', '90000', '100000')
        self.product('Plain Charger', '1500')
        strip = self.first_copy()
        self.assertIn('LG NanoCell TV', strip)
        self.assertIn('10% off', strip)
        self.assertIn('৳90,000', strip)
        self.assertIn(f'href="{reverse("product_detail", args=[tv.pk])}"', strip)
        self.assertNotIn('Plain Charger', strip)

    def test_small_discount_shows_the_taka_saved_instead_of_a_tiny_percent(self):
        self.product('Galaxy S26 Ultra', '116499', '118000')
        strip = self.first_copy()
        self.assertIn('Save ৳1,501', strip)
        self.assertNotIn('1% off', strip)

    def test_out_of_stock_discounts_are_left_out(self):
        self.product('Sold Out Phone', '900', '1000', stock=0)
        self.product('Available Phone', '900', '1000', stock=3)
        strip = self.first_copy()
        self.assertNotIn('Sold Out Phone', strip)
        self.assertIn('Available Phone', strip)

    def test_option_discount_uses_the_option_price(self):
        phone = self.product('Pixel Duo', '50000')
        ProductVariant.objects.create(product=phone, name='128GB', price=Decimal('40000'),
                                      compare_at_price=Decimal('50000'), stock=2)
        strip = self.first_copy()
        self.assertIn('Pixel Duo', strip)
        self.assertIn('20% off', strip)
        self.assertIn('৳40,000', strip)

    def test_biggest_discounts_come_first_and_the_list_is_capped(self):
        for number in range(1, 11):
            self.product(f'Deal {number:02d}', str(100 - number * 5), '100')
        strip = self.first_copy()
        self.assertLess(strip.index('Deal 10'), strip.index('Deal 09'))
        self.assertEqual(len(re.findall(r'Deal \d\d', strip)), 8)
        self.assertNotIn('Deal 01', strip)

    def test_live_messages_come_first_and_follow_their_dates(self):
        now = timezone.now()
        self.product('Discount Phone', '900', '1000')
        TickerMessage.objects.create(text='Free delivery in Dhaka', link='/offers/')
        TickerMessage.objects.create(text='Old Eid sale', ends_at=now - timedelta(hours=1))
        TickerMessage.objects.create(text='Next week sale', starts_at=now + timedelta(days=7))
        TickerMessage.objects.create(text='Switched off note', is_active=False)
        strip = self.first_copy()
        self.assertIn('Free delivery in Dhaka', strip)
        self.assertIn('href="/offers/"', strip)
        self.assertLess(strip.index('Free delivery in Dhaka'), strip.index('Discount Phone'))
        for hidden in ('Old Eid sale', 'Next week sale', 'Switched off note'):
            self.assertNotIn(hidden, strip)

    def test_messages_follow_their_position(self):
        TickerMessage.objects.create(text='Second note', position=2)
        TickerMessage.objects.create(text='First note', position=1)
        strip = self.first_copy()
        self.assertLess(strip.index('First note'), strip.index('Second note'))

    def test_no_strip_when_nothing_to_show(self):
        self.product('Plain Charger', '1500')
        self.assertEqual(self.strip(), '')

    def test_store_setting_turns_the_strip_off(self):
        self.product('Discount Phone', '900', '1000')
        StoreSettings.objects.update_or_create(pk=1, defaults={'show_discount_line': False})
        self.assertEqual(self.strip(), '')

    def test_loop_copy_is_hidden_from_screen_readers_and_keyboard(self):
        self.product('Discount Phone', '900', '1000')
        strip = self.strip()
        copy = strip.split('data-ticker-copy', 1)[1]
        self.assertTrue(copy.startswith(' aria-hidden="true"'))
        self.assertIn('Discount Phone', copy)
        self.assertIn('tabindex="-1"', copy)
        self.assertIn('aria-label="Pause the discount line"', strip)
        self.assertIn('aria-label="Discounts and offers"', strip)

    def test_message_links_must_be_local_or_https(self):
        message = TickerMessage(text='Visit us', link='javascript:alert(1)')
        with self.assertRaises(ValidationError):
            message.full_clean()
        TickerMessage(text='Visit us', link='https://example.com/sale').full_clean()

    def test_message_end_must_follow_its_start(self):
        now = timezone.now()
        message = TickerMessage(text='Backwards', starts_at=now, ends_at=now - timedelta(days=1))
        with self.assertRaises(ValidationError):
            message.full_clean()
