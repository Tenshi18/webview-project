#!/usr/bin/env python3
"""Inventory the Cromite patch series.

Reads only the checked-out Cromite submodule and writes deterministic reports:
the same repository state always yields byte-identical output (no timestamps,
no network access, no locale-dependent ordering).

Outputs (into --out, default <repo>/reports):
  patch-series-integrity.md, patch-inventory.csv, patch-dependencies.md,
  affected-files.txt, affected-files.json, patch-file-map.json

Classification, relevance and risk columns are rule-based triage. They are
derived from patch contents but are not a substitute for review.
"""

import argparse
import collections
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

SERIES = "build/cromite_patches_list.txt"
PATCH_DIR = "build/patches"

# Chromium paths that live in separate repositories (git submodules / DEPS) and
# are touched, or plausibly touched, by the series. Verified against .gitmodules
# of Chromium tags 153.0.8010.37 and 158.0.8127.92.
EXTERNAL_ROOTS = (
    "third_party/boringssl/src",
    "third_party/devtools-frontend/src",
    "third_party/freetype/src",
    "third_party/libvpx/source/libvpx",
    "third_party/skia",
    "v8",
)

LARGE_LINES = 2000
LARGE_BYTES = 100_000

ENGINE_PREFIXES = (
    "base/", "cc/", "content/", "device/", "gpu/", "media/", "mojo/", "net/",
    "sandbox/", "services/", "skia/", "third_party/blink/", "third_party/skia/",
    "third_party/boringssl/", "third_party/freetype/", "third_party/libvpx/",
    "ui/", "url/", "v8/",
)
WEBVIEW_PREFIXES = ("android_webview/", "tools/system_webview")
BUILD_PREFIXES = ("build/", "build_overrides/", "tools/")
UI_PREFIXES = ("chrome/", "extensions/", "components/browser_ui/", "rlz/")


# --------------------------------------------------------------------------
# Series parsing (mirrors tools/images/cromite-source/apply-cromite-patches.sh
# and tools/apply-all-patch.sh)
# --------------------------------------------------------------------------

def parse_series(path):
    data = path.read_bytes().decode("utf-8")
    lines = data.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    records = []
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text:
            kind = "blank"
        elif text.startswith("#"):
            kind = "comment"
        elif text[0] in "-=" or (text[0] == "1" and text.endswith(".patch")):
            kind = "directive"
        elif text.endswith(".patch") and len(text.split()) == 1:
            kind = "patch"
        else:
            kind = "other"
        records.append({"line": number, "kind": kind, "text": raw})
    return records, data


# --------------------------------------------------------------------------
# Patch parsing
# --------------------------------------------------------------------------

_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13,
            '"': 34, "\\": 92}


def unquote(token):
    """Decode a git C-style quoted path; pass unquoted tokens through."""
    if not (len(token) >= 2 and token[0] == '"' and token[-1] == '"'):
        return token
    body, out, i = token[1:-1], bytearray(), 0
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out += ch.encode("utf-8", "surrogateescape")
            i += 1
        elif body[i + 1] in "01234567":
            out.append(int(body[i + 1:i + 4], 8))
            i += 4
        else:
            out.append(_ESCAPES[body[i + 1]])
            i += 2
    return out.decode("utf-8", "surrogateescape")


def strip_prefix(path):
    return path[2:] if path[:2] in ("a/", "b/") else path


def split_git_header(rest):
    """Split the argument of a 'diff --git' line into (old, new)."""
    quoted = r'"(?:[^"\\]|\\.)*"'
    m = re.fullmatch(rf"({quoted}) ({quoted}|b/.*)", rest) or \
        re.fullmatch(rf"(a/.*) ({quoted})", rest)
    if m:
        return strip_prefix(unquote(m[1])), strip_prefix(unquote(m[2]))
    half = (len(rest) - 5) // 2
    if half > 0 and rest == f"a/{rest[2:2 + half]} b/{rest[2:2 + half]}":
        return rest[2:2 + half], rest[2:2 + half]
    parts = rest.split(" b/")
    if len(parts) == 2:
        return strip_prefix(parts[0]), parts[1]
    return None, None  # resolved from rename/copy/---/+++ lines


def header_path(line):
    value = line[4:].split("\t")[0]
    value = unquote(value)
    return None if value == "/dev/null" else strip_prefix(value)


HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def parse_diffs(lines, start, anomalies):
    files, i, n = [], start, len(lines)
    while i < n:
        line = lines[i]
        if not line.startswith("diff --git "):
            if line.rstrip() not in ("", "--") and not re.fullmatch(r"\d+(\.\d+)+", line.rstrip()):
                anomalies.append(f"line {i + 1}: unexpected content outside a file block")
            i += 1
            continue
        old, new = split_git_header(line[len("diff --git "):].rstrip("\r"))
        f = {"op": "modify", "old_path": old, "new_path": new, "binary": False,
             "new_file_mode": None, "old_mode": None, "new_mode": None,
             "index": None, "similarity": None, "hunks": 0, "added_lines": 0,
             "deleted_lines": 0, "bytes": 0, "_add": [], "_ctx": [], "_del": []}
        first = i
        i += 1
        while i < n and not lines[i].startswith("diff --git "):
            line = lines[i]
            m = HUNK_RE.match(line)
            if m:
                old_left = int(m[1]) if m[1] is not None else 1
                new_left = int(m[2]) if m[2] is not None else 1
                f["hunks"] += 1
                i += 1
                while i < n and (old_left > 0 or new_left > 0):
                    body = lines[i]
                    tag = body[:1]
                    if tag == "+":
                        new_left -= 1
                        f["added_lines"] += 1
                        f["_add"].append(body[1:])
                    elif tag == "-":
                        old_left -= 1
                        f["deleted_lines"] += 1
                        f["_del"].append(body[1:])
                    elif tag in (" ", "", "\r"):
                        old_left -= 1
                        new_left -= 1
                        f["_ctx"].append(body[1:])
                    elif tag != "\\":
                        break
                    i += 1
                if old_left or new_left:
                    anomalies.append(f"line {i + 1}: hunk line count mismatch in {f['new_path']}")
                continue
            if line.startswith("new file mode "):
                f["op"], f["new_file_mode"] = "add", line.split()[-1]
            elif line.startswith("deleted file mode "):
                f["op"] = "delete"
            elif line.startswith("old mode "):
                f["old_mode"] = line.split()[-1]
            elif line.startswith("new mode "):
                f["new_mode"] = line.split()[-1]
            elif line.startswith("similarity index "):
                f["similarity"] = line.split()[-1]
            elif line.startswith(("rename from ", "copy from ")):
                f["op"] = line.split()[0]
                f["old_path"] = unquote(line.split(" ", 2)[2].rstrip("\r"))
            elif line.startswith(("rename to ", "copy to ")):
                f["new_path"] = unquote(line.split(" ", 2)[2].rstrip("\r"))
            elif line.startswith("index "):
                m = re.match(r"index ([0-9a-f]+)\.\.([0-9a-f]+)(?: (\d+))?", line)
                if m:
                    f["index"] = {"old": m[1], "new": m[2], "mode": m[3]}
            elif line.startswith("--- "):
                p = header_path(line)
                if p is None:
                    f["op"] = "add"
                elif f["old_path"] is None:
                    f["old_path"] = p
            elif line.startswith("+++ "):
                p = header_path(line)
                if p is None:
                    f["op"] = "delete"
                elif f["new_path"] is None:
                    f["new_path"] = p
            elif line.startswith(("GIT binary patch", "Binary files ")):
                f["binary"] = True
                i += 1
                while i < n and not lines[i].startswith("diff --git "):
                    i += 1
                break
            elif line.startswith("\\ "):
                pass  # "\\ No newline at end of file" following the last counted hunk line
            elif line.rstrip() == "--":
                i += 1
                break
            elif line.strip():
                anomalies.append(f"line {i + 1}: unrecognised line in block for {f['new_path']}")
            i += 1
        if f["old_path"] is None or f["new_path"] is None:
            anomalies.append(f"line {first + 1}: could not determine paths")
            f["old_path"] = f["old_path"] or f["new_path"] or "?"
            f["new_path"] = f["new_path"] or f["old_path"]
        f["bytes"] = sum(len(x.encode("utf-8", "surrogateescape")) + 1 for x in lines[first:i])
        files.append(f)
    return files


def parse_patch(path):
    raw = path.read_bytes()
    lines = raw.decode("utf-8", "surrogateescape").split("\n")
    start = next((i for i, l in enumerate(lines) if l.startswith("diff --git ")), len(lines))
    header = lines[:start]
    fields = {"From": "", "Date": "", "Subject": ""}
    current = None
    body_start = 0
    for i, line in enumerate(header):
        m = re.match(r"(From|Date|Subject): ?(.*)", line)
        if m and not fields[m[1]]:
            current, fields[m[1]] = m[1], m[2].strip()
        elif current and line[:1] in (" ", "\t"):
            fields[current] += " " + line.strip()
        elif not line.strip() and fields["Subject"]:
            body_start = i + 1
            break
        else:
            current = None
    end = next((i for i in range(len(header) - 1, -1, -1) if header[i].rstrip() == "---"), len(header))
    anomalies = []
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        "author": fields["From"],
        "date": fields["Date"],
        "subject": fields["Subject"],
        "message": "\n".join(header[body_start:end]).strip() if body_start else "",
        "files": parse_diffs(lines, start, anomalies),
        "anomalies": anomalies,
    }


# --------------------------------------------------------------------------
# Content analysis
# --------------------------------------------------------------------------

def external_root(path):
    return next((r for r in EXTERNAL_ROOTS if path == r or path.startswith(r + "/")), None)


def effective_path(path):
    """Map cromite_flags/<mirrored file>/<name>.inc to the upstream file it extends."""
    if path.startswith("cromite_flags/"):
        parts = path[len("cromite_flags/"):].split("/")[:-1]
        if parts:
            parts[-1] = re.sub(r"_(cc|h|java|json5|gn)$", r".\1", parts[-1])
            return "/".join(parts)
    return path


def component(path):
    p = effective_path(path).split("/")
    if p[:3] == ["third_party", "blink", "renderer"] and len(p) > 4:
        return "/".join(p[:4])
    if len(p) == 1:
        return "(root)"
    return "/".join(p[:2]) if len(p) > 2 else p[0]


