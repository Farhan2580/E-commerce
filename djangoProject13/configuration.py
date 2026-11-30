"""Environment-backed database selection shared by settings and tests."""
from pathlib import Path

import dj_database_url


def database_configuration(environment, base_dir):
    url = environment.get('DATABASE_URL', '').strip()
    # The previous deployment ignored DATABASE_URL. Do not silently switch its
    # database during an automatic code deploy before its data has been backed up.
    if url and environment.get('DATABASE_USE_URL', '0') == '1':
        return dj_database_url.parse(
            url, conn_max_age=600, conn_health_checks=True,
            ssl_require=environment.get('DATABASE_SSL_REQUIRE', '1') == '1',
        )
    return {'ENGINE': 'django.db.backends.sqlite3', 'NAME': Path(base_dir) / 'db.sqlite3'}


def read_env_file(path):
    """KEY=VALUE pairs from a local .env file; blank lines and # comments are
    skipped and surrounding quotes removed. Returns {} when the file is absent."""
    values = {}
    try:
        lines = Path(path).read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip().removeprefix('export ').strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_local_env(base_dir, environment, command=None):
    """Local manage.py commands read the git-ignored .env so uploads made in the
    IDE go to the same media storage as the live site. Real environment variables
    always win; Render (no .env, RENDER=true) and the test suite never read it,
    so tests keep using throwaway local media."""
    if environment.get('RENDER') == 'true' or command == 'test':
        return []
    loaded = []
    for key, value in read_env_file(Path(base_dir) / '.env').items():
        if key not in environment:
            environment[key] = value
            loaded.append(key)
    return loaded
