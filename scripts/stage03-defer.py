#!/usr/bin/env python3
"""Defer browser-only conflicts during the Stage 03 WebView-first port.

For each given file in workspace/port, every zdiff3 conflict block is
resolved to the target ("ours") side, and the base and patch ("theirs")
sides are appended to workspace/stage03-deferred.jsonl with the patch being
applied, so a later browser pass can re-apply them. The file is staged.

  scripts/stage03-defer.py "reason" FILE...

Only for files System WebView does not compile (browser UI). Never use it for
WebView-compiled code or build files.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(ROOT, "workspace", "port")
LOG = os.path.join(ROOT, "workspace", "stage03-deferred.jsonl")
PAT = re.compile(r"^<<<<<<< [^\n]*\n(.*?)^\|\|\|\|\|\|\| [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n",
                 re.S | re.M)


def main():
    reason, files = sys.argv[1], sys.argv[2:]
    with open(os.path.join(REPO, ".git", "stage03-current")) as f:
        order = int(f.read().strip())
    with open(os.path.join(REPO, ".git", "rebase-apply", "final-commit")) as f:
        subject = f.readline().strip()
    with open(LOG, "a") as log:
        for rel in files:
            path = os.path.join(REPO, rel)
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
            blocks = PAT.findall(text)
            if not blocks:
                sys.exit("no zdiff3 conflict blocks in %s" % rel)
            for ours, base, theirs in blocks:
                log.write(json.dumps({"order": order, "subject": subject, "file": rel,
                                      "reason": reason, "base": base, "patch": theirs,
                                      "target": ours}) + "\n")
            text = PAT.sub(lambda m: m.group(1), text)
            if "<<<<<<<" in text or ">>>>>>>" in text:
                sys.exit("unparsed markers left in %s" % rel)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            subprocess.run(["git", "-C", REPO, "add", "--", rel], check=True)
            print("deferred %d block(s) in %s" % (len(blocks), rel))


if __name__ == "__main__":
    main()
