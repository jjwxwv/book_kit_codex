#!/usr/bin/env python3
"""Print a bounded page range with source locators. Use visual review for scans."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

import kitlib


def read_pages(path, start, end):
    try:
        from pypdf import PdfReader
    except ImportError:
        if not shutil.which("pdftotext"):
            raise RuntimeError("Use a PDF reader, install pypdf, or provide Poppler pdftotext")
        count = kitlib.pdf_page_count(str(path))
        if not count:
            raise ValueError("Unknown page count. Check the PDF or install pypdf.")

        def read_one(page):
            proc = subprocess.run(["pdftotext", "-enc", "UTF-8", "-f", str(page), "-l",
                                   str(page), str(path), "-"], capture_output=True, check=True, timeout=45)
            return proc.stdout.decode("utf-8")
    else:
        reader = PdfReader(path)
        count = len(reader.pages)

        def read_one(page):
            return reader.pages[page - 1].extract_text() or ""

    if start > count:
        raise ValueError(f"Start exceeds last page {count}")
    pages = []
    last = min(end, count)
    for number in range(start, last + 1):
        text = read_one(number).strip()
        pages.append({"loc": f"p.{number}", "text": text, "no_text": not text})
    return {"count": count, "next": last + 1 if last < count else None, "pages": pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--root")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int)
    args = parser.parse_args()
    end = args.start + 19 if args.end is None else args.end
    if args.start < 1 or not 0 <= end - args.start < 20:
        parser.error("Use a range of 1–20 pages starting at page 1 or later.")
    root = Path(kitlib.resolve_root(args.root))
    path = (root / args.source).resolve()
    if (root / "sources").resolve() not in path.parents or path.suffix.lower() != ".pdf":
        parser.error("Expected a PDF under sources/")
    try:
        result = read_pages(path, args.start, end)
    except Exception as exc:
        parser.error(f"PDF extraction failed. Inspect visually or request a readable file. {exc}")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