FEATURE_RES = (
    ("cromite_feature", re.compile(r"\bCROMITE_FEATURE\(\s*(k\w+)\s*,")),
    ("set_enabled", re.compile(r"\bSET_CROMITE_FEATURE_ENABLED(?:_W_NAMESPACE)?\(\s*(?:[\w:]+\s*,\s*)?(k\w+)")),
    ("set_disabled", re.compile(r"\bSET_CROMITE_FEATURE_DISABLED(?:_W_NAMESPACE)?\(\s*(?:[\w:]+\s*,\s*)?(k\w+)")),
    ("base_feature", re.compile(r"\bBASE_FEATURE\(\s*(k\w+)\s*,")),
)
RUNTIME_NAME_RE = re.compile(r"""\bname:\s*["'](\w+)["']""")
SWITCH_DEF_RE = re.compile(r"""\bconst char (k\w+)\[\]\s*=""")


def feature_info(files):
    flags = collections.defaultdict(set)
    for f in files:
        text = "\n".join(f["_add"])
        for kind, rx in FEATURE_RES:
            for name in rx.findall(text):
                if name not in ("kFeature",):
                    flags[kind].add(name)
        if effective_path(f["new_path"]).endswith("runtime_enabled_features.json5"):
            flags["runtime_feature"].update(RUNTIME_NAME_RE.findall(text))
    return {k: sorted(v) for k, v in sorted(flags.items())}


# (category, subject/path regex, added-line regex, weight threshold)
TOPICS = (
    ("DOM geometry and ClientRects", r"client.?rects?\b", r"GetNoiseFactor[XY]|getClientRects", 1),
    ("canvas and TextMetrics", r"canvas|textmetrics|measuretext|webgl", r"FingerprintingCanvas|TextMetrics::Shuffle", 1),
    ("audio", r"audio|speechsynthesis|speech.?recognition", r"AudioContextShuffle", 1),
    ("fonts", r"font", None, 1),
    ("WebRTC", r"webrtc|web-rtc|peerconnection", r"\bkWebRtc\w+", 2),
    ("Client Hints", r"client.?hint|user.?agent", r"\bClientHintsOverride", 2),
    ("speculative loading", r"preconnect|prefetch|prerender|predictor|preload|speculat|preloading", None, 1),
    ("navigator and workers", r"navigator|shared.?worker|service.?worker|battery|hardware.?concurrency|device.?memory|getvoices|keyboard", None, 1),
    ("browser fingerprinting mitigations", r"fingerprint|entropy|high.?precision|timer.?resolution|normali[sz]", r"[Ff]ingerprint", 3),
    ("content blocking", r"eyeo|adblock|content.?filter", None, 1),
    ("extensions", r"extension", None, 1),
    ("Chromium security hardening", r"stack.?protector|hardening|\bcfi\b|fwrapv|(?<!privacy.)sandbox|certificate|\btls\b|mte\b|backupref|dangling|gwp.?asan|https.?only|mixed.?content|64-bit|jit", None, 1),
    ("networking", r"network|\bdns\b|\bdoh\b|proxy|cookie|\bhttp|referr?er|\bquic\b|socket|partition|hsts|headers?\b", None, 1),
)

# Corrections from reading the patch contents where the rules above misjudge.
CATEGORY_OVERRIDES = {
    "Disable-plugins-enumeration.patch": ("navigator and workers", "removes plugin enumeration in local_frame.cc"),
    "Disable-prefers-reduced-motion.patch": ("engine behaviour (other)", "changes the reduced-motion preference in ui/ on Android, Linux and Windows"),
    "Disable-minikin-hyphenation.patch": ("fonts", "GN switch for Blink's minikin hyphenation"),
    "Allows-v8-to-be-build-in-non-debug-mode-while-Chromium-is-in-debug-mode.patch": ("build infrastructure", "changes v8 BUILD.gn and the snapshot file writer"),
}


def classify(name, patch):
    files = patch["files"]
    paths = [effective_path(f["new_path"]) for f in files]
    title = f"{name} {patch['subject']}".lower()
    added = "\n".join(l for f in files for l in f["_add"])
    weights = collections.Counter()
    for f, p in zip(files, paths):
        weights[p] += f["added_lines"] + f["deleted_lines"] + 1
    total = sum(weights.values()) or 1

    def share(prefixes):
        return sum(w for p, w in weights.items() if p.startswith(prefixes)) / total

    secondary, why = [], {}
    for cat, name_rx, add_rx, threshold in TOPICS:
        m = re.search(name_rx, title)
        if m:
            secondary.append(cat)
            why[cat] = f"title mentions '{m[0]}'"
            continue
        if add_rx and len(re.findall(add_rx, added)) >= threshold:
            secondary.append(cat)
            why[cat] = f"added lines match /{add_rx}/"
    title_hits = [c for c in secondary if why[c].startswith("title")]
    structural = []
    if share(WEBVIEW_PREFIXES) >= 0.5 or "webview" in title:
        structural.append(("Android WebView", f"{share(WEBVIEW_PREFIXES):.0%} of changed lines under android_webview/ or title mentions WebView"))
    if share(BUILD_PREFIXES) >= 0.5 or (paths and all(p.endswith((".gn", ".gni", ".gyp", "DEPS")) for p in paths)):
        structural.append(("build infrastructure", f"{share(BUILD_PREFIXES):.0%} of changed lines are build/tooling files"))
    if re.search(r"cromite|bromite", title) and re.search(r"support|infrastructure|utils|framework|\btest", title) \
            or re.search(r"infrastructure", title):
        structural.append(("shared Cromite infrastructure", "title names Cromite/Bromite infrastructure"))
    platform = re.search(r"\(?\b(win|windows|linux|flatpak)\b", title)
    platform_share = sum(w for p, w in weights.items()
                         if re.search(r"(_win|_linux|_posix|/win/|/linux/|/installer/(mini_installer|setup|linux))", p)) / total
    if platform or platform_share >= 0.5:
        structural.append(("platform-specific functionality", "title or majority of paths are Windows/Linux specific"))

    fallback = []
    if share(("third_party/blink/",)) >= 0.4:
        fallback.append(("Blink", f"{share(('third_party/blink/',)):.0%} of changed lines in Blink"))
    if share(("net/", "services/network/")) >= 0.4:
        fallback.append(("networking", "majority of changed lines in net/ or services/network/"))
    if share(UI_PREFIXES) >= 0.6:
        fallback.append(("browser-only UI", f"{share(UI_PREFIXES):.0%} of changed lines in browser-layer directories"))

    if structural:
        primary, reason = structural[0]
    elif title_hits:
        primary, reason = title_hits[0], why[title_hits[0]]
    elif fallback:
        primary, reason = fallback[0]
    elif secondary:
        primary, reason = secondary[0], why[secondary[0]]
    elif share(ENGINE_PREFIXES) >= 0.3:
        primary, reason = "engine behaviour (other)", "engine directories without a more specific topic"
    elif share(("components/",)) >= 0.4:
        primary, reason = "shared components (other)", "majority of changed lines under components/"
    else:
        primary, reason = "browser-only UI", "no engine, WebView or topic evidence"
    if name in CATEGORY_OVERRIDES:
        primary, reason = CATEGORY_OVERRIDES[name]
        reason = "manual override: " + reason
    others = [c for c, _ in structural + fallback] + secondary
    others = sorted(set(others) - {primary})
    return primary, others, reason


