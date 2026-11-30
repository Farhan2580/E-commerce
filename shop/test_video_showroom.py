from io import BytesIO
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

from cloudinary.exceptions import NotFound
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .catalog_transfer import fields_for
from .cloudinary_storage import CloudinaryMediaStorage
from .models import Banner, Category, Product, StoreSettings, validate_video_file, youtube_id


def clip(name='clip.mp4', data=b'\x00\x00\x00\x18ftypmp42'):
    return SimpleUploadedFile(name, data, 'video/mp4')


class YouTubeLinkTests(SimpleTestCase):
    def test_reads_the_video_id_from_every_common_link_shape(self):
        for url in ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://youtube.com/watch?v=dQw4w9WgXcQ&t=10',
                    'https://m.youtube.com/watch?v=dQw4w9WgXcQ', 'https://youtu.be/dQw4w9WgXcQ?si=share',
                    'https://www.youtube.com/shorts/dQw4w9WgXcQ', 'https://www.youtube.com/embed/dQw4w9WgXcQ',
                    'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ']:
            with self.subTest(url=url):
                self.assertEqual(youtube_id(url), 'dQw4w9WgXcQ')

    def test_rejects_other_sites_plain_http_and_malformed_ids(self):
        for url in ['https://vimeo.com/123456', 'http://youtu.be/dQw4w9WgXcQ', 'https://youtube.com/watch?v=short',
                    'https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ', 'https://youtu.be/dQw4w9WgXcQ"><script>',
                    'https://www.youtube.com/channel/dQw4w9WgXcQ', '']:
            with self.subTest(url=url):
                self.assertEqual(youtube_id(url), '')


class VideoFileValidationTests(TestCase):
    def test_accepts_mp4_and_webm_and_rejects_other_formats(self):
        validate_video_file(clip('launch.mp4'))
        validate_video_file(clip('launch.WEBM'))
        for name in ['launch.mov', 'launch.gif', 'launch.mp4.exe']:
            with self.subTest(name=name), self.assertRaises(ValidationError):
                validate_video_file(clip(name))

    def test_rejects_new_uploads_over_the_size_limit(self):
        with patch('shop.models.VIDEO_MAX_BYTES', 10):
            with self.assertRaisesMessage(ValidationError, 'larger than 50 MB'):
                validate_video_file(clip(data=b'x' * 11))
            validate_video_file(clip(data=b'x' * 10))

    def test_editing_a_product_does_not_reread_its_saved_video(self):
        category = Category.objects.create(name='Saved video')
        product = Product.objects.create(name='Saved', category=category, price=10, video='product_videos/missing.mp4')
        product.full_clean()  # The file is absent; only a new upload is measured.

    def test_youtube_field_rejects_non_youtube_links(self):
        category = Category.objects.create(name='Links')
        product = Product(name='Linked', category=category, price=10, video_url='https://vimeo.com/123456')
        with self.assertRaises(ValidationError) as caught:
            product.full_clean()
        self.assertIn('video_url', caught.exception.message_dict)


class ShowroomTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Showroom')

    def product(self, name, image=True, **fields):
        return Product.objects.create(name=name, category=self.category, price=1000,
                                      image=f'product_images/{name}.jpg' if image else '', **fields)

    def test_featured_photographed_products_lead_and_newest_fill_the_ring(self):
        older = self.product('older')
        featured = self.product('featured', featured=True)
        newest = self.product('newest')
        self.product('no-photo', image=False)
        response = self.client.get(reverse('home'))
        self.assertEqual(response.context['showroom_products'], [featured, newest, older])
        self.assertContains(response, 'data-showroom')
        self.assertContains(response, 'shop/showroom.css')
        self.assertContains(response, 'shop/showroom.js')
        self.assertContains(response, 'data-name="featured"')
        self.assertNotContains(response, 'data-name="no-photo"')
        self.assertContains(response, f'href="{reverse("product_detail", args=[featured.pk])}" data-showroom-link')

    def test_showroom_is_left_out_with_fewer_than_three_products(self):
        self.product('one')
        self.product('two')
        response = self.client.get(reverse('home'))
        self.assertEqual(response.context['showroom_products'], [])
        self.assertNotContains(response, 'data-showroom')
        self.assertNotContains(response, 'shop/showroom.css')

    def test_ring_is_capped_at_ten_products(self):
        for number in range(12):
            self.product(f'item-{number}')
        self.assertEqual(len(self.client.get(reverse('home')).context['showroom_products']), 10)

    def test_background_video_is_deferred_until_shown(self):
        for name in ['a', 'b', 'c']:
            self.product(name)
        response = self.client.get(reverse('home'))
        self.assertNotContains(response, 'gf-showroom-video')
        store = StoreSettings.objects.get_or_create(pk=1)[0]
        store.showroom_video = 'showroom_videos/loop.webm'
        store.save()
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'gf-showroom--video')
        self.assertContains(response, 'data-src="/media/showroom_videos/loop.webm" type="video/webm"')
        self.assertContains(response, 'preload="none"')


class BannerAndProductVideoTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Videos')
        self.product = Product.objects.create(name='Phone', category=self.category, price=500,
                                              image='product_images/phone.jpg')

    def test_banner_video_plays_in_place_of_the_image_with_the_image_as_poster(self):
        Banner.objects.create(title='Launch', image='banners/launch.jpg', video='banner_videos/launch.mp4')
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'gf-banner-upload gf-banner-video')
        self.assertContains(response, 'poster="/media/banners/launch.jpg"')
        self.assertContains(response, 'data-src="/media/banner_videos/launch.mp4" type="video/mp4"')
        self.assertNotContains(response, 'alt="Launch"')

    def test_banner_without_video_keeps_its_image(self):
        Banner.objects.create(title='Still', image='banners/still.jpg')
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'alt="Still"')
        self.assertNotContains(response, 'gf-banner-video')

    def test_product_page_shows_an_uploaded_video_with_controls(self):
        self.product.video = 'product_videos/unboxing.mp4'
        self.product.video_url = 'https://youtu.be/dQw4w9WgXcQ'
        self.product.save()
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertContains(response, '<video controls playsinline preload="metadata"')
        self.assertContains(response, '<source src="/media/product_videos/unboxing.mp4" type="video/mp4">')
        self.assertNotContains(response, 'data-youtube=')

    def test_product_page_shows_a_youtube_link_until_played(self):
        self.product.video_url = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
        self.product.save()
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertContains(response, 'href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"')
        self.assertContains(response, 'data-youtube="dQw4w9WgXcQ"')
        self.assertContains(response, 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg')
        self.assertNotContains(response, '<iframe')

    def test_product_without_video_has_no_video_block(self):
        response = self.client.get(reverse('product_detail', args=[self.product.pk]))
        self.assertNotContains(response, 'gf-product-video')

    def test_admin_forms_offer_the_video_fields(self):
        self.client.force_login(User.objects.create_superuser('video-admin', 'admin@example.test', 'test-password'))
        product_page = self.client.get(reverse('admin:shop_product_change', args=[self.product.pk]))
        self.assertContains(product_page, 'name="video"')
        self.assertContains(product_page, 'name="video_url"')
        self.assertContains(self.client.get(reverse('admin:shop_banner_add')), 'name="video"')
        StoreSettings.objects.get_or_create(pk=1)
        self.assertContains(self.client.get(reverse('admin:shop_storesettings_change', args=[1])), 'name="showroom_video"')

    def test_catalog_transfer_leaves_video_files_out_of_the_bundle(self):
        fields = fields_for(Product)
        self.assertIn('image', fields)
        self.assertIn('video_url', fields)
        self.assertNotIn('video', fields)
        self.assertNotIn('video', fields_for(Banner))


class CloudinaryVideoTests(SimpleTestCase):
    def setUp(self):
        self.storage = CloudinaryMediaStorage(cloud_name='fixture-cloud', api_key='fixture', api_secret='fixture')
        self.assets = {}
        self.upload = patch('cloudinary.uploader.upload', side_effect=self.upload_asset).start()
        patch('shop.cloudinary_storage.urlopen', side_effect=self.download).start()
        patch('cloudinary.api.resource', side_effect=NotFound('fixture missing')).start()
        self.addCleanup(patch.stopall)

    def upload_asset(self, content, **options):
        self.assets[options['public_id']] = (content.read(), options['resource_type'])
        return {'public_id': options['public_id'], 'version': 1, 'existing': False}

    def download(self, url, **kwargs):
        kind, path = urlsplit(url).path.split('/')[2], urlsplit(url).path.split('/upload/', 1)[1].split('/', 1)[1]
        data, uploaded_as = self.assets[path]
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {'Content-Type': f'{uploaded_as}/mp4' if kind == uploaded_as else 'text/html'}
        response.read.side_effect = BytesIO(data).read
        return response

    def test_videos_upload_and_deliver_as_cloudinary_video_assets(self):
        name = self.storage.save('product_videos/unboxing.mp4', ContentFile(b'video bytes'))
        self.assertEqual(self.upload.call_args.kwargs['resource_type'], 'video')
        self.assertIn('/fixture-cloud/video/upload/', self.storage.url(name))
        self.assertIn('/fixture-cloud/image/upload/', self.storage.url('product_images/phone.jpg'))
