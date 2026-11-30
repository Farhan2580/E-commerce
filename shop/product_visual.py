"""Product page visualization: key-spec highlights, grouped specifications with
comparison meters, and colour swatches, all derived from data the store already
keeps (the specifications JSON and product variants). Nothing is invented: a
highlight or meter only appears when a value can be read from the specs."""
import re

INCH = re.compile(r'(\d+(?:\.\d+)?)\s*(?:inch(?:es)?|in\b|["″])', re.I)
HERTZ = re.compile(r'(\d+)\s*Hz', re.I)
MAH = re.compile(r'(\d[\d,]*)\s*mAh', re.I)
MEGAPIXEL = re.compile(r'(\d+(?:\.\d+)?)\s*MP', re.I)
WATT = re.compile(r'(\d+(?:\.\d+)?)\s*W\b', re.I)
GIGABYTE = re.compile(r'(\d+(?:\.\d+)?)\s*(TB|GB)\b', re.I)
IP_RATING = re.compile(r'\bIP[0-9X]{2}\b', re.I)
WEIGHT = re.compile(r'(\d+(?:\.\d+)?)\s*(kg|g)\b', re.I)


def _specs(product):
    specs = product.specifications if isinstance(product.specifications, dict) else {}
    return {str(key).strip(): str(value).strip() for key, value in specs.items() if str(value).strip()}


def _has_word(key, word):
    """Word-start match, so "ram" finds "RAM" but not "Frame"."""
    return re.search(r'(?<![a-z])' + re.escape(word), key.lower()) is not None


def _find(specs, *words, exclude=()):
    """The (key, value) for the earliest-listed word that any key contains, so
    "display size" wins over a "Display Type" key listed first."""
    for word in words:
        for key, value in specs.items():
            if _has_word(key, word) and not any(_has_word(key, other) for other in exclude):
                return key, value
    return None, ''


def _number(text):
    return float(text.replace(',', ''))


def _gigabytes(text):
    values = [_number(size) * (1024 if unit.upper() == 'TB' else 1) for size, unit in GIGABYTE.findall(text)]
    return max(values) if values else None


def _size_label(gigabytes):
    return f'{gigabytes / 1024:g}TB' if gigabytes >= 1024 else f'{gigabytes:g}GB'


# Each metric reads one comparable number; used by highlights and meters alike.
def metric_screen(specs):
    _, value = _find(specs, 'display size', 'screen size', 'display', 'screen', exclude=('resolution', 'protection'))
    match = INCH.search(value) or INCH.search(' '.join(v for k, v in specs.items() if 'display' in k.lower() or 'screen' in k.lower()))
    return float(match.group(1)) if match else None


def metric_refresh(specs):
    _, value = _find(specs, 'refresh')
    match = HERTZ.search(value) or HERTZ.search(' '.join(v for k, v in specs.items() if 'display' in k.lower() or 'screen' in k.lower()))
    return int(match.group(1)) if match else None


def metric_battery(specs):
    _, value = _find(specs, 'battery')
    match = MAH.search(value)
    return int(_number(match.group(1))) if match else None


def metric_camera(specs):
    _, value = _find(specs, 'main camera', 'rear camera', 'back camera', 'camera', exclude=('selfie', 'front', 'video'))
    values = [float(found) for found in MEGAPIXEL.findall(value)]
    return max(values) if values else None


def metric_charging(specs):
    _, value = _find(specs, 'charging')
    values = [float(found) for found in WATT.findall(value)]
    return max(values) if values else None


def metric_ram(specs):
    _, value = _find(specs, 'ram')
    if not value:
        _, memory = _find(specs, 'memory')
        found = re.findall(r'(\d+)\s*GB\s*RAM', memory, re.I)
        return max(int(size) for size in found) if found else None
    return _gigabytes(value)


def metric_storage(specs):
    _, value = _find(specs, 'storage', 'memory', 'rom', exclude=('ram',))
    cleaned = re.sub(r'\d+\s*GB\s*RAM', '', value, flags=re.I)
    return _gigabytes(cleaned)


METRICS = {
    'screen': (metric_screen, lambda v: f'{v:g}″', 'Screen size'),
    'refresh': (metric_refresh, lambda v: f'{v}Hz', 'Refresh rate'),
    'battery': (metric_battery, lambda v: f'{v:,} mAh', 'Battery'),
    'camera': (metric_camera, lambda v: f'{v:g}MP', 'Main camera'),
    'charging': (metric_charging, lambda v: f'{v:g}W', 'Charging'),
    'ram': (metric_ram, lambda v: _size_label(v) if v >= 1 else f'{v}GB', 'RAM'),
    'storage': (metric_storage, _size_label, 'Max storage'),
}