def webview_relevance(files):
    code = [effective_path(f["new_path"]) for f in files]
    code = [p for p in code if not re.search(r"\.(grdp?|xtb|md|png|webp|svg)$|/test/|_unittest|_browsertest", p)]
    direct = sorted({p for p in code if p.startswith(WEBVIEW_PREFIXES)})
    engine = sorted({p for p in code if p.startswith(ENGINE_PREFIXES) and not p.startswith("ui/webui/")})
    shared = sorted({p for p in code if p.startswith("components/") and not p.startswith("components/browser_ui/")})
    build = sorted({p for p in code if p.startswith(("build/", "build_overrides/")) or p in ("BUILD.gn", "DEPS")})
    if direct:
        return "direct", f"WebView files: {len(direct)} (e.g. {direct[0]})"
    if engine:
        return "high", f"engine files: {len(engine)} (e.g. {engine[0]})"
    if shared:
        return "possible", f"components/ files: {len(shared)}; inclusion in system_webview_apk needs GN analysis"
    if build:
        return "build", f"build files: {len(build)} (e.g. {build[0]})"
    return "low", "no WebView, engine, shared-component or build code paths"


def keyword_relevance(name, patch, strong, weak):
    title = f"{name} {patch['subject']}".lower()
    m = re.search(strong, title)
    if m:
        return "high", f"title: '{m[0]}'"
    m = re.search(strong, patch["message"].lower())
    if m:
        return "medium", f"message: '{m[0]}'"
    m = re.search(weak, title + "\n" + patch["message"].lower())
    if m:
        return "low", f"weak signal: '{m[0]}'"
    return "none", "no keyword evidence"


PRIVACY_STRONG = r"fingerprint|privacy|tracking|partition|telemetry|referr?er|cookie|metrics|field.?trial|variations|client.?hint|user.?agent|leak|webrtc|safe.?browsing|reporting|do.?not.?track|global privacy"
PRIVACY_WEAK = r"google|remote|disable|network|history|permission|setting"
SECURITY_STRONG = r"security|(?<!privacy.)sandbox|certificate|\btls\b|hardening|stack.?protector|\bcfi\b|fwrapv|dangling|backupref|\bmte\b|gwp.?asan|exploit|vulnerab|\bcve\b|https.?only|mixed.?content|\bjit\b|64-bit|use.after.free"
SECURITY_WEAK = r"permission|password|isolation|partition|unsafe|insecure|block"


def porting_risk(files, introduced):
    upstream = [f for f in files if f["op"] != "add" and f["old_path"] not in introduced]
    hunks = sum(f["hunks"] for f in upstream)
    hot = sum(1 for f in upstream if f["old_path"].startswith(
        ("third_party/blink/", "content/", "base/", "chrome/browser/", "net/", "v8/", "services/")))
    external = sum(1 for f in files if external_root(f["new_path"]))
    binary = sum(1 for f in files if f["binary"])
    score = len(upstream) + 0.5 * hunks + 0.5 * hot + 3 * external + 2 * binary
    level = "high" if score >= 40 else "medium" if score >= 10 else "low"
    return level, f"score {score:g} ({len(upstream)} upstream files, {hunks} hunks, {external} external-repo files, {binary} binary)"


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------

def significant(line):
    s = line.strip()
    return s if len(s) >= 30 and not s.startswith(("//", "#include", "import ", "*", "/*", "<!--")) \
        and re.search(r"[A-Za-z]{4}", s) else None


