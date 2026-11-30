"""Test runner that renders templates without a collectstatic manifest."""
import logging

from django.conf import settings
from django.test.runner import DiscoverRunner
from django.test.utils import override_settings

PLAIN_STATIC_STORAGE = {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}
# Tests deliberately trigger CSRF failures, path traversal and 5xx responses.
# assertLogs() still works: it lowers the logger level inside its block.
QUIET_LOGGERS = ('django.request', 'django.security')


class StoreTestRunner(DiscoverRunner):
    # Production uses CompressedManifestStaticFilesStorage, whose {% static %}
    # lookups fail until collectstatic has written staticfiles.json. Tests that
    # exercise the manifest itself override STORAGES explicitly.
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._static_storage = override_settings(
            STORAGES={**settings.STORAGES, 'staticfiles': PLAIN_STATIC_STORAGE})
        self._static_storage.enable()
        self._log_levels = {name: logging.getLogger(name).level for name in QUIET_LOGGERS}
        for name in QUIET_LOGGERS:
            logging.getLogger(name).setLevel(logging.CRITICAL)

    def teardown_test_environment(self, **kwargs):
        for name, level in self._log_levels.items():
            logging.getLogger(name).setLevel(level)
        self._static_storage.disable()
        super().teardown_test_environment(**kwargs)
