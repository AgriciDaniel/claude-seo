# Profound extension setup

Profound (https://tryprofound.com) tracks brand mentions across LLMs as
a time-series: the complement to SE Ranking's on-demand sampling.

## Install

```bash
./extensions/profound/install.sh        # Linux / macOS
.\extensions\profound\install.ps1       # Windows
```

The installer detects both plugin and manual (`~/.claude/skills/seo`)
installations:

- On a plugin install, it stores only your API key.
- On a manual install, it also copies `seo-profound/SKILL.md` with its
  launcher path rewritten for the manual layout and installs
  `profound_auth.py`.

Credentials are stored atomically in `~/.config/claude-seo/profound.json`
(mode `0600` on Unix; restricted to your Windows user SID via `icacls` on
Windows), never in `~/.claude/settings.json`. Set `CLAUDE_SEO_PROFILE_DIR`
to use a different config directory. Setting the `PROFOUND_API_KEY`
environment variable overrides the config file.

## Verify

Check credential status without printing the key:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension profound profound_auth.py --status
```

Expected JSON output: `{"configured": true, "source": "config"}` (or
`"env"` when `PROFOUND_API_KEY` is set in the environment).

Then test the skill:

```
/seo profound citations "Claude SEO"
```

## Uninstall

```bash
./extensions/profound/uninstall.sh
```

`uninstall.sh` removes `~/.config/claude-seo/profound.json`, any manual
skill copies, and any legacy `PROFOUND_API_KEY` entry from
`~/.claude/settings.json`.

PowerShell manual removal (skip the skill lines on a plugin install):

```powershell
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo-profound" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo\extensions\profound" -ErrorAction SilentlyContinue
Remove-Item -Force "$HOME\.config\claude-seo\profound.json" -ErrorAction SilentlyContinue
```

## When to use Profound vs. SE Ranking

| Use Profound | Use SE Ranking |
|---|---|
| Trend analysis (week-over-week brand mention drift) | Single-shot SoV measurement |
| ChatGPT + Perplexity deep coverage | All 5 platforms in one call |
| Alerts on citation rate change | Competitor-keyword gap analysis |

The two are complementary, not redundant. Install both for full AI
visibility coverage; install one if budget-constrained.
