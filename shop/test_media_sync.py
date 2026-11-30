from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from djangoProject13.configuration import load_local_env, read_env_file
from .models import Brand, Category, Product


class LocalEnvTests(SimpleTestCase):
    def write_env(self, directory, text):
        Path(directory, '.env').write_text(text, encoding='utf-8')

    def test_reads_pairs_skipping_comments_and_quotes(self):
        with TemporaryDirectory() as directory:
            self.write_env(directory, '# note\n\nMEDIA_STORAGE=cloudinary\nexport CLOUDINARY_CLOUD_NAME="demo-cloud"\nCLOUDINARY_API_KEY=\'123\'\nbroken line\n')
            self.assertEqual(read_env_file(Path(directory, '.env')),
                             {'MEDIA_STORAGE': 'cloudinary', 'CLOUDINARY_CLOUD_NAME': 'demo-cloud', 'CLOUDINARY_API_KEY': '123'})
            self.assertEqual(read_env_file(Path(directory, 'missing.env')), {})

    def test_real_environment_variables_win(self):
        with TemporaryDirectory() as directory:
            self.write_env(directory, 'MEDIA_STORAGE=cloudinary\nCLOUDINARY_CLOUD_NAME=from-file\n')
            environment = {'CLOUDINARY_CLOUD_NAME': 'from-shell'}
            self.assertEqual(load_local_env(directory, environment, 'runserver'), ['MEDIA_STORAGE'])
            self.assertEqual(environment, {'CLOUDINARY_CLOUD_NAME': 'from-shell', 'MEDIA_STORAGE': 'cloudinary'})

    def test_tests_and_render_never_read_the_file(self):
        with TemporaryDirectory() as directory:
            self.write_env(directory, 'MEDIA_STORAGE=cloudinary\n')
            environment = {}
            self.assertEqual(load_local_env(directory, environment, 'test'), [])
            render = {'RENDER': 'true'}
            self.assertEqual(load_local_env(directory, render, 'runserver'), [])
            self.assertEqual((environment, render), ({}, {'RENDER': 'true'}))


class SyncMediaTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        (root / 'product_images').mkdir()
        (root / 'product_images' / 'local-only.jpg').write_bytes(b'photo bytes')
        (root / 'product_images' / 'already-online.jpg').write_bytes(b'online bytes')
        category = Category.objects.create(name='Sync')
        Product.objects.create(name='Local only', category=category, price=1, image='product_images/local-only.jpg')
        Product.objects.create(name='Online', category=category, price=1, image='product_images/already-online.jpg')
        Brand.objects.create(name='Lost', logo='brands/lost.png')
        self.storage = MagicMock()
        self.storage.exists.side_effect = lambda name: name == 'product_images/already-online.jpg'
        self.storage.transfer_original.return_value = 'uploaded'
        patcher = patch('shop.management.commands.sync_media.default_storage', self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_sync(self, *args):
        output = StringIO()
        with override_settings(MEDIA_STORAGE='cloudinary', MEDIA_ROOT=self.directory.name):
            call_command('sync_media', *args, stdout=output, stderr=StringIO())
        return output.getvalue()

    def test_uploads_only_files_the_storage_lacks(self):
        output = self.run_sync()
        uploaded = [call.args[0] for call in self.storage.transfer_original.call_args_list]
        self.assertEqual(uploaded, ['product_images/local-only.jpg'])
        self.assertIn('uploaded: product_images/local-only.jpg', output)
        self.assertIn('missing everywhere: brands/lost.png (Brand', output)
        self.assertIn('Media sync: 1 present, 1 uploaded, 1 missing locally.', output)

    def test_dry_run_uploads_nothing(self):
        output = self.run_sync('--dry-run')
        self.storage.transfer_original.assert_not_called()
        self.assertIn('would upload: product_images/local-only.jpg', output)

    def test_failed_upload_is_reported(self):
        self.storage.transfer_original.return_value = 'conflict_not_overwritten'
        with self.assertRaisesMessage(CommandError, 'could not be synced'):
            self.run_sync()

    def test_filesystem_storage_explains_what_to_set(self):
        with override_settings(MEDIA_STORAGE='filesystem'), self.assertRaisesMessage(CommandError, '.env.example'):
            call_command('sync_media', stdout=StringIO())
