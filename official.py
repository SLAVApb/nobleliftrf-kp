"""Read and cache public product material from the owner's chosen source."""
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit, quote
from urllib.request import Request, urlopen

from importer import clean, normalize

BASE = 'https://noblelift.com.ru'


class Node:
    def __init__(self, tag='', attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def text(self):
        return clean(' '.join(c.text() if isinstance(c, Node) else c for c in self.children))

    def walk(self):
        yield self
        for c in self.children:
            if isinstance(c, Node):
                yield from c.walk()

    def cls(self, name):
        return next((n for n in self.walk() if name in n.attrs.get('class', '').split()), None)


class Tree(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {'br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr', 'area', 'embed'}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def official_url(url, product=False):
    u = urlsplit(urljoin(BASE, url))
    if u.scheme != 'https' or u.hostname not in {'noblelift.com.ru', 'www.noblelift.com.ru'} or u.port or u.username:
        raise ValueError('Допустим только HTTPS-адрес noblelift.com.ru.')
    if product and not u.path.startswith('/catalog/'):
        raise ValueError('Укажите страницу товара в разделе /catalog/.')
    # www currently has a certificate for the apex hostname. Keep verification on.
    return BASE + quote(u.path, safe='/%')


def fetch(url, limit=8*1024*1024):
    url = official_url(url)
    with urlopen(Request(url, headers={'User-Agent': 'NobleLiftRF-LocalQuote/1.0'}), timeout=25) as response:
        official_url(response.url)
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Материал сайта превышает допустимый размер.')
    return data


def get_page(url, data_dir, refresh=False):
    url = official_url(url, product=True)
    cache = Path(data_dir) / 'source-cache'
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (hashlib.sha256(url.encode()).hexdigest() + '.html')
    if refresh or not path.exists():
        path.write_bytes(fetch(url))
    tree = Tree(path.read_text('utf8')).root
    title = tree.cls('preview-title-element')
    intro = tree.cls('description-element-text')
    gallery = tree.cls('gallery-img')
    if title is None or intro is None or gallery is None:
        return None
    title, intro = title.text(), intro.text()
    image = next((n.attrs.get('src') for n in gallery.walk() if n.tag == 'img' and n.attrs.get('src')), None)
    table_rows = []
    for row in tree.walk():
        if row.tag == 'tr':
            cells = [c.text() for c in row.children if isinstance(c, Node) and c.tag in {'td', 'th'}]
            if cells:
                table_rows.append(cells)
    model_row = next((r for r in table_rows if any(c.lower() == 'модель' for c in r)), [])
    models = [c for c in model_row if re.match(r'^[A-Za-zА-Яа-я][A-Za-zА-Яа-я0-9 .()/_-]*\d', c)]
    models += re.findall(r'\b[A-ZА-Я]{1,5}[0-9][A-ZА-Я0-9-]*\b', title)
    models = sorted(set(normalize(m) for m in models if len(normalize(m)) > 2))
    kind = 'Складское оборудование'
    for needle, label in [('ричтрак', 'Ричтрак'), ('штабелер', 'Штабелёр'), ('штабелёр', 'Штабелёр'),
                          ('погрузчик', 'Вилочный погрузчик'), ('сборщик', 'Комплектовщик заказов'),
                          ('тележ', 'Тележка для перемещения грузов'), ('убороч', 'Уборочная машина'),
                          ('поломо', 'Поломоечная машина'), ('стол', 'Подъёмный стол'), ('тягач', 'Тягач'),
                          ('платформ', 'Подъёмная платформа')]:
        if needle in intro.lower():
            kind = label
            break
    if 'электрич' in intro.lower():
        kind += ' с электрическим приводом'
    elif 'гидравлич' in intro.lower():
        kind += ' с гидравлическим подъёмом'
    descriptions = {}
    for model in models:
        summary = kind + '. Модель ' + model + '.'
        model_index = next((i for i, c in enumerate(model_row) if normalize(c) == model), None)
        if model_index is not None:
            facts = []
            for key, label in [('грузоподъемность', 'Грузоподъёмность'), ('тип привода', 'Привод')]:
                r = next((r for r in table_rows if any(key in c.lower().replace('ё', 'е') for c in r[:4])), None)
                # Rowspan category cells make data rows shorter on this site.
                # Product-value columns remain aligned at the right edge.
                offset = model_index - len(model_row)
                if r and len(r) >= -offset:
                    v = r[offset]
                    appropriate = bool(re.fullmatch(r'[\d\s.,/–-]+', v)) if key=='грузоподъемность' else bool(re.search(r'элект|дизел|ручн|бенз|газ', v, re.I))
                    if v and v not in {'-', '—'} and appropriate:
                        facts.append(label + ' — ' + v + (' кг' if key == 'грузоподъемность' else ''))
            if facts:
                summary += ' ' + '. '.join(facts) + '.'
        descriptions[model] = summary[:400]
    photo = ''
    if image:
        image_url = official_url(image)
        ext = Path(urlsplit(image_url).path).suffix.lower()
        if ext not in {'.png', '.jpg', '.jpeg', '.webp'}:
            image_url = None
        if image_url:
            media = Path(data_dir) / 'media'
            media.mkdir(parents=True, exist_ok=True)
            file = media / (hashlib.sha256(image_url.encode()).hexdigest()[:24] + ext)
            if not file.exists():
                file.write_bytes(fetch(image_url))
            photo = '/media/' + file.name
    return {'url': url, 'title': title, 'models': models, 'descriptions': descriptions,
            'description': kind + '. Серия ' + title + '.', 'photo': photo, 'photo_scope': 'series'}


def sync_all(data_dir):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    data_dir = Path(data_dir)
    catalog = fetch(BASE + '/catalog/').decode('utf8')
    urls = sorted(set(re.findall(r'href="(/catalog/[^"?#]+/)"', catalog)))
    records, errors = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(get_page, u, data_dir): u for u in urls}
        for future in as_completed(futures):
            try:
                item = future.result()
                if item:
                    records.append(item)
            except Exception as error:
                errors.append({'url': futures[future], 'error': str(error)[:150]})
    result = {'pages': sorted(records, key=lambda x: x['url']), 'errors': errors}
    (data_dir / 'official.json').write_text(json.dumps(result, ensure_ascii=False), 'utf8')
    return result


def match_material(item, pages):
    model = normalize(item['model'])
    if not model or item['kind'] == 'option':
        return {}
    matches = [p for p in pages if model in p['models']]
    if len(matches) != 1:
        return {'candidates': [{'url': p['url'], 'title': p['title']} for p in matches]}
    p = matches[0]
    return {'photo': p['photo'], 'description': p['descriptions'].get(model, p['description']),
            'source_url': p['url'], 'source_title': p['title'], 'photo_scope': 'series'}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-dir', default=str(Path(__file__).parent / 'data'))
    args = parser.parse_args()
    result = sync_all(args.data_dir)
    print('Official product pages', len(result['pages']), 'errors', len(result['errors']), flush=True)
