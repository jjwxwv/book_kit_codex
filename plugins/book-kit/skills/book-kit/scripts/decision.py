#!/usr/bin/env python3
"""Record an explicit, scoped user decision. Never save prompt text or change book content."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time


def record(root, message):
    # Revoke an unconsumed answer immediately, even if the turn recording
    # the decline in the report is interrupted. Never edit a report here.
    cancel = re.fullmatch(
        r"(?:(?:\$book-kit|@book-kit)\s+)?(?:ยังไม่แก้|ไม่แก้|ยกเลิก|หยุดแก้|cancel|decline|stop fixes)"
        r"(?:\s+(A[1-9]\d*-B[1-9]\d*))?(?:\s*(?:ครับ|ค่ะ))?[.!]?", message.strip(), re.I)
    if cancel:
        folder = root / ".book-state" / "audits"
        if folder.resolve().is_relative_to(root):
            path = folder / "decision.json"
            if not cancel[1] or (path.is_file() and json.loads(path.read_bytes()).get("batch") == cancel[1].upper()):
                path.unlink(missing_ok=True)
        return False
    match = re.fullmatch(
        r"(?:(?:\$book-kit|@book-kit)\s+)?(?:แก้|apply-fixes)\s+(A([1-9]\d*)-B([1-9]\d*))\s+"
        r"(ทั้งหมด|all|F[1-9]\d*(?:[ ,]+F[1-9]\d*)*)", message.strip(), re.I)
    if not match:
        return False
    batch, n, counter, selection = match.groups()
    folder = root / ".book-state" / "audits"
    if not folder.resolve().is_relative_to(root):
        return False
    path = folder / f"audit-{n}.json"
    raw = path.read_bytes()
    report = json.loads(raw)
    cfg = json.loads((root / "book.config.json").read_bytes())
    if (report["status"] != "pending_approval" or report["id"] != "A" + n
            or int(counter) != report.get("batches", 0) + 1
            or report["level"] != int(cfg.get("content", {}).get("level", 2))):
        return False
    available = {f["id"] for f in report["findings"] if f.get("resolution") in (None, "open", "still_open")}
    chosen = available if selection.lower() in ("all", "ทั้งหมด") else set(re.split("[ ,]+", selection.upper()))
    if not chosen or not chosen <= available:
        return False
    data = {"batch": batch.upper(), "scope": sorted(chosen), "at": time.time(),
            "report": hashlib.sha256(raw).hexdigest()}
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(f.name, folder / "decision.json")
    return True


def consume(root, path, batch, scope):
    receipt = Path(root) / ".book-state/audits/decision.json"
    try:
        data = json.loads(receipt.read_bytes())
        if (data["batch"] != batch or data["scope"] != sorted(scope)
                or not 0 <= time.time() - data["at"] <= 1800
                or data["report"] != hashlib.sha256(Path(path).read_bytes()).hexdigest()):
            return False
        receipt.unlink()
        return True
    except (OSError, KeyError, ValueError, TypeError):
        return False


def main():
    if sys.argv[1:] == ["--interactive"]:
        if not sys.stdin.isatty():
            return 2
        message = input("Enter your decision, e.g. apply-fixes A1-B1 F2, or press Enter to cancel: ")
        if not message.strip():
            record(Path.cwd().resolve(), "cancel")
            print("Cancelled.")
            return 0
        if record(Path.cwd().resolve(), message):
            print("Decision recorded. Return to your book chat to apply it.")
            return 0
        print("No matching pending decision.")
        return 1
    # Codex sends JSON to this local hook. Ignore all unrelated submissions.
    event = json.load(sys.stdin)
    if event.get("hook_event_name") == "UserPromptSubmit" and not event.get("agent_id"):
        record(Path(event["cwd"]).resolve(), event["prompt"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        sys.exit(1 if "--interactive" in sys.argv else 0)
