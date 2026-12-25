"""`python -m packbuild.metros`: see packbuild.metros."""

import argparse
import hashlib
import logging
from pathlib import Path

from .. import datasets
from ..fetch import DEFAULT_CACHE
from . import build, fua, official


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m packbuild.metros", description=__doc__)
    parser.add_argument("--fua", type=Path, required=True, help="GHS-FUA R2019A's .gpkg")
    parser.add_argument("--packs", type=Path, required=True, nargs="+",
                        help="folders of the release's .pw packs, the first with a pack wins")  # fmt: skip
    parser.add_argument("--official", type=Path, help="official lists (default: datasets/metros)")
    parser.add_argument("--drafts", action="store_true", help="use draft lists too, for a trial pack")
    parser.add_argument("--version", required=True, help="CalVer, e.g. 2026.12.2")
    parser.add_argument("--out", type=Path, default=DEFAULT_CACHE / "out")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    digest = hashlib.sha256(args.fua.read_bytes()).hexdigest()
    if digest != fua.SHA256:
        parser.error(f"{args.fua}: sha256 {digest}, not the one GHS-FUA R2019A has ({fua.SHA256})")
    args.out.mkdir(parents=True, exist_ok=True)
    lists = official.load(args.official or datasets.path("metros"), args.drafts)
    print(build.write(args.out, args.version, args.fua, args.packs, lists))


if __name__ == "__main__":
    main()
