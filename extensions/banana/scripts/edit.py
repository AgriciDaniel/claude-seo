#!/usr/bin/env python3
"""Claude Banana - Direct API Fallback: Image Editing

Edit images via Gemini REST API when MCP is unavailable.
Uses only Python stdlib (no pip dependencies).

Every edit costs money. The script makes a plan with the highest possible price
and stops (exit 3). It calls the API only after a person approved that plan. The
API key must come from GOOGLE_AI_API_KEY or GOOGLE_API_KEY.

Usage:
    edit.py --image path/to/image.png --prompt "remove the background"
            --model MODEL [--resolution 1K]
"""

import argparse
import json
import os
import sys
import urllib.request  # noqa: F401  (the request is sent by generate.send)
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate as banana  # noqa: E402

DEFAULT_MODEL = os.environ.get("NANOBANANA_MODEL")
# https://ai.google.dev/gemini-api/docs/image-understanding: 20 MB for a whole request with inline images.
MAX_REQUEST_BYTES = 20_000_000


def read_image(image_path):
    """Return (resolved path, MIME type, bytes). The type comes from the content."""
    path = Path(image_path).resolve()
    if not path.is_file():
        banana.fail(f"Image not found: {path}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        banana.fail(f"Cannot read {path}: {exc}")
    for start, mime in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif")):
        if data.startswith(start):
            return path, mime, data
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return path, "image/webp", data
    banana.fail(f"{path} is not a PNG, JPEG, WebP or GIF image. Nothing was sent.")


def edit_image(image_path, prompt, model, api_key, resolution=banana.DEFAULT_RESOLUTION, body=None):
    """Call Gemini API to edit an image. Callers need approval first."""
    path = Path(image_path).resolve()
    if body is None:
        path, mime, data = read_image(image_path)
        body = banana.build_body(prompt, model, None, resolution, image=(mime, data))
    try:
        paths, text = banana.send(model, body, api_key, prefix="banana_edit")
    except banana.RequestFailed as exc:
        print(json.dumps(exc.fields))
        sys.exit(1)
    return {"path": paths[0], "paths": paths, "model": model, "resolution": resolution, "source": str(path), "text": text}


def main():
    gate = banana.load_gate()
    parser = argparse.ArgumentParser(description="Edit images via Gemini REST API")
    parser.add_argument("--image", required=True, help="Path to input image")
    parser.add_argument("--prompt", required=True, help="Edit instruction")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model ID (or set NANOBANANA_MODEL env)")
    parser.add_argument("--resolution", default=banana.DEFAULT_RESOLUTION, help="Output size (default: 1K)")
    # Refused with a message on stderr (file=sys.stderr): --api-key is deprecated, --api-key-stdin would be lost.
    banana.add_key_arguments(parser)
    gate.add_plan_argument(parser)

    args = parser.parse_args()

    if not args.model:
        banana.fail("No model. Set NANOBANANA_MODEL or pass --model.")
    if not args.prompt.strip():
        banana.fail("The prompt is empty.")
    problem = banana.problem_with(args.model, args.resolution)
    if problem:
        banana.fail(problem)
    path, mime, data = read_image(args.image)
    body = banana.build_body(args.prompt, args.model, None, args.resolution, image=(mime, data))
    if len(body) > MAX_REQUEST_BYTES:
        banana.fail(f"The request is {len(body):,} bytes, above the limit of {MAX_REQUEST_BYTES:,}. Use a smaller image.")
    api_key = banana.read_key(args)
    banana.prepare_output_dir()

    gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action="edit 1 image with the Google Gemini API",
        target="generativelanguage.googleapis.com",
        items=1,
        max_cost_usd=banana.cents(banana.highest_price(args.model, args.resolution, body, edit=True)),
        details=[
            f"usual price ${banana.list_price(args.model, args.resolution)} for the image; the limit also covers "
            "the most input, thinking and output the model can bill",
            f"{args.model}, {args.resolution}",
            f"sends {path} ({len(data):,} bytes) to Google",
            f"prompt: {args.prompt}",
            f"saves to {banana.OUTPUT_DIR}",
        ],
        params={"model": args.model},
        inputs={"request": body},
    )

    result = edit_image(args.image, args.prompt, args.model, api_key, args.resolution, body)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
