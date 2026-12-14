"""Reproducible fictional fixtures, independent of the working data directory."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from demo import prepare_materials
from test_app import workbook

folder = ROOT / 'verification/runtime'
prepare_materials(folder)
for name, price in [('test-price.xlsx',100), ('test-price-new.xlsx',200)]:
    (folder / name).write_bytes(workbook([['Test'],['Model','Ne','Ap3 розница RMB (УТС не включен - 500 рублей)'],['AC20',10,price]]))
print('Prepared fictional fixtures in verification/runtime')
