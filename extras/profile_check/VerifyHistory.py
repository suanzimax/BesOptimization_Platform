"""Use only local experiment data. No model or Windows connection."""
import csv
import json
import hashlib
import subprocess
from pathlib import Path
from collections import Counter

root = Path.home() / "Desktop/桌面本地保护_20260622/shiyan/DM/code"
here = Path(__file__).resolve().parent
def rows(name):
    with (root/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

shared = {Path(json.loads(row['details'])['windows_file']).name
          for row in rows("suanfa/runtime_logs/operation_log.csv")
          if row['action']=='copy_to_windows_share' and row['status']=='success'}
data = {tuple(int(float(row[f'a{i}'])) for i in range(52)) for row in rows("lhs_data.csv")}
files = sorted((root/'config').glob('20260618_*.txt'))
if not files:
    raise SystemExit("Missing local files")
def digests():
    return [hashlib.sha256(f.read_bytes()).digest() for f in files]
before = digests()
result = subprocess.run([str(here/'inspect'),str(root/'00102.txt'),*map(str,files)],text=True,capture_output=True)
print(Counter(s.split('\t')[0] for s in result.stdout.splitlines()))
print('Historical copies:',sum(f.name in shared for f in files))
miss = [f.name for f in files if tuple(map(int,f.read_bytes().splitlines()[0].split(b'\t'))) not in data]
print('Records without a matching CSV vector:',miss)
if before!=digests() or len(result.stdout.splitlines())!=len(files) or result.returncode:
    raise SystemExit('Review files or checker output')
print('Unchanged files:',len(files))
