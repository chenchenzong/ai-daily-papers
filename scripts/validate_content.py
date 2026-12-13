#!/usr/bin/env python3
"""Validate generated static research-library content."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

try:
    from scripts.content_validation import ValidationError, validate_data_root
except ModuleNotFoundError:
    from content_validation import ValidationError, validate_data_root


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    default_root = Path(__file__).resolve().parent.parent / "public" / "data"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=default_root)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        summary = validate_data_root(args.data_root)
    except (ValidationError, OSError, ValueError) as error:
        print(f"content validation failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "valid", **summary}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
