"""The command line: ``python -m parking download`` and ``python -m parking build``."""

from __future__ import annotations

import argparse
from pathlib import Path

from .build import build
from .download import download_all


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m parking", description=__doc__)
    parser.add_argument("step", choices=["download", "build"])
    parser.add_argument("--data", type=Path, default=Path("data"), help="downloaded files")
    parser.add_argument("--site", type=Path, default=Path("site"), help="the finished page")
    options = parser.parse_args()
    if options.step == "download":
        download_all(options.data)
    else:
        build(options.data, options.site)


if __name__ == "__main__":
    main()
