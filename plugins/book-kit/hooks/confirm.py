"""Record one exact Book Kit reply only. Do not retain prompt text or call an external service."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def main():
    event = json.load(sys.stdin)
    if event.get("hook_event_name") != "UserPromptSubmit" or event.get("agent_id") or not event.get("cwd"):
        return
    root = Path(event["cwd"]).resolve()
    state = root / ".book-state" / "audits"
    if not (root / "book.config.json").is_file() or not state.is_dir() or state.resolve() != state:
        return
    receipt = state / "confirmation.json"
    # A subsequent message revokes a reply that was not used.
    receipt.unlink(missing_ok=True)
    match = re.fullmatch(
        r"(?:\$book-kit\s+)?(?:แก้|approve)\s+(A[0-9]+-[0-9a-f]{8})((?:[ ,]+F[1-9][0-9]*)*)",
        event.get("prompt", "").strip())
    if not match:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import kitlib

    raw, error = kitlib.load_config(str(root))
    if error:
        return
    cfg = kitlib.effective_config(raw)[0]
    level = cfg["content"]["level"]
    _, report = kitlib.audit_latest(str(root), level)
    if not report or report.get("status") not in kitlib.OPEN_AUDIT or kitlib.review_blockers(report):
        return
    if kitlib.batch_limit_reached(report, cfg):
        return
    code = match[1]
    if (not report.get("snapshot") or code != kitlib.approval_code(report)
            or report["snapshot"] != kitlib.audit_snapshot(str(root), level)):
        return
    available = [f["id"] for f in report["findings"] if kitlib.finding_open(f)]
    default = report.get("approved_ids", []) if report["status"] == "approved" else available
    ids = list(dict.fromkeys(re.findall(r"F[0-9]+", match[2]))) or default
    if not ids or not set(ids) <= set(available):
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=state, delete=False, encoding="utf-8") as tmp:
        json.dump({"code": code, "ids": ids}, tmp)
    os.replace(tmp.name, receipt)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        # A malformed event cannot grant approval or interrupt unrelated chats.
        pass