def build_dependencies(patches):
    creators = {}  # path -> order of the patch that creates it
    order_problems = []
    first_touch = {}
    for p in patches:
        for f in p["files"]:
            new = f["new_path"]
            if f["op"] in ("add", "rename", "copy"):
                if new in creators:
                    order_problems.append((p["order"], f"re-creates {new}, already created by #{creators[new]}"))
                elif new in first_touch:
                    order_problems.append((p["order"], f"creates {new}, but #{first_touch[new]} modified it earlier"))
                creators.setdefault(new, p["order"])
            else:
                first_touch.setdefault(f["old_path"], p["order"])

    confirmed = collections.defaultdict(lambda: collections.defaultdict(set))  # later -> earlier -> evidence
    suspected = []

    for p in patches:
        for f in p["files"]:
            if f["op"] != "add":
                owner = creators.get(f["old_path"])
                if owner and owner < p["order"]:
                    confirmed[p["order"]][owner].add(f"{f['op']}s file created there: {f['old_path']}")
                elif owner and owner > p["order"]:
                    suspected.append((p["order"], owner, f"{f['op']}s {f['old_path']} before the patch that creates it"))

    # Cromite-introduced symbols (features, runtime features, switches)
    removed_defs = set()
    for p in patches:
        for f in p["files"]:
            gone = "\n".join(f["_del"])
            for _, rx in FEATURE_RES:
                removed_defs.update(rx.findall(gone))
            removed_defs.update(SWITCH_DEF_RE.findall(gone))
            removed_defs.update(RUNTIME_NAME_RE.findall(gone))
    definers = collections.defaultdict(set)
    for p in patches:
        info = p["features"]
        for kind in ("cromite_feature", "base_feature"):
            for sym in info.get(kind, []):
                definers[sym].add(p["order"])
        for f in p["files"]:
            for sym in SWITCH_DEF_RE.findall("\n".join(f["_add"])):
                definers[sym].add(p["order"])
        for sym in info.get("runtime_feature", []):
            definers[sym + "Enabled"].add(p["order"])
    symbols = {s: min(o) for s, o in definers.items()
               if len(o) == 1 and len(s) >= 8 and s not in removed_defs
               and s.removesuffix("Enabled") not in removed_defs}
    tokens = {}
    for p in patches:
        add, old = set(), set()
        for f in p["files"]:
            for l in f["_add"]:
                add.update(re.findall(r"\w{8,}", l))
            for l in f["_ctx"] + f["_del"]:
                old.update(re.findall(r"\w{8,}", l))
        # RuntimeEnabledFeatures::SetXEnabled(...) uses the same feature
        add |= {t[3:] for t in add if t.startswith("Set") and t.endswith("Enabled")}
        tokens[p["order"]] = (add, old)
    for sym, owner in sorted(symbols.items()):
        preexisting = any(sym in tokens[p["order"]][1] for p in patches if p["order"] < owner)
        if preexisting:
            continue
        for p in patches:
            n = p["order"]
            add, old = tokens[n]
            if n > owner and (sym in add or sym in old):
                confirmed[n][owner].add(f"references symbol introduced there: {sym}")
            elif n < owner and sym in add:
                suspected.append((n, owner, f"added lines reference {sym}, which is first defined later"))

    # includes / imports of files created by another patch
    include_rx = re.compile(r"""(?:#include\s+"|import\(\s*"//|"//)([\w./+-]+\.(?:h|inc|cc|gni|mojom|grdp|json5))\"""")
    for p in patches:
        n = p["order"]
        for f in p["files"]:
            for target in include_rx.findall("\n".join(f["_add"])):
                owner = creators.get(target)
                if owner and owner < n:
                    confirmed[n][owner].add(f"includes file created there: {target}")
                elif owner and owner > n:
                    suspected.append((n, owner, f"includes {target}, which is created later"))

    # textual: a patch's context/removed lines contain lines an earlier patch added to the same file
    by_file = collections.defaultdict(list)
    for p in patches:
        for f in p["files"]:
            by_file[f["old_path"]].append((p["order"], f))
    shared = collections.Counter()
    for path, touches in sorted(by_file.items()):
        added, seen_old = {}, set()
        for n, f in touches:
            olds = {s for s in map(significant, f["_ctx"] + f["_del"]) if s}
            for s in sorted(olds):
                owner = added.get(s)
                if owner and owner != n:
                    confirmed[n][owner].add(f"context/removed line added there, in {path}")
            seen_old |= olds
            for s in map(significant, f["_add"]):
                if s and s not in seen_old:
                    added[s] = n
        orders = sorted({n for n, _ in touches})
        if f["op"] != "add" and not path.startswith("cromite_flags/"):
            for a, b in zip(orders, orders[1:]):
                shared[(b, a)] += 1

    inferred = collections.defaultdict(lambda: collections.defaultdict(set))
    series = collections.defaultdict(list)
    for p in patches:
        m = re.match(r"(eyeo)-", p["name"], re.I)
        if m or p["name"].startswith("Eyeo-"):
            series["eyeo"].append(p["order"])
    for key, orders in sorted(series.items()):
        for a, b in zip(orders, orders[1:]):
            if a not in confirmed.get(b, {}):
                inferred[b][a].add(f"same '{key}' naming series")
    for (b, a), count in sorted(shared.items()):
        if a not in confirmed.get(b, {}):
            inferred[b][a].add(f"adjacent edits to {count} shared file(s)")

    return confirmed, inferred, sorted(set(suspected)), sorted(set(order_problems))


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------

def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def dump_json(path, value):
    path.write_text(json.dumps(value, indent=1, sort_keys=False, ensure_ascii=True) + "\n", encoding="ascii")


