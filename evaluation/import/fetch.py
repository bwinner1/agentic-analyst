"""Download the import test files into evaluation/import/data/, each checked against its pinned sha256.

    python evaluation/import/fetch.py                     # every case
    python evaluation/import/fetch.py etth1 basel         # some cases
    python evaluation/import/fetch.py --accept-changed    # keep a 'moving' file its publisher replaced

Cases, URLs and checksums are in cases.json (pinned on 1 Dec 2026). Files marked "moving" are replaced
by their publisher; a changed checksum stops the fetch unless --accept-changed, which keeps the new
file and prints its checksum. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
USER_AGENT = "timenet-import-test-fetch/1.0"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=300) as response, partial.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)
    partial.replace(target)


def extract(archive: Path, members: list[str], into: Path) -> None:
    """Extract only the named members, flattened into `into` (no paths from the archive are used)."""
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        for member in members:
            if member not in names:
                raise SystemExit(f"{archive.name} has no member {member!r}; it has {sorted(names)}")
            (into / Path(member).name).write_bytes(zf.read(member))


def make_derived(case: dict, by_id: dict) -> bool:
    """Build a derived or synthetic test file with derive.py and check it against its pinned sha256."""
    from derive import MAKERS     # same folder; standard library only

    spec, target = case["derive"], DATA / case["file"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        args = []
        if spec.get("source"):
            source = DATA / by_id[spec["source"]]["file"]
            if not source.exists():
                print(f"{case['id']}: fetch '{spec['source']}' first; it is made from that file")
                return False
            args.append(source)
        print(f"{case['id']}: making it with derive.{spec['maker']}")
        MAKERS[spec["maker"]](*args, target)
    digest = sha256(target)
    if digest != case["sha256"]:
        print(f"{case['id']}: sha256 {digest} does not match the pinned {case['sha256']}")
        return False
    print(f"{case['id']}: ok -> {DATA.name}/{case['file']}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ids", nargs="*", help="case ids to fetch (default: all)")
    parser.add_argument("--accept-changed", action="store_true", help="keep moving files whose checksum changed")
    args = parser.parse_args(argv)

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    unknown = set(args.ids) - {c["id"] for c in cases}
    if unknown:
        parser.error(f"unknown case ids: {sorted(unknown)}")
    failed = False
    by_id = {c["id"]: c for c in cases}
    for case in cases:
        if args.ids and case["id"] not in args.ids:
            continue
        folder = DATA / case["id"]
        if case.get("derive"):            # made by derive.py from another case's file, or synthetic
            failed |= not make_derived(case, by_id)
            continue
        target = folder / case["download_name"]
        if not target.exists():
            print(f"{case['id']}: downloading {case['url']}")
            download(case["url"], target)
        digest = sha256(target)
        if digest != case["sha256"]:
            if case["moving"] and args.accept_changed:
                print(f"{case['id']}: the publisher replaced the file; new sha256 {digest}")
            else:
                print(f"{case['id']}: sha256 {digest} does not match the pinned {case['sha256']}"
                      + (" (a moving file: rerun with --accept-changed to keep it)" if case["moving"] else ""))
                failed = True
                continue
        if case["extract"]:
            extract(target, case["extract"], folder)
        print(f"{case['id']}: ok -> {DATA.name}/{case['file']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
