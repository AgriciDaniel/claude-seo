#!/usr/bin/env python3
"""Claude Banana - Direct API Fallback: Image Generation

Generate images via Gemini REST API when MCP is unavailable.
Uses only Python stdlib (no pip dependencies).

Every image costs money. The script checks the input, makes a plan with the
highest possible price and stops (exit 3). It calls the API only after a person
approved that plan (scripts/approval_gate.py of the claude-seo core). The API
key must come from GOOGLE_AI_API_KEY or GOOGLE_API_KEY.

Usage:
    generate.py --prompt "a cat in space" --model MODEL [--aspect-ratio 16:9]
                [--resolution 1K] [--thinking LEVEL] [--image-only]

The model table below is also used by edit.py, batch.py, cost_tracker.py and
presets.py.
"""

import argparse
import base64
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from decimal import ROUND_UP, Decimal
from pathlib import Path

DEFAULT_MODEL = os.environ.get("NANOBANANA_MODEL")
DEFAULT_RESOLUTION = "1K"
DEFAULT_RATIO = "1:1"
OUTPUT_DIR = Path.home() / "Documents" / "nanobanana_generated"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
# Google: "Configure a client timeout of 300 seconds or higher" for large images
# with much thinking. A paid answer must not be lost to a short timeout.
TIMEOUT_SECONDS = 300

# Prices in USD, checked 2026-12-22. Home of the prices for people:
# skills/seo-image-gen/references/gemini-models.md. Sources:
# https://ai.google.dev/gemini-api/docs/pricing and
# https://aistudio.google.com/docs/image-generation (sizes, ratios, thinking).
# `sizes` maps a size to (price of one image, output tokens of one image). `input`,
# `text` and `image` are prices per million tokens; thinking is billed as text.
_BASE_RATIOS = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")
_ALL_RATIOS = _BASE_RATIOS + ("1:4", "4:1", "1:8", "8:1")
MODELS = {
    "gemini-nano-banana-3": {
        "sizes": {"1K": ("0.0336", 1120), "2K": ("0.0504", 1680), "4K": ("0.1134", 3780), "8K": ("0.3402", 11340)},
        "input": "1.50", "text": "7.50", "image": "30", "input_limit": 131072, "output_limit": 65536,
        "ratios": _ALL_RATIOS, "thinking": ("minimal", "medium", "high"),
        "several_images": True,  # an edit can return several images (layers, segments)
    },
    "gemini-nano-banana-2.1": {
        "sizes": {"1K": ("0.0336", 1120), "2K": ("0.0504", 1680), "4K": ("0.1134", 3780)},
        "input": "1.50", "text": "7.50", "image": "30", "input_limit": 131072, "output_limit": 32768,
        "ratios": _ALL_RATIOS, "thinking": ("minimal", "medium", "high"),
    },
    "gemini-3.1-flash-image": {
        "sizes": {"512": ("0.045", 747), "1K": ("0.0672", 1120), "2K": ("0.101", 1680), "4K": ("0.1512", 2520)},
        "input": "0.50", "text": "3", "image": "60", "input_limit": 131072, "output_limit": 32768,
        "ratios": _ALL_RATIOS, "thinking": ("minimal", "high"),
    },
    "gemini-3.1-flash-lite-image": {
        "sizes": {"1K": ("0.0336", 1120)},
        "input": "0.25", "text": "1.50", "image": "30", "input_limit": 65536, "output_limit": 4096,
        "ratios": _ALL_RATIOS, "thinking": ("minimal", "high"),
    },
    "gemini-3-pro-image": {
        "sizes": {"1K": ("0.1344", 1120), "2K": ("0.1344", 1120), "4K": ("0.24", 2000)},
        "input": "2.00", "text": "12", "image": "120", "input_limit": 65536, "output_limit": 32768,
        "ratios": _BASE_RATIOS, "thinking": (),
    },
    "gemini-2.5-flash-image": {  # shuts down 2027-03-15 at the earliest
        "sizes": {"1K": ("0.039", 1290)},
        "input": "0.30", "text": "2.50", "image": "30", "input_limit": 65536, "output_limit": 32768,
        "ratios": _BASE_RATIOS, "thinking": (), "fixed_size": True,
    },
}
VALID_RATIOS = set(_ALL_RATIOS)
VALID_RESOLUTIONS = {size for model in MODELS.values() for size in model["sizes"]}
THINKING_LEVELS = ("minimal", "medium", "high")
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

