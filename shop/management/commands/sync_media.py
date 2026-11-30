"""Upload every referenced photo or video that the shared media storage lacks.

Run locally with the live site's Cloudinary settings in .env: anything uploaded
while the local site still saved to the media folder is copied to the exact key
the live site looks for. Existing files are never overwritten and database
records are never changed, so the command is safe to repeat."""
import hashlib
from pathlib import Path, PurePosixPath

from django.apps import apps
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db.models import FileField


def referenced_files():
    """{name: [(model, pk, field)]} for every non-empty file field in the shop."""
    names = {}
    for model in apps.get_app_config('shop').get_models():
        for field in model._meta.fields:
            if not isinstance(field, FileField):
                continue
            rows = model.objects.exclude(**{field.name: ''}).exclude(**{field.name: None}).values_list('pk', field.name)
            for pk, name in rows:
                names.setdefault(name, []).append((model.__name__, pk, field.name))
    return names


class Command(BaseCommand):
    help = 'Copy referenced photos and videos missing from Cloudinary (or S3) from the local media folder.'

    def add_arguments(self, parser):
        parser.add_argument('--source', default=str(settings.MEDIA_ROOT), help='Folder holding the original files (default: MEDIA_ROOT).')
        parser.add_argument('--dry-run', action='store_true', help='Only report what would be uploaded.')

    def handle(self, *args, **options):
        if settings.MEDIA_STORAGE not in {'cloudinary', 's3'}:
            raise CommandError('MEDIA_STORAGE is "filesystem", so there is nothing to sync. Put the live site\'s Cloudinary '
                               'settings in .env (see .env.example), then run this again.')
        source = Path(options['source']).resolve()
        if not source.is_dir():
            raise CommandError(f'Media folder not found: {source}')
        counts = {'present': 0, 'uploaded': 0, 'would_upload': 0, 'missing_locally': 0, 'failed': 0}
        for name, uses in sorted(referenced_files().items()):
            where = ', '.join(f'{model} {pk} {field}' for model, pk, field in uses)
            path = (source / name).resolve()
            if '\\' in name or PurePosixPath(name).is_absolute() or not path.is_relative_to(source):
                self.stderr.write(f'  skipped unsafe name {name!r} ({where})')
                counts['failed'] += 1
                continue
            try:
                if default_storage.exists(name):
                    counts['present'] += 1
                    continue
            except Exception as exc:  # Provider errors may contain request details.
                self.stderr.write(f'  could not check {name}: {type(exc).__name__}')
                counts['failed'] += 1
                continue
            if not path.is_file():
                self.stdout.write(f'  missing everywhere: {name} ({where}); upload it again in admin')
                counts['missing_locally'] += 1
                continue
            if options['dry_run']:
                self.stdout.write(f'  would upload: {name}')
                counts['would_upload'] += 1
                continue
            try:
                with path.open('rb') as body:
                    if hasattr(default_storage, 'transfer_original'):
                        digest = hashlib.sha256(path.read_bytes()).hexdigest()
                        result = default_storage.transfer_original(name, body, digest)
                    else:
                        default_storage.save(name, body)
                        result = 'uploaded'
            except Exception as exc:
                self.stderr.write(f'  upload failed for {name}: {type(exc).__name__}')
                counts['failed'] += 1
                continue
            if result in {'uploaded', 'existing_identical'}:
                self.stdout.write(f'  uploaded: {name}')
                counts['uploaded'] += 1
            else:
                self.stderr.write(f'  not uploaded ({result}): {name}')
                counts['failed'] += 1
        summary = ', '.join(f'{value} {key.replace("_", " ")}' for key, value in counts.items() if value)
        self.stdout.write(f'Media sync: {summary or "no referenced files"}.')
        if counts['failed']:
            raise CommandError('Some files could not be synced; see the lines above.')
