from django.test import TestCase
from django.urls import reverse

from .models import Category, Product, ProductVariant


class StorefrontPolishTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Polish')
        self.product = Product.objects.create(name='Plain phone', category=self.category, price=900,
                                              image='product_images/plain.jpg')

    def test_missing_pages_get_the_friendly_not_found_page(self):
        response = self.client.get('/product/999999/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'This page isn’t here', status_code=404)
        self.assertContains(response, f'action="{reverse("product_list")}"', status_code=404)
        self.assertContains(response, '<title>Page not found | GadgetFlow</title>', status_code=404)

    def test_sign_in_and_sign_up_show_the_account_benefits(self):
        for name, title in [('login', 'Sign in'), ('register', 'Create an account')]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, f'<title>{title} | GadgetFlow</title>')
                self.assertContains(response, 'gf-auth-aside')
                self.assertContains(response, 'Save delivery addresses for a quicker checkout')

    def test_product_card_uses_icon_tools_and_hides_untracked_stock(self):
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'class="gf-card gf-pc"')
        self.assertContains(response, f'aria-label="Compare {self.product.name}"')
        self.assertContains(response, f'aria-label="Quick view: {self.product.name}"')
        self.assertContains(response, 'data-compare-label')
        # Legacy products with untracked stock no longer repeat this line on every card.
        self.assertNotContains(response, 'gf-pc-stock')

    def test_sold_out_card_says_so_on_its_button(self):
        self.product.stock = 0
        self.product.save()
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, '>Out of stock</button>')
        self.assertContains(response, 'gf-pc-stock gf-unavailable')

    def test_product_page_leaves_out_empty_code_and_specifications(self):
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertNotContains(response, 'Not provided')
        self.assertNotContains(response, 'href="#specifications"')
        self.assertContains(response, 'data-default-tab="description"')
        self.product.specifications = {'Storage': '256GB'}
        self.product.save()
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertContains(response, 'href="#specifications"')
        self.assertContains(response, 'data-default-tab="specifications"')

    def test_option_code_line_appears_only_with_options(self):
        ProductVariant.objects.create(product=self.product, storage='128GB', price=900, stock=3, sku='PP-128')
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertContains(response, 'data-detail-sku-row')

    def test_footer_groups_account_links_with_the_other_columns(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'gf-footer-v2')
        self.assertContains(response, '<summary>Your account</summary>')
        self.assertContains(response, f'href="{reverse("order_history")}">Order History</a>')


class BrowsingTests(TestCase):
    def setUp(self):
        from .models import Brand
        self.category = Category.objects.create(name='Phones')
        self.brand = Brand.objects.create(name='Samsung')
        self.galaxy = Product.objects.create(name='Galaxy', category=self.category, brand=self.brand, price=900,
                                             image='product_images/galaxy.jpg')
        self.other = Product.objects.create(name='Other', category=self.category, price=500, image='product_images/other.jpg')

    def test_active_filters_become_removable_chips(self):
        response = self.client.get(reverse('product_list'), {'brand': self.brand.pk, 'min_price': '1000', 'q': 'gal', 'availability': 'available', 'sort': 'price_asc'})
        chips = {chip['label']: chip['url'] for chip in response.context['active_filters']}
        self.assertEqual(list(chips), ['“gal”', 'Samsung', 'From ৳1,000', 'In stock only'])
        # Removing the brand keeps the other filters and drops nothing else.
        path, query = chips['Samsung'].split('?')
        self.assertEqual(path, reverse('product_list'))
        self.assertEqual(sorted(query.split('&')), ['availability=available', 'min_price=1000', 'q=gal', 'sort=price_asc'])
        self.assertContains(response, 'aria-label="Remove filter: Samsung"')
        self.assertContains(response, 'Clear all')

    def test_empty_filter_fields_make_no_chips_or_url_noise(self):
        response = self.client.get(reverse('product_list'), {'q': '', 'min_price': '', 'brand': self.brand.pk})
        chips = response.context['active_filters']
        self.assertEqual([chip['label'] for chip in chips], ['Samsung'])
        self.assertEqual(chips[0]['url'], reverse('product_list'))
        self.assertNotContains(response, 'gf-active-filters" role="group" aria-label="Active filters"><span>Filtered by</span><a href="/products/?q=')

    def test_unfiltered_page_has_no_chips_and_one_title(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.context['active_filters'], [])
        self.assertNotContains(response, 'gf-active-filters')
        self.assertEqual(response.content.decode().count('<h1'), 1)

    def test_search_results_keep_their_own_heading(self):
        response = self.client.get(reverse('product_list'), {'q': 'gal'})
        self.assertContains(response, 'Results for “gal”')
        self.assertEqual(response.content.decode().count('<h1'), 1)

    def test_home_shows_recently_viewed_products_newest_first(self):
        self.assertNotContains(self.client.get(reverse('home')), 'gf-recent')
        self.client.get(reverse('product_detail', args=[self.other.pk]))
        self.client.get(reverse('product_detail', args=[self.galaxy.pk]))
        response = self.client.get(reverse('home'))
        self.assertEqual(response.context['recently_viewed'], [self.galaxy, self.other])
        self.assertContains(response, 'Pick up where you')

    def test_search_box_offers_the_slash_shortcut_hint(self):
        self.assertContains(self.client.get(reverse('home')), 'class="gf-search-key"')


class WishlistBadgeTests(TestCase):
    def test_empty_wishlist_count_is_hidden(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('<small class="gf-wishlist-count" data-wishlist-count hidden>0</small>', html)

    def test_saved_products_show_the_count_badge(self):
        from django.contrib.auth.models import User
        from .models import Wishlist
        user = User.objects.create_user('shopper', password='pass12345!')
        product = Product.objects.create(name='Saved Phone', category=Category.objects.create(name='Saved'), price=10)
        Wishlist.objects.create(user=user, product=product)
        self.client.force_login(user)
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('<small class="gf-wishlist-count" data-wishlist-count>1</small>', html)


class PhotoPlaceholderTests(TestCase):
    def test_product_without_photo_shows_brand_placeholder(self):
        from .models import Brand
        product = Product.objects.create(name='Mesh Router', category=Category.objects.create(name='Networking'),
                                         brand=Brand.objects.create(name='TP-Link'), price=9000)
        card = self.client.get(reverse('product_list')).content.decode()
        self.assertIn('<span class="gf-image-placeholder"><svg', card)
        self.assertIn('<strong>TP-Link</strong><small>Photo coming soon</small>', card)
        detail = self.client.get(reverse('product_detail', args=[product.pk])).content.decode()
        self.assertIn('<strong>TP-Link</strong><small>Photo coming soon</small>', detail)
