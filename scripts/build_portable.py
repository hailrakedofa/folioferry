"""Build deterministic portable source and execution ZIPs; no dependencies or network."""
from __future__ import annotations
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipInfo, ZipFile

BASE = Path(__file__).resolve().parents[1]
ROOT_FILES = {"pyproject.toml", "README.md", "LICENSE", "Start-FolioFerry.cmd", ".gitignore"}
SOURCE_DIRS = {"folioferry", "tests", "examples", "docs", "scripts", ".github"}

def entry(archive, name, data):
    info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)

def ship(out):
    out = out.resolve()
    if out == BASE or BASE in out.parents:
        raise ValueError("Choose an output directory outside the checkout.")
    out.mkdir(parents=True, exist_ok=True)
    src = out / "FolioFerry-0.1.2-source.zip"
    app = out / "FolioFerry-0.1.2.pyz"
    objects = []
    for d in sorted(SOURCE_DIRS):
        objects.extend(p for p in (BASE / d).rglob("*") if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    objects.extend(BASE / name for name in ROOT_FILES)
    with ZipFile(src, "w") as a, ZipFile(app, "w") as b:
        for p in sorted(objects):
            n = p.relative_to(BASE).as_posix()
            entry(a, "FolioFerry/" + n, p.read_bytes())
            if n.startswith("folioferry/") or n == "LICENSE":
                entry(b, n, p.read_bytes())
        entry(b, "__main__.py", b"from folioferry.__main__ import main\nraise SystemExit(main())\n")
    return src, app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    for item in ship(parser.parse_args().out):
        print(item)
