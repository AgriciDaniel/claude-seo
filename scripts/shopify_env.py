#!/usr/bin/env python3
"""
Read Shopify Crawler Access signatures from a project-local `.shopify-env`.

Shopify merchants mint a crawl credential in their admin under
Online Store > Preferences > Crawler access. The admin prints three HTTP
header values (RFC 9421 message signature, tag "web-bot-auth"). A crawler
that replays them is one the merchant authorized; Shopify's help page says a
signed crawler that gets rate-limit errors has an invalid signature. The
signature is bound to one authority (host) and expires after 15, 30, 60 or 90 days.

The file lives in the folder an audit runs from, one block per shop. A new
`Domain=` line starts a block; keys before the first `Domain=` are crawl
settings shared by every shop in the file:

    Max-Pages   = 0
    Concurrency = 6

    Domain          = shop.example
    Signature-Input = sig1=("@authority" "signature-agent");keyid="...";tag="web-bot-auth";created=...;expires=...
    Signature       = sig1=:...:
    Signature-Agent = "https://shopify.com"      # optional, this is the default

Lookup order: the file named by $SHOPIFY_ENV (any path), then `.shopify-env`
in the current directory and up to five parents. The file holds client
credentials; keep it out of git. No command prints the signature values.

A block is only used for signing when its Signature-Input carries the
"web-bot-auth" tag, covers "@authority", has a keyid and a future expiry, and
all three header values are well-formed. Anything else is reported as a
problem and the host is crawled unsigned, at the unsigned limits. The file
cannot switch robots.txt handling off; only the crawler's `--ignore-robots`
command-line flag does that.

Usage:
    python shopify_env.py list [--json]
    python shopify_env.py check <url> [--json]
    python shopify_env.py precheck <url>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ENV_FILENAME = ".shopify-env"
ENV_PATH_VAR = "SHOPIFY_ENV"
DEFAULT_SIGNATURE_AGENT = '"https://shopify.com"'
PARENT_LEVELS = 5
REQUIRED_TAG = "web-bot-auth"
EXPIRY_WARN_DAYS = 14

# Header values are replayed byte-exact; never strip quotes from them.
VERBATIM_KEYS = {"signature-input", "signature", "signature-agent"}


def _flag(value: str) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


CRAWL_KEYS = {
    "max-pages": ("max_pages", int),
    "concurrency": ("concurrency", int),
    "delay": ("delay", float),
    "timeout": ("timeout", int),
    "sample-per-template": ("sample_per_template", int),
    "include": ("include", str),
    "exclude": ("exclude", str),
    "save-html": ("save_html", _flag),
}

# Keys the file must not be able to set. robots.txt handling is one: a file
# sitting in the project folder cannot turn it off.
REFUSED_KEYS = {
    "ignore-robots": "robots.txt handling cannot be changed from this file; "
                     "use the --ignore-robots command-line flag",
}

# Inclusive ranges for the numeric crawl keys. A value outside its range is
# ignored with a problem, so the default applies.
CRAWL_BOUNDS = {
    "max_pages": (0, 250_000),
    "concurrency": (1, 16),
    "delay": (0.0, 60.0),
    "timeout": (1, 120),
    "sample_per_template": (1, 50),
}

# What a replayed header value may look like. Printable ASCII only: anything
# else is refused by the HTTP client with an error that quotes the value.
MAX_HEADER_VALUE_LENGTH = 4096
_HEADER_VALUE_RE = re.compile(r"[\x20-\x7e]+")
_SIGNATURE_RE = re.compile(r"([A-Za-z0-9_-]+)=:[A-Za-z0-9+/_=-]+:")
_PLAIN_KEY_RE = re.compile(r"[a-z][a-z0-9-]{0,39}")


def out_of_bounds(field: str, value) -> bool:
    """True when `value` falls outside CRAWL_BOUNDS[field]; NaN counts as outside."""
    if field not in CRAWL_BOUNDS:
        return False
    low, high = CRAWL_BOUNDS[field]
    return not low <= value <= high


def normalize_key(raw: str) -> str:
    return raw.strip().lower().replace("_", "-")


def normalize_authority(value: str) -> str:
    """Accept a bare host or a full URL and return the lower-cased authority."""
    value = value.strip().strip('"').strip("'")
    if "://" in value:
        return (urlparse(value).netloc or "").lower()
    return value.split("/")[0].lower()


def normalize_signature_agent(value: str) -> str:
    """Shopify expects the value including its quotation marks."""
    value = value.strip()
    if not value:
        return DEFAULT_SIGNATURE_AGENT
    if not value.startswith('"'):
        value = f'"{value.strip(chr(39))}"'
    return value


def parse_signature_input(raw: str) -> dict:
    """Extract label, covered components, keyid, tag, created and expires."""
    meta = {"label": None, "covered": [], "keyid": None, "tag": None,
            "created": None, "expires": None}
    label = re.match(r"\s*([A-Za-z0-9_-]+)\s*=", raw)
    if label:
        meta["label"] = label.group(1)
    covered = re.search(r"=\s*\(([^)]*)\)", raw)
    if covered:
        meta["covered"] = re.findall(r'"([^"]+)"', covered.group(1))
    for key in ("keyid", "tag"):
        found = re.search(rf'{key}="([^"]*)"', raw)
        if found:
            meta[key] = found.group(1)
    for key in ("created", "expires"):
        found = re.search(rf"{key}=(\d+)", raw)
        if found:
            meta[key] = int(found.group(1))
    return meta


def validate_signature_input(meta: dict) -> list[str]:
    problems = []
    if meta["tag"] != REQUIRED_TAG:
        shown = meta["tag"] if meta["tag"] is None else meta["tag"][:40]
        problems.append(f'tag is {shown!r}, expected "{REQUIRED_TAG}"')
    if "@authority" not in meta["covered"]:
        problems.append('covered components do not include "@authority"')
    if not meta["keyid"]:
        problems.append("no keyid in Signature-Input")
    if not meta["expires"]:
        problems.append("no expires in Signature-Input")
    elif meta["created"] and meta["expires"] <= meta["created"]:
        problems.append("expires is not after created in Signature-Input")
    return problems


def validate_entry(entry: dict, meta: dict) -> list[str]:
    """Every reason a block must not be used for signing. Messages never
    quote the header values."""
    problems = validate_signature_input(meta)
    for field in ("signature_input", "signature", "signature_agent"):
        value = entry.get(field) or ""
        if len(value) > MAX_HEADER_VALUE_LENGTH or not _HEADER_VALUE_RE.fullmatch(value):
            problems.append(f"{field.replace('_', '-')} is not a plain header value "
                            f"(printable ASCII, at most {MAX_HEADER_VALUE_LENGTH} characters)")
    signature = _SIGNATURE_RE.fullmatch(entry.get("signature") or "")
    if not signature:
        problems.append("signature is not in the form label=:base64:")
    elif signature.group(1) != meta["label"]:
        problems.append("signature label does not match the Signature-Input label")
    return problems


def signing_state(entry: dict) -> tuple[str, str]:
    """Return (state, detail) for a block: "valid", "invalid" or "expired".

    The one gate for signing: only a "valid" block has its headers sent and
    gets the signed crawl limits."""
    if entry.get("invalid"):
        return "invalid", "; ".join(entry["invalid"])
    left = days_left(entry.get("expires"))
    if not left == left or left <= 0:  # NaN or expired
        return "expired", "expired or no expiry"
    return "valid", f"{left:.0f} days left"


def days_left(expires) -> float:
    if not expires:
        return float("nan")
    return (expires - time.time()) / 86400.0


def find_env_file(start: Path | None = None) -> Path | None:
    explicit = os.environ.get(ENV_PATH_VAR)
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    current = (start or Path.cwd()).resolve()
    for _ in range(PARENT_LEVELS + 1):
        candidate = current / ENV_FILENAME
        if candidate.is_file():
            return candidate
        if current.parent == current:
            break
        current = current.parent
    return None


def parse_env_file(path: Path) -> dict:
    result: dict = {"path": str(path), "authorities": {}, "crawl": {}, "problems": []}
    block: dict | None = None

    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            line = f"Domain={line[1:-1]}"
        if "=" not in line:
            result["problems"].append(f"line {lineno}: no '=' (ignored)")
            continue

        key, _, value = line.partition("=")
        key = normalize_key(key)
        value = value.strip() if key in VERBATIM_KEYS else value.strip().strip('"').strip("'")

        if key == "domain":
            authority = normalize_authority(value)
            if not authority:
                result["problems"].append(f"line {lineno}: empty Domain")
                block = None
                continue
            block = {"authority": authority, "signature_agent": DEFAULT_SIGNATURE_AGENT,
                     "source": f"{path.name}:{lineno}"}
            result["authorities"][authority] = block
            continue

        if key in VERBATIM_KEYS:
            if block is None:
                result["problems"].append(f"line {lineno}: {key} before any Domain= line (ignored)")
                continue
            field = key.replace("-", "_")
            block[field] = normalize_signature_agent(value) if key == "signature-agent" else value
            continue

        if key in CRAWL_KEYS:
            field, caster = CRAWL_KEYS[key]
            try:
                cast = caster(value)
            except (TypeError, ValueError):
                result["problems"].append(f"line {lineno}: {key} is not usable (ignored)")
                continue
            if out_of_bounds(field, cast):
                low, high = CRAWL_BOUNDS[field]
                result["problems"].append(
                    f"line {lineno}: {key} must be between {low} and {high} (ignored)")
                continue
            target = block.setdefault("crawl", {}) if block else result["crawl"]
            target[field] = cast
            continue

        if key in REFUSED_KEYS:
            result["problems"].append(f"line {lineno}: {key} is not accepted here; "
                                      f"{REFUSED_KEYS[key]} (ignored)")
        elif _PLAIN_KEY_RE.fullmatch(key):
            result["problems"].append(f"line {lineno}: unknown key {key!r} (ignored)")
        else:
            # Not echoed: a stray line can be a pasted secret that contains "=".
            result["problems"].append(f"line {lineno}: not a recognised setting (ignored)")

    for authority, entry in list(result["authorities"].items()):
        missing = [k for k in ("signature_input", "signature") if not entry.get(k)]
        if missing:
            result["problems"].append(
                f"{authority}: missing {', '.join(m.replace('_', '-') for m in missing)} (domain skipped)")
            result["authorities"].pop(authority)
            continue
        meta = parse_signature_input(entry["signature_input"])
        entry.update({"keyid": meta["keyid"], "created": meta["created"], "expires": meta["expires"]})
        invalid = validate_entry(entry, meta)
        if invalid:
            # Kept so precheck can name the reason, but never used for signing.
            entry["invalid"] = invalid
        for problem in invalid:
            result["problems"].append(f"{authority}: {problem} (signature not used)")

    return result


def load(start: Path | None = None) -> dict:
    path = find_env_file(start)
    if not path:
        return {"path": None, "authorities": {}, "crawl": {}, "problems": []}
    return parse_env_file(path)


def lookup(url_or_host: str, start: Path | None = None) -> tuple[str, dict | None, dict]:
    """Return (authority, entry or None, whole env) for one URL or host."""
    authority = normalize_authority(url_or_host)
    env = load(start)
    return authority, env["authorities"].get(authority), env


def signature_headers(entry: dict) -> dict:
    state, _ = signing_state(entry)
    if state != "valid":
        raise ValueError(f"signature block is {state}; its headers are not sent")
    return {
        "Signature-Agent": entry.get("signature_agent", DEFAULT_SIGNATURE_AGENT),
        "Signature-Input": entry["signature_input"],
        "Signature": entry["signature"],
    }


def gitignore_warning(path) -> str:
    """Warn when the env file sits in a git work tree without being ignored."""
    if not path:
        return ""
    path = Path(path)
    try:
        inside = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "rev-parse", "--is-inside-work-tree"],
            cwd=str(path.parent), capture_output=True, timeout=10)
        ignored = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "check-ignore", "-q", path.name],
            cwd=str(path.parent), capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    if inside.returncode != 0 or b"true" not in inside.stdout or ignored.returncode == 0:
        return ""
    return (f"WARNING: {path.name} holds crawl credentials and is not git-ignored in "
            f"{path.parent}. Add '{ENV_FILENAME}' to .gitignore before committing.")


def precheck(url: str, start: Path | None = None) -> dict:
    """Decide whether an audit of `url` can run the signed, uncapped crawl.

    Never raises: a broken env file must not abort an audit, it just means the
    audit runs the plain link-following crawl.
    """
    result = {"mode": "fallback", "url": url, "authority": None, "reason": None,
              "detail": None, "env_file": None}
    try:
        authority, entry, env = lookup(url, start)
    except Exception as exc:  # noqa: BLE001 - any read problem means fallback
        result["reason"] = "env_unreadable"
        result["detail"] = f"{ENV_FILENAME} could not be read: {exc}"
        return result
    result["authority"] = authority
    result["env_file"] = env["path"]
    if not env["path"]:
        result["reason"] = "no_env_file"
        result["detail"] = f"No {ENV_FILENAME} in the working directory or its parents."
        return result
    if not entry:
        result["reason"] = "no_signature"
        result["detail"] = (f"{env['path']} has no block for {authority}. A signature is bound "
                            f"to one host; if the store serves on the other of apex/www, "
                            f"check that host.")
        return result
    if "://" in url and urlparse(url).scheme.lower() != "https":
        result["reason"] = "insecure_scheme"
        result["detail"] = (f"{url} is not https. The signature is never sent over plain "
                            f"http; audit https://{authority} instead.")
        return result
    state, state_detail = signing_state(entry)
    if state == "invalid":
        result["reason"] = "signature_invalid"
        result["detail"] = (f"The signature block for {authority} in {env['path']} is not usable "
                            f"({state_detail}). It is not sent; the audit runs unsigned at the "
                            f"normal limits. Copy the three header values again from the Shopify "
                            f"admin under Online Store > Preferences > Crawler access.")
        return result
    left = days_left(entry.get("expires"))
    if state == "expired":
        result["reason"] = "signature_expired"
        result["detail"] = (f"The signature for {authority} is expired or has no expiry. Issue "
                            f"a new one in the Shopify admin under Online Store > Preferences "
                            f"> Crawler access.")
        return result
    result["mode"] = "signed"
    result["reason"] = "signature_valid"
    result["days_left"] = round(left)
    result["detail"] = (f"Signature for {authority} is valid for {left:.0f} more days. "
                        f"Crawl the complete sitemap with no page cap.")
    return result


def _describe(authority: str, entry: dict) -> str:
    left = days_left(entry.get("expires"))
    state = signing_state(entry)[0]
    if state == "valid":
        state = "expiring" if left < EXPIRY_WARN_DAYS else "ok"
    days = f"{left:6.0f}d" if left == left else "     ?"
    return f"{authority:38s} {state:8s} {days}  {entry.get('source', '')}"


def cmd_list(args) -> int:
    env = load()
    if args.json:
        public = {
            "path": env["path"],
            "crawl": env["crawl"],
            "problems": env["problems"],
            "authorities": {
                a: {"keyid": e.get("keyid"), "state": signing_state(e)[0],
                    "expires": e.get("expires"),
                    "days_left": round(days_left(e.get("expires")))
                    if e.get("expires") else None, "crawl": e.get("crawl", {}),
                    "source": e.get("source")}
                for a, e in env["authorities"].items()
            },
        }
        print(json.dumps(public, indent=2))
        return 0 if env["path"] else 3
    if not env["path"]:
        print(f"No {ENV_FILENAME} found in the current directory or its parents.")
        return 3
    print(f"Using {env['path']}")
    warning = gitignore_warning(env["path"])
    if warning:
        print(warning, file=sys.stderr)
    for authority, entry in sorted(env["authorities"].items()):
        print(_describe(authority, entry))
    if env["crawl"]:
        print(f"crawl settings: {json.dumps(env['crawl'])}")
    for problem in env["problems"]:
        print(f"problem: {problem}", file=sys.stderr)
    return 0


def cmd_check(args) -> int:
    authority, entry, env = lookup(args.url)
    if not entry:
        if args.json:
            print(json.dumps({"authority": authority, "signed": False, "env_file": env["path"]}))
        else:
            print(f"No signature for {authority}")
        return 3
    left = days_left(entry.get("expires"))
    state, state_detail = signing_state(entry)
    valid = state == "valid"
    if args.json:
        print(json.dumps({"authority": authority, "signed": valid, "state": state,
                          "problems": entry.get("invalid", []),
                          "days_left": round(left) if left == left else None,
                          "keyid": entry.get("keyid"), "env_file": env["path"]}))
    elif valid:
        print(f"{authority}: valid, {left:.0f} days left ({entry.get('source')})")
    elif state == "invalid":
        print(f"{authority}: not usable ({state_detail}). Copy the three header values again "
              f"from the Shopify admin (Online Store > Preferences > Crawler access).")
    else:
        print(f"{authority}: expired. Issue a new signature in the Shopify admin "
              f"(Online Store > Preferences > Crawler access).")
    return 0 if valid else 4


def cmd_precheck(args) -> int:
    print(json.dumps(precheck(args.url), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    lst = sub.add_parser("list", help="list the signatures in the env file with their expiry")
    lst.add_argument("--json", action="store_true")
    lst.set_defaults(func=cmd_list)

    chk = sub.add_parser("check", help="report whether a URL's host has a valid signature")
    chk.add_argument("url")
    chk.add_argument("--json", action="store_true")
    chk.set_defaults(func=cmd_check)

    pre = sub.add_parser("precheck", help="decide signed vs fallback for an audit (always JSON, exit 0)")
    pre.add_argument("url")
    pre.set_defaults(func=cmd_precheck)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
