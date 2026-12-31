"""Verify a fresh, extracted package with the Python standard library."""
from pathlib import Path
import hashlib, csv, sqlite3, sys, unicodedata

root = Path(__file__).resolve().parents[1]
def check(ok, label):
    if not ok:
        raise SystemExit("FAIL " + label)
def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
def key(path):
    return unicodedata.normalize("NFC", path.relative_to(root).as_posix())
files = {}
for p in root.rglob("*"):
    check(not p.is_symlink(), "symlink " + key(p))
    if p.is_file():
        check(key(p) not in files, "duplicate " + key(p))
        files[key(p)] = p
sums = {}
for line in (root / "SHA256SUMS.txt").read_text("utf-8").splitlines():
    expected, name = line.split("  ", 1)
    check(name in files and name not in sums, name)
    check(digest(files[name]) == expected, "SHA256 " + name)
    sums[name] = expected
check(set(files) == set(sums) | {"SHA256SUMS.txt"}, "unexpected files " + str(set(files)-set(sums)-{"SHA256SUMS.txt"}))
with files["FILE_MANIFEST.csv"].open(encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
check(len(rows) == len(sums)-1 and {row["path"] for row in rows} == set(sums)-{"FILE_MANIFEST.csv"}, "manifest coverage")
for row in rows:
    name = row["path"]
    check(sums[name] == row["sha256"] and files[name].stat().st_size == int(row["bytes"]), name)
with files["07_Mirror_TXT_Files/TXT_INDEX.csv"].open(encoding="utf-8-sig", newline="") as f:
    entries = list(csv.reader(f))[1:]
for entry in entries:
    check(sums.get(entry[0]) == entry[2], entry[0])
for k in ("01_Original_BO/code/main.py","01_Original_BO/code/00102.txt","PROJECT_HANDOVER.md","SID4_AUTOMATION.md","04_SID4_Check_Tool/SID4_Check.exe"):
    check(k in sums, k)
check(sums["04_SID4_Check_Tool/SID4_Check.exe"] == files["04_SID4_Check_Tool/SHA256SUMS"].read_text().split()[0], "EXE")
check(sum(k.startswith("01_Original_BO/code/config/") and k.endswith(".txt") for k in sums)==33, "June files")
for app in ("DM-Lab","AgentLab"):
    path = files["02_DM_Lab/"+app+"/data/lab.sqlite3"]
    db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
    check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], app)
    db.close()
print("PASS", len(files), "files,", len(sums), "SHA256 verified,", len(entries), "indexed samples, 2 SQLite databases")
