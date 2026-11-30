#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    # The local development server serves uploaded media explicitly, even with
    # debug pages disabled. WSGI/ASGI and all other commands keep base settings.
    default_settings = ('djangoProject13.development' if len(sys.argv) > 1 and sys.argv[1] == 'runserver'
                        else 'djangoProject13.settings')
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', default_settings)
    # Local only: the git-ignored .env can point uploads at the live site's
    # Cloudinary storage (see .env.example). Skipped on Render and for tests.
    from pathlib import Path
    from djangoProject13.configuration import load_local_env
    load_local_env(Path(__file__).resolve().parent, os.environ, sys.argv[1] if len(sys.argv) > 1 else None)
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
