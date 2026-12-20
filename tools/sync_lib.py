"""Copy common/trader_lib.py into every trader-* skill folder (each folder must work alone)."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "common", "trader_lib.py")


def main():
    n = 0
    for d in sorted(os.listdir(ROOT)):
        if d.startswith("trader-") and os.path.isdir(os.path.join(ROOT, d)):
            shutil.copyfile(SRC, os.path.join(ROOT, d, "trader_lib.py"))
            n += 1
    print("trader_lib.py -> %d skill folders" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
