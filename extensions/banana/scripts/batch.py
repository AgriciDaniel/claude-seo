#!/usr/bin/env python3
"""Claude Banana - CSV Batch Workflow

Parse a CSV file of image generation requests, check every row and price it.
Without --generate this is a free preview: it prints JSON and calls nothing.

With --generate the script makes ONE plan for the whole file and stops (exit 3).
After a person approved that plan it generates the images itself. The API key
must come from GOOGLE_AI_API_KEY or GOOGLE_API_KEY. A large batch can take many
minutes, so give the command a long timeout.

Usage:
    batch.py --csv path/to/file.csv --model MODEL [--generate]

CSV columns (UTF-8, with or without a byte order mark):
    prompt (required), ratio, resolution, model, preset (all optional except prompt)

Example CSV:
    prompt,ratio,resolution
    "coffee shop hero image",16:9,2K
    "team photo placeholder",1:1,1K
    "product shot on marble",4:3,2K
"""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate as banana  # noqa: E402
import presets  # noqa: E402

DEFAULT_RESOLUTION = banana.DEFAULT_RESOLUTION
DEFAULT_RATIO = banana.DEFAULT_RATIO
# These answers mean that the next row fails too.
STOP_STATUS = (401, 403, 429)


def apply_preset(prompt, preset):
    """Add the preset's fixed fields to the prompt. The same input gives the same text."""
    colors = preset.get("colors")
    fields = [
        ("Style", preset.get("style")),
        ("Colors", ", ".join(map(str, colors)) if isinstance(colors, list) else colors),
        ("Typography", preset.get("typography")),
        ("Lighting", preset.get("lighting")),
        ("Mood", preset.get("mood")),
    ]
    return "\n".join([prompt, *(f"{name}: {value}" for name, value in fields if value)])


def read_rows(csv_path, default_model):
    """Return (rows, errors)."""
    rows, errors = [], []
    try:
        # utf-8-sig: Excel writes a byte order mark, which would hide the first column (#619).
        with open(csv_path, "r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, strict=True)
            if not reader.fieldnames or "prompt" not in reader.fieldnames:
                banana.fail("CSV must have a 'prompt' column header")
            for i, row in enumerate(reader, start=2):  # Line 2+ (1 is header)
                # A short row has None for its missing cells (#620).
                cell = {name: (row.get(name) or "").strip() for name in ("prompt", "ratio", "resolution", "model", "preset")}
                if not cell["prompt"]:
                    errors.append(f"Row {i}: missing prompt")
                    continue
                if row.get(None):
                    errors.append(f"Row {i}: more cells than columns. Put a prompt with a comma in double quotes")
                    continue
                preset, prompt = {}, cell["prompt"]
                if cell["preset"]:
                    try:
                        preset = presets.read_preset(cell["preset"])
                    except presets.PresetError as exc:
                        errors.append(f"Row {i}: {exc}")
                        continue
                    prompt = apply_preset(prompt, preset)
                item = {
                    "row": i,
                    "prompt": prompt,
                    "ratio": cell["ratio"] or preset.get("default_ratio") or DEFAULT_RATIO,
                    "resolution": cell["resolution"] or preset.get("default_resolution") or DEFAULT_RESOLUTION,
                    "model": cell["model"] or default_model,
                    "preset": cell["preset"] or None,
                }
                problem = banana.problem_with(item["model"], item["resolution"], item["ratio"])
                if problem:
                    errors.append(f"Row {i}: {problem}")
                    continue
                rows.append(item)
    except UnicodeDecodeError as e:
        banana.fail(f"The CSV is not UTF-8 text ({e.reason} at byte {e.start}). Save it as 'CSV UTF-8' and try again.")
    except (csv.Error, OSError) as e:
        banana.fail(f"Failed to parse CSV: {e}")
    return rows, errors


def generate_all(rows, bodies, api_key):
    """Generate the approved rows one by one. Returns the report."""
    done, failed, not_attempted = [], [], []
    for position, (row, body) in enumerate(zip(rows, bodies)):
        print(f"Generating row {row['row']} ({position + 1} of {len(rows)})...", file=sys.stderr)
        try:
            paths, _ = banana.send(row["model"], body, api_key, prefix=f"banana_row{row['row']}")
        except banana.RequestFailed as exc:
            failed.append({"row": row["row"], **exc.fields})
            if exc.fields.get("status") in STOP_STATUS:
                not_attempted = [r["row"] for r in rows[position + 1:]]
                break
        else:
            done.append({"row": row["row"], "path": paths[0], "paths": paths})
    return {
        "status": "complete" if len(done) == len(rows) else "incomplete",
        "requested": len(rows),
        "generated": len(done),
        "images": done,
        "failed": failed,
        "rows_not_attempted": not_attempted,
        "usual_price_usd": str(sum(banana.list_price(r["model"], r["resolution"]) for r in rows if any(d["row"] == r["row"] for d in done))),
    }


def main():
    # The free preview needs no gate, so it also works when the core is missing.
    gate = banana.load_gate() if "--generate" in sys.argv[1:] else None
    parser = argparse.ArgumentParser(description="Check and price a CSV of image requests, or generate them", allow_abbrev=False)
    parser.add_argument("--csv", required=True, help="Path to CSV file")
    parser.add_argument("--model", required=True, help="Default model ID for rows without a model")
    parser.add_argument("--generate", action="store_true", help="Generate the images, after approval of the whole file")
    banana.add_key_arguments(parser)
    if gate:
        gate.add_plan_argument(parser)
    args = parser.parse_args()

    csv_path = Path(args.csv).resolve()
    if not csv_path.exists():
        banana.fail(f"CSV not found: {csv_path}")
    rows, errors = read_rows(csv_path, args.model)
    if not rows and not errors:
        errors.append("The CSV has no rows")
    if errors and (args.generate or not rows):
        banana.fail("Nothing was generated. Fix these rows first.", errors=errors)

    bodies = [banana.build_body(r["prompt"], r["model"], r["ratio"], r["resolution"]) for r in rows]
    usual = sum(banana.list_price(r["model"], r["resolution"]) for r in rows)
    highest = sum(banana.highest_price(r["model"], r["resolution"], b) for r, b in zip(rows, bodies))

    if not args.generate:
        print(json.dumps({
            "rows": rows,
            "total_count": len(rows),
            "estimated_cost": float(usual),
            "highest_cost": float(banana.cents(highest)),
            "pricing_note": "List prices checked 2026-12-22. The highest cost also counts the most thinking the models can bill.",
            "errors": errors,
            "generated": 0,
        }, indent=2))
        return

    api_key = banana.read_key(args)
    banana.prepare_output_dir()
    gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action=f"generate {len(rows)} images with the Google Gemini API",
        target="generativelanguage.googleapis.com",
        items=len(rows),
        max_cost_usd=banana.cents(highest),
        details=[
            f"usual price ${usual} for all images; the limit also covers the most thinking and text the models can bill",
            f"saves to {banana.OUTPUT_DIR}",
            f"from {csv_path}",
            *(f"row {r['row']}: {r['model']}, {r['resolution']}, {r['ratio']}: {r['prompt']}" for r in rows),
        ],
        params={"csv": str(csv_path), "models": [r["model"] for r in rows]},
        inputs={f"row {r['row']}": body for r, body in zip(rows, bodies)},
    )
    report = generate_all(rows, bodies, api_key)
    print(json.dumps(report, indent=2))
    if report["status"] != "complete":
        sys.exit(1)


if __name__ == "__main__":
    main()
