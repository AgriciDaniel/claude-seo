# SE Ranking extension setup

SE Ranking's API exposes traditional SEO data (SERP, backlinks,
competitors) plus AI Share-of-Voice across 5 AI platforms.

## Install

```bash
./extensions/seranking/install.sh        # Linux / macOS
.\extensions\seranking\install.ps1       # Windows
```

The installer detects both plugin and manual (`~/.claude/skills/seo`)
installations, prompts for an API key (hidden input), and writes
`SERANKING_API_KEY` atomically to `~/.config/claude-seo/seranking.json`
(mode `0600` on Unix; restricted to your Windows user SID via `icacls` on
Windows). Credentials are kept out of `~/.claude/settings.json`.

- On a plugin install, it stores only your API key.
- On a manual install, it also copies `SKILL.md` into
  `~/.claude/skills/seo-seranking/` with its launcher path rewritten for
  the manual layout and installs `seranking_auth.py`.
- Set `CLAUDE_SEO_PROFILE_DIR` to use a different config directory.
- Setting the `SERANKING_API_KEY` environment variable overrides the
  config file.

## Get an API key

https://seranking.com/api.html: pricing is unit-based; the AI visibility
endpoint costs ~5 units per query (1 per platform).

## Verify

Check credential status without printing the key:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension seranking seranking_auth.py --status
```

Expected JSON output: `{"configured": true, "source": "config"}` (or
`"env"` when `SERANKING_API_KEY` is set in the environment).

Then test the skill:

```
/seo seranking ai-visibility "Claude SEO"
```

Expected output: percentages per platform (ChatGPT, Gemini, Perplexity,
AI Overviews, AI Mode) with sample-size confidence notes.

## Rotate key

Re-run the installer; it overwrites `SERANKING_API_KEY` in
`~/.config/claude-seo/seranking.json` atomically (`tempfile` + `replace`)
without touching other settings.

## Uninstall

```bash
./extensions/seranking/uninstall.sh
```

`uninstall.sh` removes `~/.config/claude-seo/seranking.json`, any manual
skill copies, and any legacy `SERANKING_API_KEY` entry from
`~/.claude/settings.json`.

PowerShell manual removal (skip the skill lines on a plugin install):

```powershell
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo-seranking" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo\extensions\seranking" -ErrorAction SilentlyContinue
Remove-Item -Force "$HOME\.config\claude-seo\seranking.json" -ErrorAction SilentlyContinue
```
