"""Read retail variants from NobleLift XLSX. Never evaluate spreadsheet formulas."""
import hashlib
import io
import re
import zipfile
from xml.etree import ElementTree
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import openpyxl


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def normalize(value):
    return re.sub(r'[^A-Z0-9]', '', clean(value).upper().translate(str.maketrans('АСВЕНКМОРТХ', 'ACBEHKMOPTX')))


def cents(value, multiplier=1):
    try:
        number = Decimal(str(value).replace('\xa0', '').replace(' ', '').replace(',', '.').replace('¥', '').replace('￥', ''))
        if not number.is_finite() or number < 0 or number > 1000000000:
            raise ValueError('Недопустимая сумма')
        return int((number * multiplier * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError('Ожидается неотрицательная денежная сумма') from None


def parse_price(blob, filename):
    if not filename.lower().endswith('.xlsx'):
        raise ValueError('Выберите прайс в формате .xlsx.')
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 60 * 1024 * 1024:
                raise ValueError('Слишком большой распакованный Excel (более 60 МБ).')
            for entry in archive.namelist():
                if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', entry):
                    with archive.open(entry) as stream:
                        for _, node in ElementTree.iterparse(stream, events=('end',)):
                            if node.tag.endswith('}c'):
                                coord = re.match(r'[A-Z]+', node.get('r','A1'))[0]
                                if openpyxl.utils.column_index_from_string(coord)>128 and any(c.text for c in node.iter() if c.tag.endswith(('}v','}t','}f'))):
                                    raise ValueError('Найдены данные правее столбца DX. Формат прайса требует настройки импорта, текущий каталог сохранён.')
                                node.clear()
        workbook = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise ValueError('Файл не является читаемой книгой Excel.') from None
    rows, issues, sheets, labels = [], [], [], set()
    try:
        for sheet in workbook:
            if sheet.title.lower() == 'content':
                continue
            if sheet.max_row > 10000:
                raise ValueError('Лист содержит более 10 000 строк. Уберите лишние строки.')
            # The supplied workbook has styled empty columns up to RDS. Only actual
            # populated input columns (up to 128) are part of the supported template.
            data = list(sheet.iter_rows(max_col=min(sheet.max_column, 128)))
            header_row = next((i for i, row in enumerate(data[:10]) if any(
                re.search(r'розниц|ррц|ap3|ар3', clean(c.value), re.I) for c in row)), None)
            if header_row is None:
                issues.append({'sheet': sheet.title, 'cell': '', 'reason': 'Не найдены колонки розничной цены. Лист пропущен.'})
                continue
            headers = [clean(c.value) for c in data[header_row]]
            price_columns = [i for i, h in enumerate(headers) if re.search(r'розниц|ррц|ap3|ар3', h, re.I)
                             and not re.search(r'себестоим|дилер', h, re.I)]
            name_col = next((i for i, h in enumerate(headers) if re.search(r'model|наименование', h, re.I)), 0)
            counts = 0
            group = ''
            base_name = ''
            option_section = False
            separate_height = name_col == 0 and 'height' in headers[1].lower()
            for row in data[header_row + 1:]:
                new_columns = [i for i, c in enumerate(row) if re.search(r'розниц|ррц|ap3|ар3', clean(c.value), re.I)
                               and not re.search(r'себестоим|дилер', clean(c.value), re.I)]
                if new_columns:
                    # Several sheets contain an options table with a different layout.
                    headers = [clean(c.value) for c in row]
                    price_columns = new_columns
                    name_col = 0
                    option_section = True
                    separate_height = False
                    continue
                raw_name = clean(row[name_col].value)
                row_is_option = False
                if name_col and clean(row[0].value):
                    group = clean(row[0].value)
                if separate_height:
                    if raw_name:
                        base_name = raw_name
                    height = clean(row[1].value)
                    if height:
                        # Below the mast rows, the same columns contain attachments
                        # and accessories without an "Optional" prefix. Never carry
                        # the complete forklift name or its UTS onto those rows.
                        is_mast = re.match(r'^(?:(?:[TТ]wo|[TТ]hree|2|3)[-\s]*stage|simplex\b|duplex\b|triplex\b|single[-\s]*stage|\d{3,5}\s*(?:mm|мм)\s*$)', height, re.I)
                        # Telescopic handlers put a complete specification here
                        # and repeat an explicit model in column A on each row.
                        named_model = re.match(r'^[A-Za-zА-Яа-я][A-Za-zА-Яа-я\d_./-]*\d', raw_name)
                        configuration = bool(is_mast or named_model)
                        row_is_option = not configuration
                        raw_name = (base_name + ' · ' + height) if configuration else height
                        if row_is_option:
                            group = base_name
                elif not raw_name and name_col and clean(row[0].value):
                    raw_name = clean(row[0].value)
                for col in price_columns:
                    cell = row[col]
                    if cell.value is None:
                        continue
                    if not raw_name:
                        issues.append({'sheet': sheet.title, 'cell': cell.coordinate, 'reason': 'Есть цена без наименования.'})
                        continue
                    if re.search(r'розниц|ap3|ар3|ррц', raw_name, re.I):
                        continue
                    try:
                        price = cents(cell.value)
                        if price == 0:
                            raise ValueError('Нулевая цена')
                    except ValueError:
                        issues.append({'sheet': sheet.title, 'cell': cell.coordinate, 'reason': 'Нет положительной числовой цены. Если это формула, пересохраните файл в Excel.'})
                        continue
                    header = headers[col]
                    labels.add(header)
                    match = re.match(r'([A-Za-zА-Яа-я][A-Za-zА-Яа-я\d_./-]*\d[A-Za-zА-Яа-я\d_./-]*)', raw_name)
                    model = match.group(1).rstrip('.,') if match else ''
                    model = re.sub(r'(?:Duplex|Triplex)$', '', model, flags=re.I)
                    option = row_is_option or option_section or not model or bool(re.search(r'^optional|^option|^increase|^ffl\b|^fork\b', raw_name, re.I))
                    variant = re.sub(r'(?i)ap3|ар3|ррц|розница|rmb|с НДС\s*20%|^[-\s]+', '', header).strip(' -') or 'Стандартная комплектация'
                    variant = re.sub(r'\(?УТС.*|БЕЗ УЧЕТА УТС.*', '', variant, flags=re.I).strip(' -()') or 'Стандартная комплектация'
                    # Preserve the selected battery's own specification, not another column's value.
                    for j, h in enumerate(headers):
                        battery = re.search(r'(lead.acid battery\s*[12]|li.ion\s*[123])', h, re.I)
                        if battery and not re.search(r'ne\b|ap3|розниц|ррц', h, re.I) and re.search(re.escape(battery.group(1)), header, re.I):
                            spec = clean(row[j].value)
                            if spec:
                                variant += ' · ' + spec
                    uts_match = re.search(r'УТС[^\d]*([\d\s]+(?:[,.]\d{1,2})?)\s*руб', header, re.I)
                    uts = 0 if option else (cents(uts_match.group(1)) if uts_match else None)
                    identity = '|'.join([sheet.title, raw_name, header])
                    rows.append({'id': hashlib.sha256(identity.encode()).hexdigest()[:24],
                        'model': model, 'name': raw_name, 'variant': variant, 'group': group,
                        'sheet': sheet.title, 'cell': cell.coordinate, 'price_label': header,
                        'price_cny_cents': price, 'price_cny': clean(cell.value).replace('¥', '').replace('￥', '').strip(),
                        'price_rub_cents': cents(cell.value, 15), 'uts_cents': uts,
                        'kind': 'option' if option else 'equipment'})
                    counts += 1
            sheets.append({'sheet': sheet.title, 'count': counts,
                           'columns': [openpyxl.utils.get_column_letter(i+1) for i in price_columns]})
    finally:
        workbook.close()
    if not rows:
        raise ValueError('В книге не найдены позиции с розничной ценой. Текущий каталог сохранён.')
    # Identical labels can occur on different rows. Keep source-cell provenance and
    # flag conflicting duplicates instead of silently overwriting one of them.
    seen = {}
    for row in rows:
        if row['id'] in seen:
            seen[row['id']]['warning'] = 'Повтор наименования и варианта. Сверьте исполнение по ячейке прайса.'
            row['warning'] = 'Повтор наименования и варианта. Сверьте исполнение по ячейке прайса.'
            row['id'] += '-' + row['cell']
            issues.append({'sheet': row['sheet'], 'cell': row['cell'], 'reason': 'Повтор наименования и варианта. Сверьте исполнение перед выбором.'})
        seen[row['id']] = row
    return {'filename': filename, 'sha256': hashlib.sha256(blob).hexdigest(), 'items': rows,
            'sheets': sheets, 'issues': issues, 'count': len(rows), 'price_labels': sorted(labels)}