_GOOGLE_API_KEY_PREFIX = "AI" + "za"
_GOOGLE_API_KEY_RE = re.compile(_GOOGLE_API_KEY_PREFIX + r"[0-9A-Za-z_-]+")
_GOOGLE_KEY_QUERY_RE = re.compile(r"([?&])key=[^&\s'\"<>)]*(&?)")
_GOOGLE_KEY_BARE_RE = re.compile(r"\bkey=[^&\s'\"<>)]*")


class RequestFailed(Exception):
    """A call that returned no image. `fields` is what the script prints."""

    def __init__(self, message, **fields):
        super().__init__(message)
        self.fields = {"error": True, **fields, "message": message}


def _redact_google_api_key(value):
    """Remove Google API keys from standalone fallback error output."""
    text = str(value)

    def drop_query_key(match):
        separator, trailing_amp = match.groups()
        if separator == "?" and trailing_amp:
            return "?"
        if separator == "&" and trailing_amp:
            return "&"
        return ""

    text = _GOOGLE_KEY_QUERY_RE.sub(drop_query_key, text)
    text = text.replace("?&", "?")
    text = _GOOGLE_KEY_BARE_RE.sub("google_api_key_redacted", text)
    return _GOOGLE_API_KEY_RE.sub("GOOGLE_API_KEY_REDACTED", text)


def fail(message, **fields):
    """Print an error as JSON and stop."""
    print(json.dumps({"error": True, **fields, "message": message}))
    sys.exit(1)


def load_gate():
    """The approval gate of the claude-seo core. Without it nothing paid may run."""
    here = Path(__file__).resolve()
    if here.parents[2].name == "extensions":
        core = here.parents[3] / "scripts"
    else:  # manual install: ~/.claude/skills/seo-image-gen/scripts beside ~/.claude/skills/seo
        core = here.parents[2] / "seo" / "scripts"
    if not (core / "approval_gate.py").is_file():
        fail(f"Cannot ask for approval: {core / 'approval_gate.py'} is missing. Install or update Claude SEO 4.0.0 or later. Nothing was done.")
    if str(core) not in sys.path:
        sys.path.insert(0, str(core))
    import approval_gate
    return approval_gate


def problem_with(model, resolution, ratio=None, thinking=None):
    """Why this request cannot be priced or sent, or None when it is fine."""
    spec = MODELS.get(model)
    if spec is None:
        return (
            f"Unknown model '{model}'. It has no checked price, so it is not used. Known: {', '.join(MODELS)}"
        )
    if resolution not in spec["sizes"]:
        return f"{model} has no size '{resolution}'. Valid: {', '.join(spec['sizes'])}"
    if ratio is not None and ratio not in spec["ratios"]:
        return f"{model} has no aspect ratio '{ratio}'. Valid: {', '.join(spec['ratios'])}"
    if thinking and thinking not in spec["thinking"]:
        return f"{model} takes no thinking level '{thinking}'. Valid: {', '.join(spec['thinking']) or 'none'}"
    return None


def list_price(model, resolution):
    """List price of one image in USD."""
    return Decimal(MODELS[model]["sizes"][resolution][0])


