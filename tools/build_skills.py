"""Sync trader_lib.py into every skill, then pack dist/<skill>.skill and dist/day-trader-skill.zip.

A .skill file is a zip of one skill folder (SKILL.md at <name>/SKILL.md), the format
Claude's skill installer reads. The big zip holds every trader-* folder plus README and LICENSE.
"""
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
STAMP = (2026, 12, 20, 0, 0, 0)  # fixed timestamps: same input, same bytes


def files(folder):
    out = []
    for base, dirs, names in os.walk(os.path.join(ROOT, folder)):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for n in sorted(names):
            if n.endswith((".pyc", ".tmp")):
                continue
            out.append(os.path.relpath(os.path.join(base, n), ROOT))
    return out


def add(z, rel):
    info = zipfile.ZipInfo(rel.replace(os.sep, "/"), STAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    with open(os.path.join(ROOT, rel), "rb") as f:
        z.writestr(info, f.read())


def main():
    subprocess.check_call([sys.executable, os.path.join(ROOT, "tools", "sync_lib.py")])
    os.makedirs(DIST, exist_ok=True)
    skills = sorted(d for d in os.listdir(ROOT) if d.startswith("trader-") and os.path.isdir(os.path.join(ROOT, d)))
    for s in skills:
        with zipfile.ZipFile(os.path.join(DIST, s + ".skill"), "w") as z:
            for rel in files(s):
                add(z, rel)
    with zipfile.ZipFile(os.path.join(DIST, "day-trader-skill.zip"), "w") as z:
        for s in skills:
            for rel in files(s):
                add(z, rel)
        for rel in ("README.md", "LICENSE"):
            add(z, rel)
    print("packed %d skills -> %s" % (len(skills), DIST))
    return 0


if __name__ == "__main__":
    sys.exit(main())