def integrity_report(records, data, patches, on_disk, head, release):
    kinds = collections.Counter(r["kind"] for r in records)
    refs = [r["text"].strip() for r in records if r["kind"] == "patch"]
    dups = sorted(k for k, v in collections.Counter(refs).items() if v > 1)
    missing = sorted(set(refs) - on_disk)
    unref = sorted(on_disk - set(refs))
    anomalies = [(p["order"], p["name"], a) for p in patches for a in p["anomalies"]]
    consistent = not (dups or missing or unref or kinds["other"] or kinds["directive"])
    out = [
        "# Patch series integrity", "",
        f"Cromite commit `{head}`, `build/RELEASE` = `{release}`. Generated by `scripts/inventory-patches.py`.", "",
        "## How the official scripts read the series", "",
        "- `tools/images/cromite-source/apply-cromite-patches.sh` iterates `$(cat cromite_patches_list.txt)` (whitespace-split words) and runs `git am` only on words ending in `.patch`. Blank lines and the words of comment lines are skipped.",
        "- `tools/apply-all-patch.sh` splits on newlines and gives prefixes a meaning: `#` **evaluates the rest of the line as a shell command**, `-` skips, `=` re-creates a patch, a leading `1` re-reads from the new-patch directory. Empty lines produce no word.",
        "- Consequence: the three comment lines below are harmless in the Docker apply script, but `apply-all-patch.sh` would `eval` their text (e.g. `temporary or wip patches`), which fails as an unknown command and is copied into the `_ok` list. Stage 03 should expect that noise.", "",
        "## Counts", "", "| Measure | Count |", "|---|---|",
        f"| Physical lines | {len(records)} |",
        f"| File ends with newline | {'yes' if data.endswith(chr(10)) else 'no'} |",
        f"| Blank lines | {kinds['blank']} |",
        f"| Comment lines | {kinds['comment']} |",
        f"| Special directives (`-`, `=`, `1` prefixes) | {kinds['directive']} |",
        f"| Other non-patch entries | {kinds['other']} |",
        f"| Valid patch entries | {kinds['patch']} |",
        f"| Unique referenced patches | {len(set(refs))} |",
        f"| Duplicate references | {len(dups)} |",
        f"| Referenced but missing files | {len(missing)} |",
        f"| `*.patch` files in `build/patches/` | {len(on_disk)} |",
        f"| Unreferenced patch files | {len(unref)} |",
        f"| Patch parser anomalies | {len(anomalies)} |", "",
        "## The line-count versus file-count difference", "",
        f"{len(records)} physical lines = {kinds['patch']} patch entries + {kinds['blank']} blank lines + {kinds['comment']} comment lines. "
        f"There are {len(on_disk)} patch files on disk.", "",
        "| Line | Kind | Text |", "|---|---|---|",
    ]
    out += [f"| {r['line']} | {r['kind']} | `{r['text']}` |" for r in records if r["kind"] != "patch"]
    out += ["", "## Verdict", "",
            "The series is **internally consistent**: every entry is accounted for and series and directory match one-to-one."
            if consistent else "The series is **not** internally consistent; see the lists below.", ""]
    for title, items in (("Duplicate references", dups), ("Missing files", missing), ("Unreferenced files", unref)):
        out += [f"## {title}", ""] + ([f"- `{x}`" for x in items] or ["None."]) + [""]
    out += ["## Patch parser anomalies", ""] + ([f"- #{o} `{n}`: {a}" for o, n, a in anomalies] or ["None."]) + [""]
    modes = collections.Counter(f["new_file_mode"] for p in patches for f in p["files"] if f["new_file_mode"])
    nfiles = sum(len(p["files"]) for p in patches)
    nindex = sum(1 for p in patches for f in p["files"] if f["index"])
    nbinary = sum(1 for p in patches for f in p["files"] if f["binary"])
    out += ["## Export-format properties that affect porting", "",
            f"- {nfiles} file blocks; only {nindex} carry an `index <old>..<new>` blob line ({nbinary} blocks are binary). `tools/export-single-patch.sh` deletes `index` lines for text diffs, so `git am -3` cannot reconstruct a merge base from the patches themselves.",
            "- The same script deletes `old mode`, `new mode` and ` mode change` lines, so mode changes of existing files cannot be detected from the series.",
            f"- New-file modes: " + ", ".join(f"`{k}` x {v}" for k, v in sorted(modes.items())) + ".", ""]
    return "\n".join(out)


