#!/usr/bin/env python3
"""Read an inclusive page range from a project PDF or render its pages for visual review."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import kitlib


def render(pdf, pages, root):
    dest = root / ".book-state" / "pdf" / kitlib.file_sha256(pdf)[:16]
    if not dest.resolve().is_relative_to(root):
        raise ValueError("Image cache is outside this project")
    dest.mkdir(parents=True, exist_ok=True)
    if not shutil.which("pdftoppm"):
        raise ValueError("Rendering needs Poppler (pdftoppm) or a separate PDF viewer")
    for n in pages:
        png = dest / f"page-{n}.png"
        if not png.is_file():
            result = subprocess.run(["pdftoppm", "-f", str(n), "-l", str(n), "-singlefile",
                                     "-scale-to", "1800", "-png", str(pdf)],
                                    capture_output=True, check=True, timeout=90)
            if not result.stdout.startswith(b"\x89PNG"):
                raise ValueError(f"Could not render page {n}")
            png.write_bytes(result.stdout)
        print(json.dumps({"page": n, "image": png.relative_to(root).as_posix()}))


def text_pages(pdf, pages):
    if shutil.which("pdftotext"):
        data = subprocess.run(["pdftotext", "-f", str(pages.start), "-l", str(pages.stop - 1),
                               "-enc", "UTF-8", "-layout", str(pdf), "-"],
                              capture_output=True, check=True, timeout=90).stdout.decode("utf-8")
        texts = data.split("\f")
        if texts and not texts[-1].strip():
            texts.pop()
        if len(texts) != len(pages):
            raise ValueError("Could not identify all page breaks. Inspect the requested pages with --render")
    else:
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("Text extraction needs pdftotext (Poppler) or pypdf. Use an available PDF reader.")
        reader = PdfReader(pdf)
        texts = [reader.pages[n - 1].extract_text() or "" for n in pages]
    for n, text in zip(pages, texts):
        print(f"--- p.{n} ---")
        print(text.strip() or "[No text extracted. Inspect this page visually.]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="path under sources/, relative to the project root")
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--last", type=int, help="last page, default first + 9 or end")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--root")
    args = parser.parse_args()
    root = Path(kitlib.resolve_root(args.root)).resolve()
    pdf = (root / args.path).resolve()
    if not pdf.is_relative_to(root / "sources") or pdf.suffix.lower() != ".pdf" or not pdf.is_file():
        parser.error("Expected a PDF file under this project's sources/")
    try:
        count = kitlib.pdf_page_count(str(pdf))
        end = args.last if args.last is not None else args.first + 9
        if count:
            end = min(count, end)
        if args.first < 1 or end < args.first or end - args.first >= 20:
            parser.error("Choose 1 to 20 consecutive pages within the PDF")
        pages = range(args.first, end + 1)
        if args.render:
            render(pdf, pages, root)
        else:
            text_pages(pdf, pages)
    except Exception as exc:
        print(json.dumps({"error": str(exc), "path": args.path}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
