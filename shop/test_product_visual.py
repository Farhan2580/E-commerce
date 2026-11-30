from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .models import Category, Product, ProductVariant
from .product_visual import highlights, spec_groups, swatches

PHONE_SPECS = {
    'Brand': 'Samsung', 'Model': 'Galaxy Test', 'OS': 'Android 16', 'Chipset': 'Snapdragon 8 Elite Gen 5', 'CPU': 'Octa-core',
    'Display Type': 'Dynamic LTPO AMOLED 2X, 120Hz, HDR10+', 'Display Size': '6.9 inches', 'Display Protection': 'Gorilla Armor 2',
    'Memory / Storage': '256GB/12GB RAM | 1TB/16GB RAM', 'Main Camera': 'Quad 200MP (wide) + 50MP (ultrawide)',
    'Main Camera Video': 'Up to 8K', 'Battery': '5000 mAh Li-Ion', 'Charging': '60W Wired, 25W Wireless',
    'Weight': '214 g', 'Frame': 'Aluminium', 'Other Features': 'IP68 Dust/Water Resistant',
}
TV_SPECS = {
    'Display Type': 'NanoCell 4K UHD Smart LED', 'Display Size': '50 inches', 'Refresh Rate': '50Hz', 'Video': 'HDR10',
    'Processor': 'Quad Core Processor 4K', 'Power Supply': 'AC 220V', 'Weight (with Stand)': '12.2 kg', 'RF In': 'Yes',
}


def build(specs, name='Device'):
    return Product(name=name, price=100, specifications=specs, category=Category(name='Phones'))


class HighlightTests(SimpleTestCase):
    def test_phone_specs_become_the_six_key_highlights(self):
        found = highlights(build(PHONE_SPECS))
        self.assertEqual([item['value'] for item in found], ['6.9″', '120Hz', '5,000 mAh', '200MP', 'Snapdragon 8 Elite Gen 5', 'IP68'])
        self.assertEqual(found[2]['label'], 'battery, 60W charging')
        self.assertEqual(found[3]['label'], 'quad main camera')
        self.assertEqual(found[2]['number'], 5000)
        self.assertIsNone(found[4]['number'])

    def test_a_tv_gets_its_own_highlights(self):
        values = [item['value'] for item in highlights(build(TV_SPECS))]
        self.assertEqual(values[:2], ['50″', '50Hz'])
        self.assertIn('12.2 kg', values)

    def test_no_specs_means_no_highlights(self):
        self.assertEqual(highlights(build({})), [])


class SpecGroupTests(SimpleTestCase):
    def test_specs_sort_into_named_groups(self):
        groups = {group['slug']: [key for key, _ in group['rows']] for group in spec_groups(build(PHONE_SPECS))}
        self.assertEqual(groups['display'], ['Display Type', 'Display Size', 'Display Protection'])
        self.assertEqual(groups['camera'], ['Main Camera', 'Main Camera Video'])
        self.assertIn('Memory / Storage', groups['performance'])
        # Whole-word matching: "Frame" is not mistaken for RAM.
        self.assertNotIn('Frame', groups['performance'])
        self.assertIn('Other Features', groups['more'])

    def test_tv_video_is_a_display_spec_and_mains_power_is_titled_power(self):
        groups = {group['slug']: group for group in spec_groups(build(TV_SPECS))}
        self.assertIn(('Video', 'HDR10'), groups['display']['rows'])
        self.assertNotIn('camera', groups)
        self.assertEqual(groups['battery']['title'], 'Power')
        self.assertIn(('RF In', 'Yes'), groups['connectivity']['rows'])

    def test_meters_need_at_least_two_products_reporting_the_number(self):
        alone = spec_groups(build(PHONE_SPECS))
        self.assertTrue(all(not group['meters'] for group in alone))
        peer = build({'Battery': '4000 mAh', 'Main Camera': '48MP'})
        groups = {group['slug']: group for group in spec_groups(build(PHONE_SPECS), [peer])}
        battery = groups['battery']['meters'][0]
        self.assertEqual((battery['value'], battery['percent'], battery['note']), ('5,000 mAh', 100, 'Highest in Phones'))
        other = {group['slug']: group for group in spec_groups(peer, [build(PHONE_SPECS)])}
        self.assertEqual(other['battery']['meters'][0]['note'], '#2 of 2 in Phones')
        self.assertEqual(other['battery']['meters'][0]['percent'], 80)


class ProductPageVisualTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Phones')
        self.phone = Product.objects.create(name='Galaxy Test', category=self.category, price=900,
                                            image='product_images/galaxy.jpg', specifications=PHONE_SPECS)

    def test_highlights_stage_and_spec_story_render(self):
        response = self.client.get(reverse('product_detail', args=[self.phone.pk]))
        self.assertContains(response, 'data-highlights')
        self.assertContains(response, 'class="gf-hl-chip"', count=6)
        self.assertContains(response, 'data-count="5000" data-unit=" mAh"')
        self.assertContains(response, '>5,000 mAh</b>')
        self.assertContains(response, 'data-story-group="camera"')
        self.assertContains(response, 'shop/product-visual.js')

    def test_colour_swatches_follow_the_variants(self):
        ProductVariant.objects.create(product=self.phone, name='Black 256GB', color='Black', storage='256GB', price=900, stock=2)
        ProductVariant.objects.create(product=self.phone, name='Black 512GB', color='Black', storage='512GB', price=1000, stock=2)
        pink = ProductVariant.objects.create(product=self.phone, name='Pink Gold 512GB', color='Pink Gold', storage='512GB', price=1100, stock=2,
                                             image='variant_images/pink.jpg')
        found = swatches(self.phone)
        self.assertEqual([swatch['name'] for swatch in found], ['Black', 'Pink Gold'])
        self.assertEqual(found[0]['glow1'], '#8b5cf6')  # neutral finish keeps the store glow
        self.assertEqual(found[1]['image'], '/media/variant_images/pink.jpg')
        response = self.client.get(reverse('product_detail', args=[self.phone.pk]))
        self.assertContains(response, f'data-variant="{pink.pk}"')
        self.assertContains(response, 'aria-label="Pink Gold, from ৳1,100"')

    def test_one_colour_shows_no_swatches(self):
        ProductVariant.objects.create(product=self.phone, name='Black 256GB', color='Black', storage='256GB', price=900, stock=2)
        self.assertEqual(swatches(self.phone), [])

    def test_product_without_specs_gets_a_solo_stage(self):
        plain = Product.objects.create(name='Plain', category=self.category, price=10, image='product_images/plain.jpg')
        response = self.client.get(reverse('product_detail', args=[plain.pk]))
        self.assertContains(response, 'gf-hl-stage--solo')
        self.assertNotContains(response, 'class="gf-hl-chip"')
        self.assertNotContains(response, 'data-story')

    def test_product_without_a_photo_has_no_stage(self):
        bare = Product.objects.create(name='Bare', category=self.category, price=10, specifications=PHONE_SPECS)
        response = self.client.get(reverse('product_detail', args=[bare.pk]))
        self.assertNotContains(response, 'data-highlights')
        self.assertContains(response, 'data-story-group="display"')
