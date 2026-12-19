"""Reject oversized deployment bundles and local data before SAM uploads them."""

import sys
from pathlib import Path

MAX_BYTES = 250 * 1024 * 1024
LOCAL_DATA_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".db-shm", ".db-wal"}


def main() -> None:
    build = Path(sys.argv[1])
    bundles = [path for path in build.iterdir() if path.is_dir()]
    if not bundles or not (build / "template.yaml").is_file():
        raise SystemExit("SAM did not produce deployment bundles.")
    for bundle in bundles:
        files = [path for path in bundle.rglob("*") if path.is_file()]
        for path in files:
            relative = path.relative_to(bundle)
            if (path.suffix.lower() in LOCAL_DATA_SUFFIXES or path.name.startswith(".env")
                    or ".db." in path.name.lower() or "backups" in relative.parts):
                raise SystemExit(f"Local data in Lambda bundle {bundle.name}: {relative}")
        size = sum(path.stat().st_size for path in files)
        if size >= MAX_BYTES:
            raise SystemExit(f"Lambda bundle {bundle.name} is {size / 1024**2:.1f} MiB (must be below 250).")
        print(f"Lambda bundle {bundle.name}: {size / 1024**2:.1f} MiB")


if __name__ == "__main__":
    main()