def highest_price(model, resolution, body, edit=False):
    """The most one call can cost, in USD.

    Google bills the input and the thinking too, and takes no limit for them in
    the request. So this counts the image, plus text and thinking up to the
    output limit of the model, plus the input.
    """
    spec = MODELS[model]
    million = Decimal(1_000_000)
    price, image_tokens = spec["sizes"][resolution]
    output = Decimal(price) + (spec["output_limit"] - image_tokens) * Decimal(spec["text"]) / million
    if edit and spec.get("several_images"):
        output = max(output, spec["output_limit"] * Decimal(spec["image"]) / million)
    # A token is at least one byte of text. For an image only the model's limit is sure.
    input_tokens = spec["input_limit"] if edit else min(len(body), spec["input_limit"])
    return output + input_tokens * Decimal(spec["input"]) / million


def cents(amount):
    """Round a price up to a full cent, as the person reads and types it."""
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_UP))


def read_key(args):
    """The API key from the environment or banana.json. Keys on argv or stdin are refused."""
    if args.api_key or args.api_key_stdin:
        print(
            "Error: --api-key (deprecated) and --api-key-stdin cannot be used for a paid call. The call starts "
            "again after approval: a key on the command line would be stored in the plan, and a key from stdin "
            "would be lost. Set GOOGLE_AI_API_KEY or GOOGLE_API_KEY. Nothing was sent.",
            file=sys.stderr,
        )
        sys.exit(2)
    key = os.environ.get("GOOGLE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.append(here)
        import setup_key

        try:
            key = setup_key.stored_key()
        except setup_key.ConfigError as exc:
            fail(str(exc))
    if not key:
        fail("No API key. Set GOOGLE_AI_API_KEY, or run setup_key.py in your own terminal window. Nothing was sent.")
    return key


def add_key_arguments(parser):
    parser.add_argument("--api-key", default=None, help="Deprecated and refused: set GOOGLE_AI_API_KEY")
    parser.add_argument("--api-key-stdin", action="store_true", help="Refused: set GOOGLE_AI_API_KEY")


def prepare_output_dir():
    """Make sure the images can be saved, before anything is paid."""
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        writable = os.access(OUTPUT_DIR, os.W_OK)
    except OSError as exc:
        fail(f"Cannot create the output folder {OUTPUT_DIR}: {exc}")
    if not writable:
        fail(f"Cannot write to the output folder {OUTPUT_DIR}")


def build_body(prompt, model, aspect_ratio, resolution, thinking_level=None, image_only=False, image=None):
    """The exact bytes of one request. `image` is (MIME type, bytes) for an edit."""
    image_config = {}
    if aspect_ratio:
        image_config["aspectRatio"] = aspect_ratio
    if not MODELS.get(model, {}).get("fixed_size"):
        image_config["imageSize"] = resolution
    config = {"responseModalities": ["IMAGE"] if image_only else ["TEXT", "IMAGE"]}
    if image_config:
        config["imageConfig"] = image_config
    if thinking_level:
        config["thinkingConfig"] = {"thinkingLevel": thinking_level}
    parts = [{"text": prompt}]
    if image:
        parts.append({"inlineData": {"mimeType": image[0], "data": base64.b64encode(image[1]).decode("ascii")}})
    return json.dumps({"contents": [{"parts": parts}], "generationConfig": config}).encode("utf-8")


def send(model, body, api_key, prefix="banana"):
    """Send one approved request and save every returned image.

    Returns (paths, text). Raises RequestFailed when there is no image.
    """
    req = urllib.request.Request(
        f"{API_BASE}/{model}:generateContent",
        data=body,
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", "replace") if e.fp else ""
        raise RequestFailed(_redact_google_api_key(error_body), status=e.code) from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        raise RequestFailed(
            f"{_redact_google_api_key(reason)}. The answer was lost; Google may still bill this call."
        ) from None

    candidates = result.get("candidates") or []
    if not candidates:
        reason = result.get("promptFeedback", {}).get("blockReason", "UNKNOWN")
        raise RequestFailed(f"No candidates returned. Reason: {reason}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    paths, texts = [], []
    for part in (candidates[0].get("content") or {}).get("parts") or []:
        if part.get("thought"):
            continue  # a draft from the thinking, not the result
        if "inlineData" in part:
            data = part["inlineData"]
            suffix = EXTENSIONS.get(str(data.get("mimeType", "")).split(";")[0].strip().lower(), ".img")
            number = f"_{len(paths) + 1}" if paths else ""
            path = (OUTPUT_DIR / f"{prefix}_{stamp}{number}{suffix}").resolve()
            try:
                encoded = re.sub(r"\s+", "", data["data"], flags=re.ASCII)
                decoded = base64.b64decode(encoded, validate=True)
                if not decoded:
                    raise ValueError("empty image")
                path.write_bytes(decoded)
            except (KeyError, TypeError, ValueError, OSError) as e:
                raise RequestFailed(f"The image was paid, but it could not be saved: {e}", saved=paths) from None
            paths.append(str(path))
        elif part.get("text"):
            texts.append(part["text"])
    if not paths:
        raise RequestFailed(f"No image in response. finishReason: {candidates[0].get('finishReason', 'UNKNOWN')}")
    return paths, "\n".join(texts)


def generate_image(prompt, model, aspect_ratio, resolution, api_key,
                   thinking_level=None, image_only=False, body=None):
    """Call Gemini API to generate an image. Callers need approval first."""
    body = body or build_body(prompt, model, aspect_ratio, resolution, thinking_level, image_only)
    try:
        paths, text = send(model, body, api_key)
    except RequestFailed as exc:
        print(json.dumps(exc.fields))
        sys.exit(1)
    return {
        "path": paths[0],
        "paths": paths,
        "model": model,
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "text": text,
    }


def main():
    gate = load_gate()
    parser = argparse.ArgumentParser(description="Generate images via Gemini REST API")
    parser.add_argument("--prompt", required=True, help="Image generation prompt")
    parser.add_argument("--aspect-ratio", default=DEFAULT_RATIO, help=f"Aspect ratio (default: {DEFAULT_RATIO})")
    parser.add_argument("--resolution", default=DEFAULT_RESOLUTION, help=f"Resolution: 512, 1K, 2K, 4K, 8K, depending on the model (default: {DEFAULT_RESOLUTION})")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model ID (or set NANOBANANA_MODEL env)")
    add_key_arguments(parser)
    parser.add_argument("--thinking", default=None, choices=THINKING_LEVELS, help="Thinking level, depending on the model")
    parser.add_argument("--image-only", action="store_true", help="Return image only (no text)")
    gate.add_plan_argument(parser)

    args = parser.parse_args()

    if not args.model:
        fail("No model. Set NANOBANANA_MODEL or pass --model.")
    if not args.prompt.strip():
        fail("The prompt is empty.")
    problem = problem_with(args.model, args.resolution, args.aspect_ratio, args.thinking)
    if problem:
        fail(problem)
    api_key = read_key(args)
    prepare_output_dir()

    body = build_body(args.prompt, args.model, args.aspect_ratio, args.resolution, args.thinking, args.image_only)
    gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action="generate 1 image with the Google Gemini API",
        target="generativelanguage.googleapis.com",
        items=1,
        max_cost_usd=cents(highest_price(args.model, args.resolution, body)),
        details=[
            f"usual price ${list_price(args.model, args.resolution)} for the image; the limit also covers the most "
            "thinking and text the model can bill",
            f"{args.model}, {args.resolution}, {args.aspect_ratio}, thinking {args.thinking or 'default'}",
            f"prompt: {args.prompt}",
            f"saves to {OUTPUT_DIR}",
        ],
        params={"model": args.model},
        inputs={"request": body},
    )

    result = generate_image(
        prompt=args.prompt,
        model=args.model,
        aspect_ratio=args.aspect_ratio,
        resolution=args.resolution,
        api_key=api_key,
        body=body,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
