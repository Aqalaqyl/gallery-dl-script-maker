#!/usr/bin/env python3
"""Extract redgifs.com and preview.redd.it links from a JSON file."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

URL_PATTERNS = (
    re.compile(r"https://www\.redgifs\.com/\S+"),
    re.compile(r"https://preview\.redd\.it/\S+"),
)

TRAILING_CHARS = "\"'>,)]}."


def extract_urls_from_text(text: str) -> list[str]:
    urls: list[str] = []
    for pattern in URL_PATTERNS:
        for match in pattern.finditer(text):
            url = match.group(0).rstrip(TRAILING_CHARS)
            urls.append(url)
    return urls


def walk_json(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from walk_json(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk_json(item)
    elif isinstance(value, str):
        yield from extract_urls_from_text(value)


def extract_links(data: Any) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []

    for url in walk_json(data):
        if url not in seen:
            seen.add(url)
            ordered.append(url)

    return ordered


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Extract https://www.redgifs.com/ and https://preview.redd.it/ "
            "links from a JSON file and write gallery-dl commands to a text file."
        )
    )
    parser.add_argument(
        "json_file",
        type=Path,
        help="Path to the input JSON file",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("gallery-dl-links.txt"),
        help="Path to the output text file (default: gallery-dl-links.txt)",
    )
    args = parser.parse_args()

    if not args.json_file.is_file():
        print(f"Error: JSON file not found: {args.json_file}", file=sys.stderr)
        return 1

    try:
        with args.json_file.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON in {args.json_file}: {exc}", file=sys.stderr)
        return 1

    links = extract_links(data)

    with args.output.open("w", encoding="utf-8") as handle:
        for link in links:
            handle.write(f"gallery-dl {link}\n")

    print(f"Wrote {len(links)} link(s) to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
