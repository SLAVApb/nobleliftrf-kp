"""Run checks from a clean checkout. --browser additionally needs Node, Playwright and Edge."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def read(port, path='/state'):
    with urlopen(f'http://127.0.0.1:{port}/api/v1'+path, timeout=3) as response:
        return json.load(response)


def start(port, folder):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', port))
    process = subprocess.Popen([sys.executable,'app_server.py','--port',str(port),'--data-dir',folder],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for _ in range(40):
        if process.poll() is not None:
            raise RuntimeError(f'Test server exited on port {port}')
        try:
            read(port, '/health')
            return process
        except OSError:
            time.sleep(.15)
    process.terminate()
    process.wait(timeout=5)
    raise RuntimeError(f'Test server did not start on port {port}')


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    run(sys.executable,'-m','unittest','discover','-s','tests','-p','test_app.py','-v')
    run('node','--check','app.js')
    run('node','--check','document.js')
    if args.browser:
        run(sys.executable,'tests/prepare_runtime.py')
        run(sys.executable,'tests/prepare_catalog.py')
        processes=[]
        try:
            processes.append(start(8766,'verification/runtime'))
            processes.append(start(8767,'verification/catalog-v2-runtime'))
            run('node','tests/check-app.cjs')
            run('node','tests/check-catalog.cjs')
            baseline=read(8766)
            identifier=baseline['quotes'][0]['id']
            quote=read(8766,'/quotes/'+identifier)
            stop(processes[0])
            processes[0]=start(8766,'verification/runtime')
            assert read(8766,'/quotes/'+identifier)==quote
            assert len(read(8766)['clients'])==len(baseline['clients'])
            print('PASS server process restart: saved quote and clients retained', flush=True)
        finally:
            for process in processes:
                stop(process)
    print('PASS all requested checks', flush=True)


if __name__ == '__main__':
    main()
