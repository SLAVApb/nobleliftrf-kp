"""An isolated demonstration with fictional prices, clients and commercial terms."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

import openpyxl

from catalog_structure import read_structure
from importer import parse_price
from storage import Store

ROOT = Path(__file__).resolve().parent
DEMO_DIR = ROOT / 'demo-data'


def prepare_materials(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    pages = json.loads((ROOT / 'demo/materials.json').read_text('utf8'))['pages']
    (directory / 'media').mkdir(exist_ok=True)
    for page in pages:
        name = Path(page['photo']).name
        shutil.copyfile(ROOT / 'demo/media' / name, directory / 'media' / name)
    (directory / 'official.json').write_text(json.dumps({'pages':pages}, ensure_ascii=False), 'utf8')
    return pages


def prepare_demo():
    marker = DEMO_DIR / 'DEMO.json'
    if (DEMO_DIR / 'quotes.sqlite3').exists():
        if not marker.is_file():
            raise ValueError('В demo-data уже есть неизвестная база. Она не изменена. Выберите отдельную копию проекта для демонстрации.')
        return DEMO_DIR
    prepare_materials(DEMO_DIR)
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = 'Demo'
    sheet.append(['Демонстрационный прайс. Все цены вымышлены.'])
    sheet.append(['Model', 'Ne', 'Ap3 розница RMB (УТС не включен - 0 рублей)'])
    sheet.append(['AC20 — учебная комплектация', 10, 3000])
    sheet.append(['FE4P25N — учебная комплектация', 10, 80000])
    price = DEMO_DIR / 'demo-price.xlsx'
    wb.save(price)
    sheet['C3'] = 3200
    wb.save(DEMO_DIR / 'demo-price-new.xlsx')
    wb.close()
    catalog = openpyxl.Workbook()
    sheet = catalog.active
    sheet.title = 'Каталог и прайс'
    for _ in range(6):
        sheet.append(['Учебный каталог. Цены не являются коммерческим предложением.'])
    sheet.append(['Категория','Подкатегория','Модель','Параметры исполнения','Артикул / ID','Цена','Валюта','Источник цены'])
    sheet.append(['Тележки','Гидравлические','AC20','Учебное исполнение','',3000,'CNY',"'Demo'!C3"])
    sheet.append(['Погрузчики','Электрические','FE4P25N','Учебное исполнение','',80000,'CNY',"'Demo'!C4"])
    structure_file = DEMO_DIR / 'demo-structure.xlsx'
    catalog.save(structure_file)
    catalog.close()
    parsed = parse_price(price.read_bytes(), price.name)
    structure = read_structure(structure_file.read_bytes(), structure_file.name, parsed)
    store = Store(DEMO_DIR)
    with store.connect() as db:
        db.execute("INSERT INTO meta VALUES('structure',?)", (json.dumps(structure, ensure_ascii=False),))
    version = store.preview(parsed)['id']
    store.activate(version)
    profile = {'seller':'ООО «Демо-Поставщик»\nИНН 0000000000 · Вымышленные реквизиты',
               'manager':'Мария Примерова','contact':'+7 000 111-11-11',
               'manager_email':'demo@example.org','seller_site':'example.org',
               'pay':'Учебный пример: 100% предоплата','ship':'Демо: самовывоз',
               'valid':'Демонстрация — не оферта',
               'trust':'Пример локального расчёта.\nВсе цены и условия вымышлены.'}
    store.save_profile(profile)
    client = store.save_client({'name':'ООО «Демо-Склад»','person':'Алексей Примеров',
                                'mail':'client@example.org','phone':'+7 000 000-00-00'})
    product = store.search('AC20')['items'][0]
    quote = store.save_quote({'id':str(uuid.uuid4()),'revision':0,'client_id':client['id'],
        'fields':{**profile,'client':client['name'],'person':client['person'],'mail':client['mail'],
                  'phone':client['phone'],'date':'2026-12-14','num':'ДЕМО-0001',
                  'offer':'Учебное предложение. Цены, клиент и условия вымышлены; документ показывает работу приложения.'},
        'items':[{'product_id':product['id'],'catalog_version':version,'qty':2,'discount_bp':500,'uts_cents':0,
                  'photo':product['photo'],'description':'Учебный пример. Стоимость и условия вымышлены. '+product['description'][:320],
                  'source_url':product['source_url'],'source_title':product['source_title']}]})
    marker.write_text(json.dumps({'purpose':'fictional demonstration','schema':1,'quote_id':quote['id']}, ensure_ascii=False), 'utf8')
    return DEMO_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--no-server', action='store_true')
    args = parser.parse_args()
    directory = prepare_demo()
    print('Demo data:', directory)
    if not args.no_server:
        command = [sys.executable,str(ROOT/'app_server.py'),'--port','8770','--data-dir',str(directory)]
        if args.open:
            command.append('--open')
        raise SystemExit(subprocess.call(command, cwd=ROOT))


if __name__ == '__main__':
    main()
