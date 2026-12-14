"""Versioned links from the approved model hierarchy to retail-price executions."""
import hashlib
import io
import re
from collections import Counter, defaultdict

import openpyxl


def key(*parts):
    return hashlib.sha256('\x1f'.join(str(p or '').strip() for p in parts).encode()).hexdigest()[:24]


def fingerprint(item):
    # Neither price nor cell address identifies an execution across price updates.
    return key(item['sheet'], item['name'], item['variant'], item['price_label'])


def read_structure(blob, filename, baseline):
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        sheet = wb['Каталог и прайс']
        rows = list(sheet.iter_rows(min_row=7, max_col=8, values_only=True))
        if tuple(rows[0][:3]) != ('Категория', 'Подкатегория', 'Модель'):
            raise ValueError('Не найдены заголовки структуры каталога.')
        records, models = [], {}
        for number, row in enumerate(rows[1:], 8):
            category, subcategory, model, notes, candidates, price, currency, source = row
            if not model:
                continue
            match = re.fullmatch(r"'(.+)'!([A-Z]+\d+)", str(source or ''))
            if not match or currency != 'CNY':
                raise ValueError(f'Проверьте источник цены и валюту в строке {number}.')
            model_id = key(category, subcategory, model)
            service = 'Служебное пояснение' in str(notes) or 'Не назначать как базовую цену' in str(notes)
            record = {'row': number, 'model_id': model_id, 'category': str(category or ''),
                      'subcategory': str(subcategory or ''), 'model': str(model), 'notes': str(notes or ''),
                      'candidate_ids': str(candidates or ''), 'source_sheet': match[1], 'source_cell': match[2],
                      'reference_price': price, 'service': service}
            records.append(record)
            if not service:
                models[model_id] = {k: record[k] for k in ['model_id', 'category', 'subcategory', 'model']}
    finally:
        wb.close()
    by_address = defaultdict(list)
    for r in records:
        by_address[r['source_sheet'], r['source_cell']].append(r)
    counts = Counter(fingerprint(i) for i in baseline['items'])
    bindings, blocked, issues, uncertain = {}, {}, [], []
    for item in baseline['items']:
        matches = by_address[item['sheet'], item['cell']]
        if not matches:
            continue
        fp = fingerprint(item)
        if any(r['service'] for r in matches):
            blocked[fp] = 'Служебная строка. Не является самостоятельным товаром.'
            continue
        if len(matches) != 1 or counts[fp] != 1:
            uncertain.append(fp)
            issues.append({'sheet': item['sheet'], 'cell': item['cell'], 'reason': 'Неоднозначная связь модели и исполнения.'})
            continue
        r = matches[0]
        from importer import cents
        if r['reference_price'] is None or cents(r['reference_price']) != item['price_cny_cents']:
            uncertain.append(fp)
            issues.append({'sheet': item['sheet'], 'cell': item['cell'], 'reason': 'Цена структуры не совпадает с исходной версией прайса.'})
            continue
        bindings[fp] = r['model_id']
    return {'filename': filename, 'sha256': hashlib.sha256(blob).hexdigest(),
            'baseline_sha256': baseline['sha256'], 'models': list(models.values()), 'records': records,
            'bindings': bindings, 'blocked': blocked, 'uncertain': uncertain, 'issues': issues}


def apply_structure(parsed, structure, overrides=None, version=''):
    if not structure:
        return
    models = {m['model_id']: m for m in structure['models']}
    counts = Counter(fingerprint(i) for i in parsed['items'])
    bindings = structure['bindings'] | (overrides or {})
    stats = Counter()
    reviews = []
    for item in parsed['items']:
        fp = fingerprint(item)
        model_id = (overrides or {}).get('row:'+version+':'+item['id']) or (bindings.get(fp) if counts[fp] == 1 else None)
        for field in ['category', 'subcategory', 'model_id', 'catalog_model', 'structure_status', 'block_reason']:
            item.pop(field, None)
        if fp in structure['blocked']:
            item.update(structure_status='blocked', block_reason=structure['blocked'][fp])
        elif model_id in models:
            m = models[model_id]
            item.update(category=m['category'], subcategory=m['subcategory'], model_id=model_id,
                        catalog_model=m['model'], structure_status='linked')
        elif item['kind'] == 'option' and fp not in structure.get('uncertain', []):
            item.update(structure_status='option')
        else:
            item.update(structure_status='review')
            reviews.append({'sheet': item['sheet'], 'cell': item['cell'], 'reason': 'Требуется привязка исполнения к модели.'})
        stats[item['structure_status']] += 1
    parsed['structure_summary'] = {'filename': structure['filename'], 'sha256': structure['sha256'],
                                   'models': len(models), **dict(stats), 'reviews': reviews}


def model_tree(structure, catalog):
    if not structure:
        return []
    counts = Counter(i.get('model_id') for i in (catalog or {}).get('items', []) if i.get('structure_status') == 'linked')
    return [{**m, 'count': counts[m['model_id']]} for m in structure['models']]
