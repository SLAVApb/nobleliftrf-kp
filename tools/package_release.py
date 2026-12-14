"""Build a source-only publication archive from an explicit allowlist."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='1.1.0'
FILES=[
    '.gitattributes','.gitignore','README.md','requirements.txt','package.json','start.cmd','start-demo.cmd',
    'index.html','app.js','document.js','app.css','prototype.css','logo.png',
    'app_server.py','storage.py','importer.py','catalog_structure.py','official.py','pdf_export.py','demo.py',
    'tests/test_app.py','tests/prepare_runtime.py','tests/prepare_catalog.py','tests/check-app.cjs','tests/check-catalog.cjs',
    'tools/check.py','tools/capture_demo.cjs','tools/package_release.py',
    'docs/CHECKS.md','docs/DEMO.md','docs/check-results.txt','docs/media/demo-desktop.png','docs/media/demo-catalog.png',
    'docs/media/demo-mobile.png','docs/media/demo-proposal.pdf','docs/media/demo-proposal.png',
    'demo/materials.json',
]


def main():
    names=FILES.copy()
    pages=json.loads((ROOT/'demo/materials.json').read_text('utf8'))['pages']
    names += ['demo/media/'+Path(p['photo']).name for p in pages]
    names=sorted(set(names))
    manifest={'project':'NobleLiftRF-KP','version':VERSION,'files':[]}
    for name in names:
        file=ROOT/name
        if not file.is_file() or file.is_symlink():
            raise ValueError('Missing or unsupported publication file: '+name)
        content=file.read_bytes()
        manifest['files'].append({'path':name,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()})
    out=ROOT/'dist';out.mkdir(exist_ok=True)
    archive=out/f'NobleLiftRF-KP-{VERSION}.zip'
    metadata=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf8')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as package:
        for name in names:
            package.write(ROOT/name,'NobleLiftRF-KP/'+name)
        package.writestr('NobleLiftRF-KP/MANIFEST.json',metadata)
    (out/'MANIFEST.json').write_bytes(metadata)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    (out/'SHA256SUMS.txt').write_text(digest+'  '+archive.name+'\n','utf8')
    print(f'Created {archive.name}: {len(names)} files + manifest, {archive.stat().st_size} bytes')


if __name__=='__main__':
    main()