def _short(text, limit=28):
    text = text.split(',')[0].split('|')[0].strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def highlights(product, limit=6):
    """Up to six key specs as {value, number, unit, decimals, label, icon}; number
    drives the count-up animation and is None for text values."""
    specs = _specs(product)
    found = []

    def add(value, label, icon, number=None, unit='', decimals=0):
        found.append({'value': value, 'label': label, 'icon': icon, 'number': number, 'unit': unit, 'decimals': decimals})

    screen = metric_screen(specs)
    if screen:
        _, kind = _find(specs, 'display type', 'panel', 'display technology')
        add(f'{screen:g}″', f'{_short(kind)} display' if kind else 'display', 'screen', screen, '″', 1 if screen % 1 else 0)
    refresh = metric_refresh(specs)
    if refresh:
        add(f'{refresh}Hz', 'refresh rate', 'bolt', refresh, 'Hz')
    battery = metric_battery(specs)
    if battery:
        charging = metric_charging(specs)
        add(f'{battery:,} mAh', f'battery, {charging:g}W charging' if charging else 'battery', 'battery', battery, ' mAh')
    camera = metric_camera(specs)
    if camera:
        _, lens = _find(specs, 'main camera', 'rear camera', 'camera', exclude=('selfie', 'front', 'video'))
        setup = next((word for word in ('Quad', 'Triple', 'Dual', 'Penta') if lens.lower().startswith(word.lower())), '')
        add(f'{camera:g}MP', f'{setup.lower()} main camera'.strip() if setup else 'main camera', 'camera', camera, 'MP')
    key, chip = _find(specs, 'chipset', 'processor', 'cpu')
    if chip and not re.fullmatch(r'(octa|hexa|quad|dual)[- ]core', chip.strip(), re.I):
        add(_short(chip, 30), 'chipset' if 'chipset' in key.lower() else 'processor', 'chip')
    rating = next((match.group(0).upper() for match in map(IP_RATING.search, specs.values()) if match), '')
    if rating:
        add(rating, 'dust and water resistant', 'shield')
    _, resolution = _find(specs, 'resolution')
    if resolution and not screen:
        named = re.search(r'\b(8K|4K|QHD\+?|FHD\+?|Full HD|HD)\b', resolution, re.I)
        add(named.group(1).upper().replace('FULL HD', 'Full HD') if named else _short(resolution, 18), 'resolution', 'screen')
    ram = metric_ram(specs)
    if ram:
        add(_size_label(ram), 'RAM', 'memory', ram if ram < 1024 else None, 'GB')
    storage = metric_storage(specs)
    if storage:
        add(_size_label(storage), 'storage', 'storage')
    _, graphics = _find(specs, 'graphics', 'gpu')
    if graphics:
        add(_short(graphics, 26), 'graphics', 'chip')
    _, weight = _find(specs, 'weight')
    if weight and WEIGHT.search(weight):
        amount, unit = WEIGHT.search(weight).groups()
        add(f'{amount} {unit}', 'weight', 'weight')
    unique, seen = [], set()
    for item in found:
        if item['value'] not in seen:
            seen.add(item['value'])
            unique.append(item)
    return unique[:limit]


# Groups show in this order. Matching checks Camera first, so "Main Camera Video"
# is a camera spec while a TV's "Video" is a display spec; "Display Protection"
# lands in Display before Build. Anything unmatched goes to "More details".
GROUPS = [
    ('display', 'Display', ('display', 'screen', 'resolution', 'refresh', 'hdr', 'brightness', 'panel', 'video', 'picture')),
    ('camera', 'Camera', ('camera', 'selfie', 'lens')),
    ('performance', 'Performance', ('chipset', 'processor', 'cpu', 'gpu', 'graphics', 'ram', 'memory', 'storage', 'rom', 'os', 'operating', 'motherboard')),
    ('battery', 'Battery & charging', ('battery', 'charging', 'power', 'adapter')),
    ('build', 'Build & design', ('dimension', 'weight', 'build', 'material', 'body', 'casing', 'colour', 'color', 'protection')),
    ('connectivity', 'Connectivity', ('network', 'sim', 'wi-fi', 'wifi', 'bluetooth', 'nfc', 'usb', 'port', 'hdmi', 'rf', 'ethernet', 'lan', 'connectivity', 'gps')),
    ('sound', 'Sound', ('sound', 'speaker', 'audio')),
]
MATCH_ORDER = ['camera'] + [slug for slug, _, _ in GROUPS if slug != 'camera']
GROUP_WORDS = {slug: words for slug, _, words in GROUPS}
GROUP_METRICS = {'display': ('screen', 'refresh'), 'performance': ('ram', 'storage'), 'camera': ('camera',), 'battery': ('battery', 'charging')}