def dependency_report(patches, confirmed, inferred, suspected, order_problems):
    name = {p["order"]: p["name"] for p in patches}
    n_conf = sum(len(v) for v in confirmed.values())
    n_inf = sum(len(v) for v in inferred.values())
    dependants = collections.Counter(a for v in confirmed.values() for a in v)
    out = ["# Patch dependencies", "", "Generated by `scripts/inventory-patches.py`.", "",
           "## Method and labels", "",
           "**Confirmed** means textual evidence in the patches: a later patch modifies a file an earlier one creates, references a feature/switch symbol or includes a file the earlier one introduces, or carries in its context/removed lines a line (30+ characters) that the earlier patch added to the same file. The textual-line rule can rarely match an identical upstream line.",
           "",
           "**Inferred** means a judgement from topic or proximity: adjacent edits to a shared file with no line-level evidence, or a shared naming series. It does not prove that order matters.",
           "",
           "No patch was applied or compiled. Symbol analysis covers only features, runtime features and switch constants; dependencies through classes, methods, GN targets or string IDs may be missing.", "",
           "## Totals", "", "| Measure | Count |", "|---|---|",
           f"| Confirmed dependency edges | {n_conf} |",
           f"| Patches with at least one confirmed dependency | {sum(1 for v in confirmed.values() if v)} |",
           f"| Inferred dependency edges | {n_inf} |",
           f"| Suspected ordering problems (reference before definition) | {len(suspected)} |",
           f"| File creation conflicts | {len(order_problems)} |", "",
           "## Suspected ordering problems", "",
           "The series applies textually in order, so these would surface only at build time, or are false positives of the text match. Review during Stage 03.", ""]
    out += [f"- #{a} `{name[a]}` -> later #{b} `{name[b]}`: {why}" for a, b, why in suspected] or ["None found."]
    out += ["", "## File creation conflicts", ""]
    out += [f"- #{a} `{name[a]}`: {why}" for a, why in order_problems] or ["None found."]
    out += ["", "## Most depended-upon patches (confirmed)", "", "| Order | Patch | Dependants |", "|---|---|---|"]
    out += [f"| {o} | `{name[o]}` | {c} |" for o, c in sorted(dependants.items(), key=lambda x: (-x[1], x[0]))[:30]]
    for title, table in (("Confirmed dependencies", confirmed), ("Inferred dependencies", inferred)):
        out += ["", f"## {title}", ""]
        for later in sorted(table):
            if not table[later]:
                continue
            out.append(f"### #{later} `{name[later]}`")
            for earlier in sorted(table[later]):
                ev = sorted(table[later][earlier])
                more = f" (+{len(ev) - 3} more)" if len(ev) > 3 else ""
                direction = "" if earlier < later else " **(later in series)**"
                out.append(f"- on #{earlier} `{name[earlier]}`{direction}: " + "; ".join(ev[:3]) + more)
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--out", type=Path, help="output directory (default <repo>/reports)")
    args = ap.parse_args()
    repo = args.repo.resolve()
    cromite = repo / "cromite"
    out = args.out or repo / "reports"
    out.mkdir(parents=True, exist_ok=True)

    head = git(cromite, "rev-parse", "HEAD")
    release = (cromite / "build/RELEASE").read_text().strip()
    records, data = parse_series(cromite / SERIES)
    on_disk = {p.relative_to(cromite / PATCH_DIR).as_posix() for p in (cromite / PATCH_DIR).rglob("*.patch")}

    patches = []
    for r in records:
        if r["kind"] != "patch":
            continue
        name = r["text"].strip()
        if name not in on_disk:
            patches.append({"order": len(patches) + 1, "line": r["line"], "name": name, "sha256": "",
                            "files": [], "anomalies": ["missing file"], "features": {}, "author": "",
                            "date": "", "subject": "", "message": "", "size": 0})
            continue
        p = parse_patch(cromite / PATCH_DIR / name)
        p.update(order=len(patches) + 1, line=r["line"], name=name)
        p["features"] = feature_info(p["files"])
        patches.append(p)

    confirmed, inferred, suspected, order_problems = build_dependencies(patches)

    # per-path view
    paths = {}
    introduced = set()

    def entry(path):
        if path not in paths:
            paths[path] = {"path": path, "origin": None, "first_patch_order": None, "first_patch": None,
                           "first_operation": None, "external_repo": external_root(path),
                           "cromite_flags_target": effective_path(path) if path.startswith("cromite_flags/") else None,
                           "renamed_from": None, "renamed_to": None, "copied_from": None,
                           "binary": False, "unusually_large": False, "added_lines": 0,
                           "deleted_lines": 0, "flags": [], "patches": []}
        return paths[path]

    def touch(path, p, f, role):
        e = entry(path)
        if e["origin"] is None:
            e.update(first_patch_order=p["order"], first_patch=p["name"], first_operation=role)
            if role in ("add", "rename_target", "copy_target"):
                e["origin"] = "cromite_introduced"
                introduced.add(path)
            elif path.startswith(("cromite_flags/", "third_party/ungoogled/")):
                e["origin"] = "uncertain"
                e["flags"].append("first reference modifies a Cromite-owned directory without creating the file")
            else:
                e["origin"] = "upstream_expected"
        e["patches"].append({"order": p["order"], "patch": p["name"], "operation": role,
                             "old_path": f["old_path"], "new_path": f["new_path"]})

    risk = {}
    for p in patches:
        risk[p["order"]] = porting_risk(p["files"], introduced)
        for f in p["files"]:
            if f["op"] in ("rename", "copy"):
                touch(f["old_path"], p, f, f"{f['op']}_source")
                touch(f["new_path"], p, f, f"{f['op']}_target")
                if f["op"] == "rename":
                    entry(f["old_path"])["renamed_to"] = f["new_path"]
                    entry(f["new_path"])["renamed_from"] = f["old_path"]
                else:
                    entry(f["new_path"])["copied_from"] = f["old_path"]
            else:
                touch(f["new_path"], p, f, f["op"])
            e = entry(f["new_path"])
            e["binary"] |= f["binary"]
            e["added_lines"] += f["added_lines"]
            e["deleted_lines"] += f["deleted_lines"]
            if f["added_lines"] + f["deleted_lines"] > LARGE_LINES or f["bytes"] > LARGE_BYTES:
                e["unusually_large"] = True
    for e in paths.values():
        if e["external_repo"]:
            e["flags"].append("possible external DEPS repository path")
        if e["binary"]:
            e["flags"].append("binary")
        if e["unusually_large"]:
            e["flags"].append("unusually large change")
    ordered = [paths[k] for k in sorted(paths)]

    # inventory CSV
    columns = ["order", "series_line", "patch_name", "sha256", "subject", "author", "date", "category",
               "secondary_categories", "affected_files", "added_files", "deleted_files", "renamed_files",
               "copied_files", "binary_files", "mode_changes", "added_lines", "deleted_lines",
               "components", "feature_flags", "build_changes", "dependencies", "webview_relevance",
               "privacy_relevance", "security_relevance", "porting_risk", "evidence"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, columns, lineterminator="\n")
    writer.writeheader()
    join = ";".join
    for p in patches:
        n, files = p["order"], p["files"]
        category, secondary, cat_why = classify(p["name"], p)
        wv, wv_why = webview_relevance(files)
        priv, priv_why = keyword_relevance(p["name"], p, PRIVACY_STRONG, PRIVACY_WEAK)
        sec, sec_why = keyword_relevance(p["name"], p, SECURITY_STRONG, SECURITY_WEAK)
        deps = []
        if confirmed.get(n):
            deps.append("confirmed:" + "|".join(map(str, sorted(confirmed[n]))))
        if inferred.get(n):
            deps.append("inferred:" + "|".join(map(str, sorted(inferred[n]))))
        writer.writerow({
            "order": n, "series_line": p["line"], "patch_name": p["name"], "sha256": p["sha256"],
            "subject": p["subject"], "author": p["author"], "date": p["date"],
            "category": category, "secondary_categories": join(secondary),
            "affected_files": join(f["new_path"] for f in files),
            "added_files": join(f["new_path"] for f in files if f["op"] == "add"),
            "deleted_files": join(f["old_path"] for f in files if f["op"] == "delete"),
            "renamed_files": join(f"{f['old_path']}=>{f['new_path']}" for f in files if f["op"] == "rename"),
            "copied_files": join(f"{f['old_path']}=>{f['new_path']}" for f in files if f["op"] == "copy"),
            "binary_files": join(f["new_path"] for f in files if f["binary"]),
            "mode_changes": join(f"{f['new_path']}:{f['old_mode']}->{f['new_mode']}" for f in files if f["new_mode"])
                            + (";" if any(f["new_mode"] for f in files) and any(f["new_file_mode"] == "100755" for f in files) else "")
                            + join(f"{f['new_path']}:new 100755" for f in files if f["new_file_mode"] == "100755"),
            "added_lines": sum(f["added_lines"] for f in files),
            "deleted_lines": sum(f["deleted_lines"] for f in files),
            "components": join(sorted({component(f["new_path"]) for f in files})),
            "feature_flags": join(f"{k}:{x}" for k, v in p["features"].items() for x in v),
            "build_changes": join(f["new_path"] for f in files
                                  if re.search(r"(\.gni?|\.gyp|(^|/)DEPS|\.gn_args)$", f["new_path"])
                                  or f["new_path"].startswith(("build/", "build_overrides/"))),
            "dependencies": ";".join(deps) or "none-detected",
            "webview_relevance": wv, "privacy_relevance": priv, "security_relevance": sec,
            "porting_risk": risk[n][0],
            "evidence": f"category: {cat_why} | webview: {wv_why} | privacy: {priv_why} | security: {sec_why} | risk: {risk[n][1]}",
        })
    (out / "patch-inventory.csv").write_bytes(buf.getvalue().encode("utf-8", "replace"))

    all_files = [f for p in patches for f in p["files"]]
    summary = {
        "patch_count": len(patches),
        "file_blocks": len(all_files),
        "unique_paths": len(ordered),
        "by_origin": dict(sorted(collections.Counter(e["origin"] for e in ordered).items())),
        "operations": dict(sorted(collections.Counter(f["op"] for f in all_files).items())),
        "binary_paths": sum(e["binary"] for e in ordered),
        "unusually_large_paths": sum(e["unusually_large"] for e in ordered),
        "external_repo_paths": dict(sorted(collections.Counter(
            e["external_repo"] for e in ordered if e["external_repo"]).items())),
        "thresholds": {"large_changed_lines": LARGE_LINES, "large_block_bytes": LARGE_BYTES},
    }
    meta = {"schema_version": 1, "generator": "scripts/inventory-patches.py",
            "cromite_commit": head, "chromium_base_version": release}
    (out / "affected-files.txt").write_text("".join(e["path"] + "\n" for e in ordered), encoding="utf-8")
    dump_json(out / "affected-files.json", {**meta, "summary": summary, "files": ordered})
    dump_json(out / "patch-file-map.json", {**meta, "patches": [
        {"order": p["order"], "series_line": p["line"], "patch": p["name"], "sha256": p["sha256"],
         "subject": p["subject"], "feature_flags": p["features"],
         "files": [{k: v for k, v in f.items() if not k.startswith("_")} for f in p["files"]]}
        for p in patches]})
    (out / "patch-series-integrity.md").write_text(
        integrity_report(records, data, patches, on_disk, head, release), encoding="utf-8")
    (out / "patch-dependencies.md").write_text(
        dependency_report(patches, confirmed, inferred, suspected, order_problems), encoding="utf-8")

    print(json.dumps(summary, indent=1))
    print("confirmed edges", sum(map(len, confirmed.values())), "inferred", sum(map(len, inferred.values())),
          "suspected", len(suspected), "creation conflicts", len(order_problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
