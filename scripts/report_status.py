"""Summarize collection health without rendering untrusted posting text."""
import json
import sys
from pathlib import Path


def summarize(report):
    collection = report["collection"]
    expected = collection["requested_boards"]
    successful = sum(task["status"] == "done" for task in collection["tasks"])
    counts = (
        f"Successful board snapshots: **{successful}/{expected}**.",
        f"Pay confirmed above the floor: **{len(report['verified_above_floor'])}**.",
        f"Pay to confirm: **{len(report['pay_to_confirm'])}**.",
    )
    lines = ["## VacHunter shortlist", "", *counts, ""]
    if successful < expected:
        lines += ["Coverage was incomplete. See the JSON artifact for board status.", ""]
    lines += ["Download **vachunter-shortlist** for direct application URLs.", ""]
    return "\n".join(lines), successful > 0


if __name__ == "__main__":
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    markdown, healthy = summarize(report)
    print(markdown)
    raise SystemExit(0 if healthy else 1)
