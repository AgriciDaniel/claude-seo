# Banana Extension Setup Guide

## Google AI API key

1. Go to [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and create a key.
2. Enable billing for its project. Google has no free tier for image models
   ([pricing](https://ai.google.dev/gemini-api/docs/pricing), checked 2026-12-22).
3. Store the key. The scripts look in this order:
   1. the environment variable `GOOGLE_AI_API_KEY`
   2. the environment variable `GOOGLE_API_KEY`
   3. `~/.config/claude-seo/banana.json` (or `banana.json` in `CLAUDE_SEO_PROFILE_DIR`)

To write that file, run this in your own terminal window. It asks for the key and does not show it:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana setup_key.py
```

Your own terminal does not know `${CLAUDE_PLUGIN_ROOT}`. Ask Claude for the full path, or use
`~/.claude/skills/seo/scripts/claude-seo` on a script install. The file
`setup_key.py` in `extensions/banana/scripts/` needs only Python, so you can also start it directly from
a clone of this repository, for example on Windows.

Check the setup. This never shows the key and does not call Google:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension banana setup_key.py --check
```

## Upgrading from v3.0.0 or older

Older versions registered the MCP server `nanobanana-mcp` (package `@ycse/nanobanana-mcp`) in
`~/.claude.json`. It can call only two models, and Google shut both down on 2026-06-25. The bundled
scripts replace it.

Run `./extensions/banana/install.sh` again, or `setup_key.py --migrate`. It moves your key to
`banana.json` and removes the server entry. An entry that differs from the one our installer wrote is
yours, so it stays. Restart Claude Code afterwards.

## Common issues

### "No API key"
Run the check above. A key in `~/.claude.json` is not read by the scripts.

### 429 or "quota exceeded"
Check in [Google AI Studio](https://aistudio.google.com) that billing is enabled and which limits your
project has. Without billing, waiting does not help.

### A plan is printed and nothing is generated
This is the approval step. Approve the command when Claude Code asks. If Claude Code cannot ask, run the
`approve` command from the output in your own terminal window. It does not work with `!`.

### "IMAGE_SAFETY"
The safety filter blocked the prompt, sometimes without a good reason. Claude suggests another wording.
See `prompt-adaptation-safety.md` in the skill's references.

### Generated images not appearing
They are saved in `~/Documents/nanobanana_generated/`. The script prints the full path.

## Optional tools

ImageMagick converts and crops images. exiftool writes and checks the AI label.

```bash
# Debian and Ubuntu
sudo apt install imagemagick libimage-exiftool-perl

# macOS
brew install imagemagick exiftool
```
