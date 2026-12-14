"""Prepare/reseed only the isolated fictional browser fixture, never the working DB."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_app import workbook, structure_book
from importer import parse_price
from storage import Store
from catalog_structure import read_structure
from demo import prepare_materials

folder = ROOT / 'verification/catalog-v2-runtime'
folder.mkdir(parents=True, exist_ok=True)
page = prepare_materials(folder)[0]
# A fictional model and local cached photo exercise the material pipeline only.
page.update(title='Учебный источник фото', models=['TEST14QC'], description='Учебный товар для проверки макета.', descriptions={})
(folder / 'official.json').write_text(json.dumps({'pages':[page]}, ensure_ascii=False), 'utf8')
(folder / 'media').mkdir(exist_ok=True)
name = 'TEST14QC Two stage 3000, pneumatic tyres (black), fork length 1070 mm, Comfort package: headlights, brake light, reversing lamp, flasher, audible back-up alarm, left and right rear view mirror, side of battery replacement, parking brake (foot operated), adjustable steering column.'
header = ['Model','Ne','Ap3 розница Li-Ion Capacity/Charger 51,2V/277AH-48V/100A (УТС не включен - 0 рублей)']
parsed = parse_price(workbook([['Test'],header,[name,10,145200],['TEST30',10,300]]),'baseline.xlsx')
(folder / 'new.xlsx').write_bytes(workbook([['Test'],header,['TEST99',10,999],[name,10,146000],['TEST30 new battery',10,350]]))
structure = read_structure(structure_book([
    ['Учебная техника','Электрические','TEST14QC','','',145200,'CNY',"'Test'!C3"],
    ['Учебная техника','Электрические','TEST30','','',300,'CNY',"'Test'!C4"],
    ['Учебная техника','Электрические','TEST50','','',None,'CNY',"'Test'!C9"]]), 'teaching-structure.xlsx', parsed)
s = Store(folder)
with s.connect() as db:
    db.execute("INSERT OR REPLACE INTO meta VALUES('structure',?)", (json.dumps(structure),))
    db.execute("DELETE FROM meta WHERE key='structure_bindings'")
s.activate(s.preview(parsed)['id'])
print('Prepared fictional catalog in verification/catalog-v2-runtime')
