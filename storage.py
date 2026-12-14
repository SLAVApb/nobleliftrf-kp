import json
from pathlib import Path
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from official import match_material
from catalog_structure import apply_structure, fingerprint, model_tree


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def text(value, maximum=400, required=False):
    if not isinstance(value, str):
        raise ValueError('Ожидается текстовое значение.')
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise ValueError(f'Текст должен содержать от {1 if required else 0} до {maximum} символов.')
    return value


def integer(value, minimum, maximum, nullable=False):
    if value is None and nullable:
        return None
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('Недопустимое числовое значение.')
    return value


def calculate(lines):
    goods = uts = savings = 0
    complete = True
    calculated = []
    for row in lines:
        base = row['price_rub_cents'] * row['qty']
        amount = (base * (10000 - row['discount_bp']) + 5000) // 10000
        fee = row['uts_cents']
        complete &= fee is not None
        fee_total = (fee or 0) * row['qty']
        goods += amount
        savings += base - amount
        uts += fee_total
        if goods+savings+uts > 9007199254740991:
            raise ValueError('Сумма превышает поддерживаемую точность. Разделите позиции на несколько КП.')
        calculated.append({**row, 'amount_cents': amount, 'uts_total_cents': fee_total})
    return {'items': calculated, 'goods_cents': goods, 'uts_cents': uts,
            'total_cents': goods + uts, 'vat_cents': (goods * 22 + 61) // 122,
            'savings_cents': savings, 'complete': bool(lines) and bool(complete)}


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'quotes.sqlite3'
        with self.connect() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS catalogs(id TEXT PRIMARY KEY,filename TEXT NOT NULL,sha TEXT NOT NULL,
                created TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 0,payload TEXT NOT NULL);
              CREATE UNIQUE INDEX IF NOT EXISTS one_active ON catalogs(active) WHERE active=1;
              CREATE TABLE IF NOT EXISTS clients(id TEXT PRIMARY KEY,payload TEXT NOT NULL,updated TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS quotes(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,
                number TEXT UNIQUE,revision INTEGER NOT NULL,payload TEXT NOT NULL,updated TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS revisions(quote_id TEXT NOT NULL,revision INTEGER NOT NULL,
                payload TEXT NOT NULL,created TEXT NOT NULL,PRIMARY KEY(quote_id,revision));
            ''')
            version = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if version and version[0] != '1':
                raise ValueError('Неизвестная версия базы. Запуск остановлен.')
            db.execute("INSERT OR IGNORE INTO meta VALUES('schema_version','1')")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def pages(self):
        path = self.directory / 'official.json'
        return json.loads(path.read_text('utf8')).get('pages', []) if path.exists() else []

    def structure(self):
        with self.connect() as db:
            record = db.execute("SELECT value FROM meta WHERE key='structure'").fetchone()
        return json.loads(record[0]) if record else None

    def link_structure(self, parsed, version):
        with self.connect() as db:
            record = db.execute("SELECT value FROM meta WHERE key='structure_bindings'").fetchone()
        apply_structure(parsed, self.structure(), json.loads(record[0]) if record else {}, version)

    def assign_model(self, version, product_id, model_id):
        catalog = self.catalog(version)
        structure = self.structure()
        if not catalog or not structure or model_id not in {m['model_id'] for m in structure['models']}:
            raise ValueError('Модель или версия каталога не найдена.')
        item = next((p for p in catalog['items'] if p['id'] == product_id), None)
        if not item or item.get('structure_status') == 'blocked':
            raise ValueError('Служебную или отсутствующую строку нельзя связать с моделью.')
        fp = fingerprint(item)
        unique = sum(fingerprint(p) == fp for p in catalog['items']) == 1
        with self.connect() as db:
            record = db.execute("SELECT value FROM meta WHERE key='structure_bindings'").fetchone()
            bindings = json.loads(record[0]) if record else {}
            bindings[fp if unique else 'row:'+version+':'+product_id] = model_id
            apply_structure(catalog, structure, bindings, version)
            db.execute("INSERT INTO meta VALUES('structure_bindings',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (encode(bindings),))
            db.execute('UPDATE catalogs SET payload=? WHERE id=?', (encode(catalog), version))
        return {'ok': True, 'scope': 'future' if unique else 'version'}

    def preview(self, parsed):
        identifier = str(uuid.uuid4())
        self.link_structure(parsed, identifier)
        pages = self.pages()
        with self.connect() as db:
            saved = db.execute("SELECT value FROM meta WHERE key='materials'").fetchone()
            materials = json.loads(saved[0]) if saved else {}
        for item in parsed['items']:
            item.update(match_material(item, pages))
            if item['model'] in materials:
                item.update(materials[item['model']])
        with self.connect() as db:
            db.execute('INSERT INTO catalogs VALUES(?,?,?,?,?,?)',
                       (identifier, parsed['filename'], parsed['sha256'], now(), 0, encode(parsed)))
        return self.catalog_summary(identifier, parsed)

    def catalog_summary(self, identifier, parsed):
        return {k: parsed[k] for k in ['filename','count','sheets','issues','sha256']} | {
            'id': identifier, 'with_materials': sum(bool(i.get('photo')) for i in parsed['items']),
            'examples': parsed['items'][:5], 'structure': parsed.get('structure_summary')}

    def activate(self, identifier):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT id FROM catalogs WHERE id=?', (identifier,)).fetchone():
                raise ValueError('Прайс не найден. Загрузите файл заново.')
            db.execute('UPDATE catalogs SET active=0 WHERE active=1')
            db.execute('UPDATE catalogs SET active=1 WHERE id=?', (identifier,))
        return self.state()

    def catalog(self, identifier=None):
        with self.connect() as db:
            record = db.execute('SELECT * FROM catalogs WHERE id=?' if identifier else
                                'SELECT * FROM catalogs WHERE active=1', (identifier,) if identifier else ()).fetchone()
        if not record:
            return None
        return {'id': record['id'], 'created': record['created'], **json.loads(record['payload'])}

    def state(self):
        active = self.catalog()
        with self.connect() as db:
            profile = db.execute("SELECT value FROM meta WHERE key='profile'").fetchone()
            clients = [json.loads(r['payload']) for r in db.execute('SELECT payload FROM clients ORDER BY updated DESC')]
            quotes = []
            for r in db.execute('SELECT id,number,revision,payload,updated FROM quotes ORDER BY updated DESC LIMIT 500'):
                q = json.loads(r['payload'])
                quotes.append({'id': r['id'], 'number': r['number'], 'revision': r['revision'], 'updated': r['updated'],
                               'client': q['fields'].get('client', ''), 'total_cents': q['totals']['total_cents'],
                               'complete': q['totals']['complete']})
        return {'profile': json.loads(profile[0]) if profile else {}, 'clients': clients, 'quotes': quotes,
                'catalog': self.catalog_summary(active['id'], active) | {'created': active['created']} if active else None,
                'official_pages': len(self.pages()), 'models': model_tree(self.structure(), active)}

    def search(self, query='', sheet='', kind='', offset=0, category='', model_id='', review=False):
        catalog = self.catalog()
        if not catalog:
            return {'items': [], 'count': 0, 'version': None}
        words = query.lower().split()
        result = [p for p in catalog['items'] if (not sheet or p['sheet'] == sheet) and (not kind or p['kind'] == kind)
                  and (not category or p.get('category') == category) and (not model_id or p.get('model_id') == model_id)
                  and (not review or p.get('structure_status') in ['review', 'blocked'])
                  and all(w in (p['name']+' '+p['variant']+' '+p['model']+' '+p.get('catalog_model','')).lower() for w in words)]
        return {'items': result[offset:offset+60], 'count': len(result), 'version': catalog['id']}

    def product(self, version, product_id):
        catalog = self.catalog(version)
        p = next((p for p in catalog['items'] if p['id'] == product_id), None) if catalog else None
        if p is None:
            raise ValueError('Позиция исходного прайса не найдена.')
        return p

    def validate_quote(self, payload):
        fields = payload.get('fields', {})
        if not isinstance(fields, dict):
            raise ValueError('Поля КП должны быть объектом.')
        limits = {'client': 200, 'person': 120, 'mail': 200, 'phone': 80, 'num': 80, 'date': 10,
                  'pay': 400, 'ship': 400, 'valid': 200, 'manager': 120, 'contact': 300, 'seller': 1000,
                  'seller_brand': 120, 'manager_email': 200, 'seller_site': 200, 'offer': 400, 'trust': 600}
        fields = {k: text(fields.get(k, ''), maximum=v) for k, v in limits.items()}
        if fields['date']:
            datetime.strptime(fields['date'], '%Y-%m-%d')
        source_items = payload.get('items', [])
        if not isinstance(source_items, list) or len(source_items) > 100:
            raise ValueError('В КП допускается не более 100 позиций.')
        versions, rows = {}, []
        for row in source_items:
            version = text(row.get('catalog_version', ''), 80, True)
            if version not in versions:
                catalog = self.catalog(version)
                if not catalog:
                    raise ValueError('Версия прайса не найдена.')
                versions[version] = {p['id']: p for p in catalog['items']}
            product_id = text(row.get('product_id', ''), 80, True)
            p = versions[version].get(product_id)
            if not p:
                raise ValueError('Товар отсутствует в указанной версии прайса.')
            if p.get('structure_status') in ['review','blocked']:
                raise ValueError('Сначала подтвердите связь исполнения с моделью. Служебные строки в КП не добавляются.')
            photo = text(row.get('photo', ''), 200)
            if photo and (not re.fullmatch(r'/media/[a-f0-9]{24}\.(?:png|jpe?g|webp)', photo) or
                          not (self.directory / 'media' / Path(photo).name).is_file()):
                raise ValueError('Изображение отсутствует в локальном кэше.')
            source_url = text(row.get('source_url', ''), 1000)
            if source_url and not source_url.startswith('https://noblelift.com.ru/catalog/'):
                raise ValueError('Укажите источник на noblelift.com.ru.')
            rows.append({'product_id': product_id, 'catalog_version': version,
                         'name': p['name'], 'model': p['model'], 'variant': p['variant'],
                         'sheet': p['sheet'], 'cell': p['cell'], 'kind': p['kind'],
                         'category': p.get('category',''), 'catalog_model': p.get('catalog_model',''),
                         'price_cny_cents': p['price_cny_cents'], 'price_cny': p.get('price_cny', str(p['price_cny_cents']/100)), 'price_rub_cents': p['price_rub_cents'],
                         'qty': integer(row.get('qty'), 1, 999),
                         'discount_bp': integer(row.get('discount_bp'), 0, 10000),
                         'uts_cents': integer(row.get('uts_cents'), 0, 9999999999, nullable=True),
                         'description': text(row.get('description', ''), 400), 'photo': photo,
                         'source_url': source_url, 'source_title': text(row.get('source_title', ''), 300),
                         'photo_scope': 'series'})
        totals = calculate(rows)
        totals['complete'] &= bool(all(fields[k] for k in ['client','date','seller','pay','ship','valid','manager','contact']) and rows and
                                   all(p['description'] and (p['photo'] or p['kind']=='option') for p in rows))
        return {'schema_version': 1, 'currency': 'RUB', 'exchange_rate': 15, 'vat_rate': 22,
                'uts_vat': False, 'fields': fields, 'items': totals.pop('items'), 'totals': totals,
                'client_id': text(payload.get('client_id', ''), 80), 'external_refs': {}}

    def save_quote(self, payload):
        q = self.validate_quote(payload)
        identifier = text(payload.get('id', ''), 80, True)
        revision = integer(payload.get('revision', 0), 0, 100000)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM quotes WHERE id=?', (identifier,)).fetchone()
            if (old and old['revision'] != revision) or (not old and revision):
                raise ValueError('КП изменено в другом окне. Откройте свежую версию из истории.')
            if not old:
                cur = db.execute('INSERT INTO quotes(id,revision,payload,updated) VALUES(?,0,?,?)', (identifier, '{}', now()))
                number = q['fields']['num'] or f'КП-{cur.lastrowid:05d}'
            else:
                number = q['fields']['num'] or old['number']
            q.update(id=identifier, revision=revision+1, updated=now())
            q['fields']['num'] = number
            data = encode(q)
            try:
                db.execute('UPDATE quotes SET number=?,revision=?,payload=?,updated=? WHERE id=?',
                           (number, revision+1, data, now(), identifier))
            except sqlite3.IntegrityError:
                raise ValueError('Этот номер уже занят другим КП.') from None
            db.execute('INSERT INTO revisions VALUES(?,?,?,?)', (identifier, revision+1, data, now()))
        return q

    def get_quote(self, identifier):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM quotes WHERE id=?', (identifier,)).fetchone()
        if row is None:
            raise ValueError('КП не найдено.')
        return json.loads(row[0])

    def save_client(self, payload):
        identifier = text(payload.get('id', ''), 80) or str(uuid.uuid4())
        result = {'id': identifier, 'name': text(payload.get('name', ''), 200, True),
                  'person': text(payload.get('person', ''), 120), 'mail': text(payload.get('mail', ''), 200),
                  'phone': text(payload.get('phone', ''), 80), 'external_refs': {}}
        with self.connect() as db:
            db.execute('INSERT INTO clients VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated=excluded.updated',
                       (identifier, encode(result), now()))
        return result

    def save_profile(self, payload):
        result = {k: text(payload.get(k, ''), 1000 if k=='seller' else 400)
                  for k in ['seller','manager','contact','pay','ship','valid','seller_brand','manager_email','seller_site']}
        result['trust'] = text(payload.get('trust',''), 600)
        with self.connect() as db:
            db.execute("INSERT INTO meta VALUES('profile',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (encode(result),))
        return result

    def assign_material(self, version, product_id, page):
        catalog = self.catalog(version)
        p = next((p for p in catalog['items'] if p['id']==product_id), None) if catalog else None
        if not p:
            raise ValueError('Товар не найден.')
        from importer import normalize
        material = {'photo': page['photo'], 'description': page['descriptions'].get(normalize(p['model']), page['description'])[:400],
                    'source_url': page['url'], 'source_title': page['title'], 'photo_scope': 'series'}
        for item in catalog['items']:
            if item['id']==product_id or (p['model'] and item['model']==p['model']):
                item.update(material)
        with self.connect() as db:
            saved = db.execute("SELECT value FROM meta WHERE key='materials'").fetchone()
            materials = json.loads(saved[0]) if saved else {}
            if p['model']:
                materials[p['model']] = material
            db.execute("INSERT INTO meta VALUES('materials',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (encode(materials),))
            db.execute('UPDATE catalogs SET payload=? WHERE id=?', (encode(catalog), version))
        return material
