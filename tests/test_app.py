import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
import zipfile
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from importer import parse_price
from storage import Store
from catalog_structure import read_structure, apply_structure, model_tree


def workbook(rows):
    # Minimal synthetic XLSX fixture, no real commercial or customer data.
    def letter(i):
        return chr(65+i)
    cells = []
    for r, values in enumerate(rows, 1):
        row = []
        for c, value in enumerate(values):
            if value is None:
                continue
            coord = letter(c)+str(r)
            if isinstance(value, (int,float)):
                row.append(f'<c r="{coord}"><v>{value}</v></c>')
            else:
                row.append(f'<c r="{coord}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        cells.append(f'<row r="{r}">'+''.join(row)+'</row>')
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as archive:
        archive.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        archive.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Test" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:F'+str(len(rows))+'"/><sheetData>'+''.join(cells)+'</sheetData></worksheet>')
    return stream.getvalue()


def basic(price=100):
    return workbook([['Test'],['Model','Ne себестоимость','Ap3 розница RMB (УТС отдельно)'],['TEST20',10,price]])


def structure_book(rows):
    import openpyxl
    book=openpyxl.Workbook();sheet=book.active;sheet.title='Каталог и прайс'
    for _ in range(6):sheet.append(['Учебный пример'])
    sheet.append(['Категория','Подкатегория','Модель','Параметры исполнения','Артикул / ID','Цена','Валюта','Источник цены'])
    for row in rows:sheet.append(row)
    out=io.BytesIO();book.save(out);return out.getvalue()


class AppTests(unittest.TestCase):
    def test_structure_price_move_update_and_snapshot(self):
        baseline=parse_price(basic(),'old.xlsx')
        structure=read_structure(structure_book([['Учебная техника','Тележки','TEST20','Описание','ID кандидата: 42',100,'CNY',"'Test'!C3"]]),'structure.xlsx',baseline)
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            with store.connect() as db:db.execute("insert into meta values('structure',?)",(json.dumps(structure),))
            old=store.preview(baseline)['id'];store.activate(old)
            p=store.search()['items'][0]
            self.assertEqual(p['structure_status'],'linked');self.assertEqual(p['category'],'Учебная техника')
            saved=store.save_quote({'id':str(uuid.uuid4()),'revision':0,'fields':{'client':'Тест','date':'2026-12-14'},'items':[{'product_id':p['id'],'catalog_version':old,'qty':1,'discount_bp':0,'uts_cents':0,'description':'Тест','photo':''}]})
            # Cell C3 now contains another model; TEST20 moved to C4 and its price changed.
            moved=parse_price(workbook([['Test'],['Model','Ne себестоимость','Ap3 розница RMB (УТС отдельно)'],['TEST99',10,500],['TEST20',10,200]]),'new.xlsx')
            current=store.preview(moved)['id'];store.activate(current)
            selected=store.search(model_id=p['model_id'])['items']
            self.assertEqual(len(selected),1);self.assertEqual(selected[0]['cell'],'C4')
            self.assertEqual(selected[0]['price_rub_cents'],300000)
            self.assertEqual(store.get_quote(saved['id'])['totals']['total_cents'],150000)
            unknown=store.search('TEST99')['items'][0];self.assertEqual(unknown['structure_status'],'review')
            with self.assertRaises(ValueError):
                store.save_quote({'id':str(uuid.uuid4()),'fields':{},'items':[{'product_id':unknown['id'],'catalog_version':current,'qty':1,'discount_bp':0,'uts_cents':0}]})

    def test_structure_ambiguous_service_and_manual_binding(self):
        baseline=parse_price(basic(),'old.xlsx')
        records=[['Техника','','TEST20','','',100,'CNY',"'Test'!C3"],['Техника','','TEST21','','',100,'CNY',"'Test'!C3"]]
        structure=read_structure(structure_book(records),'structure.xlsx',baseline)
        apply_structure(baseline,structure)
        self.assertEqual(baseline['items'][0]['structure_status'],'review')
        with tempfile.TemporaryDirectory() as directory:
            s=Store(directory)
            with s.connect() as db:db.execute("insert into meta values('structure',?)",(json.dumps(structure),))
            version=s.preview(baseline)['id'];s.activate(version)
            p=s.search()['items'][0]
            s.assign_model(version,p['id'],structure['models'][0]['model_id'])
            self.assertEqual(s.search()['items'][0]['structure_status'],'linked')
            future=s.preview(parse_price(basic(200),'future.xlsx'))['id'];s.activate(future)
            self.assertEqual(s.search()['items'][0]['structure_status'],'linked')
        service=read_structure(structure_book([['Техника','','TEST20','Служебное пояснение, не самостоятельная модель','',100,'CNY',"'Test'!C3"]]),'service.xlsx',parse_price(basic(),'old.xlsx'))
        apply_structure(baseline,service)
        self.assertEqual(baseline['items'][0]['structure_status'],'blocked')

    def test_structure_unpriced_model_and_changed_specification(self):
        baseline=parse_price(basic(),'old.xlsx')
        structure=read_structure(structure_book([['Техника','','TEST20','','',100,'CNY',"'Test'!C3"],['Техника','','TEST30','','',None,'CNY',"'Test'!C9"]]),'structure.xlsx',baseline)
        modified=parse_price(workbook([['Test'],['Model','Ne себестоимость','Ap3 розница RMB (УТС отдельно)'],['TEST20 new battery',10,100]]),'new.xlsx')
        apply_structure(modified,structure)
        self.assertEqual(modified['items'][0]['structure_status'],'review')
        self.assertTrue(all(m['count']==0 for m in model_tree(structure,modified)))

    def test_duplicate_execution_confirmation_is_version_specific(self):
        blob=workbook([['Test'],['Model','Ne','Ap3 розница'],['TEST20',10,100],['TEST20',10,120]])
        parsed=parse_price(blob,'duplicates.xlsx')
        structure=read_structure(structure_book([['Техника','','TEST20','','',100,'CNY',"'Test'!C3"],['Техника','','TEST20','','',120,'CNY',"'Test'!C4"]]),'structure.xlsx',parsed)
        with tempfile.TemporaryDirectory() as directory:
            s=Store(directory)
            with s.connect() as db:db.execute("insert into meta values('structure',?)",(json.dumps(structure),))
            version=s.preview(parsed)['id'];s.activate(version)
            first=s.search()['items'][0]
            self.assertEqual(s.assign_model(version,first['id'],structure['models'][0]['model_id'])['scope'],'version')
            self.assertEqual([p['structure_status'] for p in s.search()['items']],['linked','review'])
            next_version=s.preview(parse_price(blob,'next.xlsx'))['id'];s.activate(next_version)
            self.assertEqual([p['structure_status'] for p in s.search()['items']],['review','review'])

    def test_import_only_retail(self):
        result=parse_price(basic(),'demo.xlsx')
        self.assertEqual(len(result['items']),1)
        self.assertEqual(result['items'][0]['price_rub_cents'],150000)
        self.assertIsNone(result['items'][0]['uts_cents'])

    def test_round_after_conversion(self):
        self.assertEqual(parse_price(basic(1.235),'demo.xlsx')['items'][0]['price_rub_cents'],1853)

    def test_multiple_variants_and_missing(self):
        blob=workbook([['Test'],['Model','Ne','Ap3 розница','Ap3 розница Li-Ion'],['TEST20',10,100,120],['TEST30',11,0,'по запросу']])
        result=parse_price(blob,'demo.xlsx')
        self.assertEqual(len(result['items']),2)
        self.assertNotEqual(result['items'][0]['id'],result['items'][1]['id'])
        self.assertEqual(len(result['issues']),2)

    def test_merged_model_and_different_options_header(self):
        blob=workbook([['Test'],['Model','Lift height','Ne','Ap3 розница RMB (УТС не включен - 500 рублей)'],['TEST20','3000 mm',10,100],[None,'4000 mm',10,120],['Options','Ne','Ap3 розница'],['Test option',10,20]])
        result=parse_price(blob,'demo.xlsx')
        self.assertEqual(len(result['items']),3)
        self.assertIn('TEST20',result['items'][1]['name'])
        self.assertIn('4000 mm',result['items'][1]['name'])
        self.assertEqual(result['items'][0]['uts_cents'],50000)
        self.assertEqual(result['items'][2]['kind'],'option')
        self.assertEqual(result['items'][2]['uts_cents'],0)

    def test_broken_file(self):
        with self.assertRaises(ValueError):
            parse_price(b'bad','demo.xlsx')

    def test_attachment_after_mast_rows_is_not_a_forklift(self):
        blob=workbook([['Test'],['Model','Lift height','Ne','Ap3 розница RMB (УТС не включен - 500 рублей)'],
                       ['TEST20','Two-stage mast 3000mm',10,100],
                       [None,'Three stage FFL 4500mm',10,120],
                       [None,'Integrated side shifter w/o pipe&valve',10,20],
                       [None,'3rd pipe&valve for duplex mast',10,30]])
        result=parse_price(blob,'demo.xlsx')['items']
        self.assertEqual([p['kind'] for p in result],['equipment','equipment','option','option'])
        self.assertEqual(result[2]['name'],'Integrated side shifter w/o pipe&valve')
        self.assertNotIn('TEST20',result[2]['name'])
        self.assertEqual(result[2]['uts_cents'],0)
        self.assertEqual(result[2]['price_rub_cents'],30000)
        self.assertEqual(result[0]['uts_cents'],50000)

    def test_mast_word_is_not_model_suffix(self):
        result=parse_price(workbook([['Test'],['Model','Ne','Ap3 розница'],['PS16LTriplex 4300 mm',10,100]]),'demo.xlsx')
        self.assertEqual(result['items'][0]['model'],'PS16L')
        self.assertIn('Triplex',result['items'][0]['name'])

    def test_explicit_model_with_full_specification_is_equipment(self):
        blob=workbook([['Test'],['Model','Lift height','Ne','Ap3 розница RMB (УТС не включен - 500 рублей)'],
                       ['TEST25-45 2WD','2.5T, 2WD, 4.5m lift height, integrative sideshifter',10,100]])
        item=parse_price(blob,'demo.xlsx')['items'][0]
        self.assertEqual(item['kind'],'equipment')
        self.assertEqual(item['model'],'TEST25-45')
        self.assertTrue(item['name'].startswith('TEST25-45 2WD · '))
        self.assertEqual(item['uts_cents'],50000)

    def test_saved_snapshot_replacement_restart_copy_conflict(self):
        with tempfile.TemporaryDirectory() as directory:
            s=Store(directory)
            version=s.preview(parse_price(basic(),'old.xlsx'))['id'];s.activate(version)
            p=s.search()['items'][0]
            client=s.save_client({'name':'ООО Тест','mail':'test@example.org'})
            s.save_profile({'seller':'Учебный продавец'})
            q={'id':str(uuid.uuid4()),'revision':0,'client_id':client['id'],'fields':{'client':'ООО Тест','date':'2026-12-14'},'items':[{'product_id':p['id'],'catalog_version':version,'qty':2,'discount_bp':1000,'uts_cents':50000,'description':'Учебный товар','photo':''}]}
            saved=s.save_quote(q)
            self.assertEqual(saved['totals']['goods_cents'],270000)
            self.assertEqual(saved['totals']['total_cents'],370000)
            self.assertEqual(saved['totals']['vat_cents'],48689)
            new=s.preview(parse_price(basic(200),'new.xlsx'))['id'];s.activate(new)
            s=Store(directory)
            self.assertEqual(s.search()['items'][0]['price_rub_cents'],300000)
            old=s.get_quote(saved['id'])
            self.assertEqual(old['items'][0]['price_rub_cents'],150000)
            self.assertEqual(old['totals']['total_cents'],370000)
            old['items'][0]['price_rub_cents']=1
            resaved=s.save_quote(old)
            self.assertEqual(resaved['items'][0]['price_rub_cents'],150000)
            with self.assertRaises(ValueError):s.save_quote(old)
            copy=json.loads(json.dumps(resaved));copy.update(id=str(uuid.uuid4()),revision=0);copy['fields']['num']=''
            copied=s.save_quote(copy)
            self.assertNotEqual(copied['fields']['num'],resaved['fields']['num'])
            self.assertEqual(len(s.state()['quotes']),2)
            self.assertEqual(len(s.state()['clients']),1)
            self.assertEqual(s.state()['profile']['seller'],'Учебный продавец')
            with self.assertRaises(ValueError):parse_price(b'bad','new.xlsx')
            self.assertEqual(s.catalog()['id'],new)


if __name__=='__main__':
    unittest.main()
