# Cost Tracking Reference

> Load this when the user asks about image costs. Prices: `gemini-models.md`.

The approval plan shows the price before anything is sent. The ledger below is an optional record of
what was made. `generate.py`, `edit.py` and `batch.py` do not write to it, so log each image yourself.

`log` and `estimate` read prices from `~/.banana/pricing.json`. If the file is missing, write it with the
numbers and the checked date from `gemini-models.md`, one entry for each model in use:

```json
{
  "source": "https://ai.google.dev/gemini-api/docs/pricing",
  "checked_date": "YYYY-MM-DD",
  "models": {"MODEL_ID": {"1K": 0.0}}
}
```

Replace `MODEL_ID` and `0.0`. A price of zero would make the ledger wrong.

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana cost_tracker.py log --model gemini-nano-banana-3 --resolution 1K --prompt "coffee shop hero"
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana cost_tracker.py estimate --model gemini-nano-banana-3 --resolution 1K --count 10
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana cost_tracker.py summary
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana cost_tracker.py today
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana cost_tracker.py reset
```

`reset` deletes the ledger, so it stops with a plan until the user approves it. The totals are list
prices of images. The bill can be higher, because Google also charges for input and thinking.

The ledger is `~/.banana/costs.json`.
