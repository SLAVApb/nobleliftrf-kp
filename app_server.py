"""Local-only API. Run with start.cmd. Public hosting requires a separate deployment stage."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import re
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser
from contextlib import closing
from urllib.request import urlopen

from importer import parse_price
from official import get_page
from storage import Store
from pdf_export import export_pdf

ROOT = Path(__file__).resolve().parent
API = '/api/v1'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Do not log request bodies, client names, document content or search terms.
        pass

    def output(self, data, status=200, content_type='application/json; charset=utf-8'):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode('utf8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def check_host(self):
        if self.headers.get('Host') not in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}:
            self.output({'error': 'Недопустимый адрес приложения.'}, 403)
            return False
        return True

    def do_GET(self):
        if not self.check_host():
            return
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        path = unquote(parsed.path)
        store = self.server.store
        try:
            if path == API + '/state':
                return self.output({**store.state(), 'token': self.server.token})
            if path == API + '/catalog':
                return self.output(store.search(query.get('q',[''])[0][:300], query.get('sheet',[''])[0], query.get('kind',[''])[0],
                                               max(0, int(query.get('offset',['0'])[0])), query.get('category',[''])[0],
                                               query.get('model',[''])[0], query.get('review',[''])[0] == '1'))
            if path.startswith(API + '/quotes/'):
                return self.output(store.get_quote(path.rsplit('/',1)[1]))
            if path == API + '/official':
                return self.output({'pages': [{k: p[k] for k in ['url','title','models','photo']} for p in store.pages()]})
            if path == API + '/health':
                return self.output({'ok': True, 'application': 'NobleLiftRF-KP', 'api_version': 1})
            public = {'/': 'index.html', '/index.html':'index.html', '/app.js':'app.js', '/prototype.css':'prototype.css',
                      '/app.css':'app.css', '/logo.png':'logo.png', '/document.js':'document.js'}
            target = ROOT / public[path] if path in public else None
            if re.fullmatch(r'/media/[a-f0-9]{24}\.(?:png|jpe?g|webp)', path):
                target = store.directory / 'media' / path.rsplit('/',1)[1]
            if not target or not target.is_file():
                return self.output({'error':'Не найдено.'}, 404)
            return self.output(target.read_bytes(), content_type=mimetypes.guess_type(target)[0] or 'application/octet-stream')
        except (ValueError, KeyError) as error:
            return self.output({'error': str(error)}, 400)
        except Exception:
            return self.output({'error': 'Не удалось прочитать данные. Проверьте доступ к папке data.'}, 500)

    def do_POST(self):
        if not self.check_host():
            return
        if self.headers.get('X-App-Token') != self.server.token:
            return self.output({'error':'Обновите страницу приложения перед сохранением.'}, 403)
        origin = self.headers.get('Origin')
        if origin and origin not in {f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}'}:
            return self.output({'error':'Недопустимый источник запроса.'}, 403)
        try:
            size = int(self.headers.get('Content-Length', '-1'))
            if not 0 <= size <= 15*1024*1024:
                return self.output({'error':'Допустим файл размером до 15 МБ.'}, 413)
            raw = self.rfile.read(size)
            parsed = urlsplit(self.path)
            path = parsed.path
            store = self.server.store
            if path == API + '/imports/preview':
                filename = Path(parse_qs(parsed.query).get('name',['price.xlsx'])[0]).name
                return self.output(store.preview(parse_price(raw, filename)))
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('Ожидается объект JSON.')
            if path == API + '/imports/activate':
                backup = store.directory / 'backups'
                backup.mkdir(exist_ok=True)
                with store.connect() as db, closing(sqlite3.connect(backup / (secrets.token_hex(8)+'.sqlite3'))) as out:
                    db.backup(out)
                return self.output(store.activate(data['id']))
            if path == API + '/quotes':
                return self.output(store.save_quote(data))
            if path == API + '/structure/assign':
                return self.output(store.assign_model(data['version'], data['product_id'], data['model_id']))
            if path == API + '/pdf':
                quote = store.get_quote(data['id'])
                if quote['revision'] != data['revision']:
                    raise ValueError('КП изменено. Откройте свежую редакцию перед выгрузкой.')
                if not quote['totals']['complete']:
                    raise ValueError('Заполните обязательные поля, описания, фотографии и УТС перед выгрузкой PDF.')
                return self.output(export_pdf(quote, ROOT, store.directory), content_type='application/pdf')
            if path == API + '/clients':
                return self.output(store.save_client(data))
            if path == API + '/profile':
                return self.output(store.save_profile(data))
            if path == API + '/materials':
                page = get_page(data['url'], store.directory)
                if not page:
                    raise ValueError('По этому адресу нет карточки товара. Укажите страницу серии.')
                return self.output(store.assign_material(data['version'], data['product_id'], page))
            return self.output({'error':'Не найдено.'}, 404)
        except (ValueError, KeyError, TypeError) as error:
            return self.output({'error': str(error)}, 400)
        except Exception:
            return self.output({'error':'Операция не выполнена. Данные не заменены. Проверьте файл, подключение к сайту и доступ к папке data.'}, 500)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data-dir', default=str(ROOT / 'data'))
    parser.add_argument('--import-price')
    parser.add_argument('--no-server', action='store_true')
    parser.add_argument('--open', action='store_true')
    args = parser.parse_args()
    store = Store(args.data_dir)
    if args.import_price:
        file = Path(args.import_price)
        preview = store.preview(parse_price(file.read_bytes(), file.name))
        store.activate(preview['id'])
        print('Imported', preview['count'], 'positions;', preview['with_materials'], 'with official material;', len(preview['issues']), 'issues', flush=True)
    if args.no_server:
        return
    url = f'http://127.0.0.1:{args.port}'
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    except OSError:
        try:
            with urlopen(url+API+'/health',timeout=2) as response:
                running=json.load(response)
            if running.get('application')=='NobleLiftRF-KP':
                if args.open:
                    webbrowser.open(url)
                print('Already running ' + url)
                return
        except Exception:
            pass
        raise SystemExit('Порт занят другим приложением. Укажите другой порт через --port.')
    server.store, server.token = store, secrets.token_urlsafe(32)
    print('NobleLiftRF-KP ' + url, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