def spec_groups(product, peers=()):
    """Specifications sorted into titled groups, each with comparison meters for
    the numbers that at least two products in the same category report."""
    specs = _specs(product)
    buckets = {slug: [] for slug, _, _ in GROUPS}
    more = []
    for key, value in specs.items():
        slug = next((slug for slug in MATCH_ORDER if any(_has_word(key, word) for word in GROUP_WORDS[slug])), None)
        (buckets[slug] if slug else more).append((key, value))
    meters = comparison_meters(product, peers)
    # Without a battery, the power group is about mains power, not charging.
    titles = {slug: title for slug, title, _ in GROUPS}
    if not any(_has_word(key, 'battery') or _has_word(key, 'charging') for key, _ in buckets['battery']):
        titles['battery'] = 'Power'
    groups = [{'slug': slug, 'title': titles[slug], 'rows': buckets[slug],
               'icon': 'power' if titles[slug] == 'Power' else slug,
               'meters': [meters[name] for name in GROUP_METRICS.get(slug, ()) if name in meters]}
              for slug, title, _ in GROUPS if buckets[slug]]
    if more:
        groups.append({'slug': 'more', 'title': 'More details', 'rows': more, 'meters': [], 'icon': 'more'})
    return groups


def comparison_meters(product, peers):
    """{metric: {label, value, percent, note}} against the best value among the
    product and its category peers. Skipped unless two or more report it."""
    own = _specs(product)
    result = {}
    category = getattr(product.category, 'name', 'this category')
    for name, (read, show, label) in METRICS.items():
        value = read(own)
        if value is None:
            continue
        values = [value] + [found for found in (read(_specs(peer)) for peer in peers) if found is not None]
        if len(values) < 2 or not max(values):
            continue
        best = max(values)
        rank = sorted(values, reverse=True).index(value) + 1
        result[name] = {'label': label, 'value': show(value), 'percent': max(6, round(value / best * 100)),
                        'note': f'Highest in {category}' if rank == 1 else f'#{rank} of {len(values)} in {category}'}
    return result


# Colour names to swatch colours; neutral finishes keep the store's own glow.
COLOURS = [
    ('black', '#1f2937'), ('graphite', '#374151'), ('space', '#334155'), ('night', '#1e293b'), ('midnight', '#1e293b'),
    ('white', '#f8fafc'), ('silver', '#cbd5e1'), ('grey', '#9ca3af'), ('gray', '#9ca3af'), ('titanium', '#a8a29e'),
    ('natural', '#d6d3d1'), ('desert', '#d6b98c'), ('cream', '#f5ecd7'), ('pink', '#f2b8c6'), ('rose', '#f4a3b5'),
    ('gold', '#e7c27d'), ('blue', '#60a5fa'), ('navy', '#1e3a8a'), ('teal', '#14b8a6'), ('green', '#4ade80'),
    ('mint', '#a7f3d0'), ('purple', '#a78bfa'), ('violet', '#8b5cf6'), ('lavender', '#c4b5fd'), ('red', '#ef4444'),
    ('orange', '#fb923c'), ('yellow', '#facc15'), ('coral', '#fb7185'), ('bronze', '#b45309'), ('copper', '#c2410c'),
]
NEUTRAL = ('#1f2937', '#374151', '#334155', '#1e293b', '#f8fafc', '#cbd5e1', '#9ca3af', '#a8a29e', '#d6d3d1', '#f5ecd7')
DEFAULT_GLOW = ('#8b5cf6', '#f472b6')


def colour_for(name):
    lowered = (name or '').lower()
    return next((hex_value for word, hex_value in COLOURS if word in lowered), '#94a3b8')


def swatches(product):
    """One swatch per distinct colour: its first option, photo, price and glow."""
    result, seen = [], set()
    for variant in product.variants.all():
        name = (variant.color or '').strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        dot = colour_for(name)
        glow = DEFAULT_GLOW if dot in NEUTRAL or dot == '#94a3b8' else (dot, '#fb923c' if dot != '#fb923c' else '#f472b6')
        details = ', '.join(part for part in (name, variant.storage) if part)
        result.append({'variant': variant.pk, 'name': name, 'dot': dot, 'glow1': glow[0], 'glow2': glow[1],
                       'image': variant.image.url if variant.image else (product.image.url if product.image else ''),
                       'label': details, 'price': variant.price})
    return result if len(result) > 1 else []


def visual_context(product, peers, initial_variant=None):
    """Everything the product page's highlights stage and spec story need. The
    active swatch follows the option the purchase form starts on."""
    items = highlights(product)
    half = (len(items) + 1) // 2
    colours = swatches(product)
    chosen = (initial_variant.color or '').lower() if initial_variant is not None else ''
    active = next((swatch for swatch in colours if swatch['name'].lower() == chosen), colours[0] if colours else None)
    for swatch in colours:
        swatch['active'] = swatch is active
    return {'highlights_left': items[:half], 'highlights_right': items[half:], 'spec_groups': spec_groups(product, peers),
            'swatches': colours, 'active_swatch': active,
            'stage_image': active['image'] if active and active['image'] else (product.image.url if product.image else '')}
