"""Prepare one disposable local work tree without launching any application."""
from pathlib import Path
from shutil import copytree
import argparse

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("work", type=Path, help="New local directory outside this archive")
dest = parser.parse_args().work.expanduser().resolve()
if dest == root or root in dest.parents or dest.exists() or str(dest).startswith(("//", "\\\\")):
    raise SystemExit("Select a new local directory outside the package")
dest.mkdir(parents=True, exist_ok=False)
bo = dest / "BO"
copytree(root / "01_Original_BO" / "code", bo)
for app in ("DM-Lab", "AgentLab"):
    copytree(root / "02_DM_Lab" / app, dest / app)

def replace_once(name, old, new):
    path = bo / name
    text = path.read_bytes()
    if text.count(old) != 1:
        raise SystemExit("Unexpected source. Discard this partial work tree.")
    path.write_bytes(text.replace(old, new))

replace_once("config.py", b"COPY_TXT_TO_WINDOWS_SHARE = True", b"COPY_TXT_TO_WINDOWS_SHARE = False")
for signature in (b"def copy_file_to_windows_share(local_filepath):", b"def test_windows_share_write():"):
    replace_once("file_io.py", signature, signature + b"\n    return None  # offline work copy")
for script in ("test.py", "test_share.py"):
    path = bo / script
    path.rename(path.with_suffix(".py.disabled"))
print("Prepared BO, DM-Lab, AgentLab. No program launched.")
