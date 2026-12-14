"""Offline PDF from the same document renderer, with browser headers disabled."""
import base64
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time

_export_lock = threading.Lock()


def browser_executable():
    candidates = [Path(os.environ.get(base, '')) / 'Microsoft/Edge/Application/msedge.exe'
                  for base in ['PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA']]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    for command in ['microsoft-edge', 'chromium', 'chromium-browser', 'google-chrome']:
        found = shutil.which(command)
        if found:
            return found
    raise ValueError('Для выгрузки PDF нужен установленный Microsoft Edge или Chromium. Можно воспользоваться кнопкой «Печать» и отключить колонтитулы в настройках браузера.')


def document_html(quote, root, data_dir):
    def data_url(path):
        return 'data:' + (mimetypes.guess_type(path)[0] or 'image/png') + ';base64,' + base64.b64encode(path.read_bytes()).decode()
    document = json.loads(json.dumps(quote))
    for item in document['items']:
        photo = item.get('photo', '')
        if photo:
            if not re.fullmatch(r'/media/[a-f0-9]{24}\.(?:png|jpe?g|webp)', photo):
                raise ValueError('Неподдерживаемый источник фотографии.')
            target = Path(data_dir) / 'media' / Path(photo).name
            if not target.is_file():
                raise ValueError('Фото отсутствует. Выберите материалы товара заново.')
            item['photo'] = data_url(target)
    markup = (root / 'index.html').read_text('utf8').split('<article>', 1)[1].split('</article>', 1)[0]
    markup = markup.replace('src="logo.png"', 'src="'+data_url(root / 'logo.png')+'"')
    css = '\n'.join((root / p).read_text('utf8') for p in ['prototype.css','app.css'])
    script = (root / 'document.js').read_text('utf8')
    payload = json.dumps(document, ensure_ascii=False).replace('<', '\\u003c')
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; script-src \'unsafe-inline\';"><title>КП</title><style>'+css+'</style><body class="pdf-document"><article>'+markup+'</article><script>'+script+'\nrenderQuote('+payload+',document.querySelector("article"));</script></body></html>'


def export_pdf(quote, root, data_dir):
    executable = browser_executable()
    if not _export_lock.acquire(blocking=False):
        raise ValueError('Дождитесь завершения предыдущей выгрузки PDF.')
    try:
        with tempfile.TemporaryDirectory(prefix='noblelift-pdf-', ignore_cleanup_errors=True) as directory:
            temp = Path(directory)
            source, output = temp / 'quote.html', temp / 'quote.pdf'
            source.write_text(document_html(quote, root, data_dir), 'utf8')
            command = [executable, '--headless', '--disable-gpu', '--no-first-run',
                       '--disable-background-networking', '--no-pdf-header-footer',
                       '--user-data-dir='+str(temp / 'profile'), '--virtual-time-budget=2000',
                       '--print-to-pdf='+str(output), source.as_uri()]
            try:
                result = subprocess.run(command, timeout=45, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except subprocess.TimeoutExpired:
                raise ValueError('Выгрузка PDF превысила время ожидания. Повторите попытку.') from None
            # On Windows the Edge launcher can exit before its print process.
            # Wait for the complete PDF, not merely a successful launcher code.
            deadline = time.monotonic() + 15
            while not result.returncode and time.monotonic() < deadline:
                try:
                    result_pdf = output.read_bytes()
                    if result_pdf.startswith(b'%PDF') and result_pdf.rstrip().endswith(b'%%EOF'):
                        source.unlink(missing_ok=True)
                        output.unlink(missing_ok=True)
                        return result_pdf
                except (FileNotFoundError, PermissionError):
                    pass
                time.sleep(.2)
            raise ValueError('Браузер не создал PDF. Повторите выгрузку или используйте печать без колонтитулов.')
    finally:
        _export_lock.release()
