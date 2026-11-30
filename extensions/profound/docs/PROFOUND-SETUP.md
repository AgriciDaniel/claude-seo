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

- On a plugin install, it stores your API key and, because the plugin does
  not bundle the `seo-profound` skill, copies it to
  `~/.claude/skills/seo-profound/` with its launcher path rewritten.
- On a manual install, it copies `seo-profound/SKILL.md` with its
  launcher path rewritten for the manual layout and installs
  `profound_auth.py` and `profound_api.py`.

Credentials are stored atomically in `~/.config/claude-seo/profound.json`
(mode `0600` on Unix; restricted to your Windows user SID via `icacls` on
Windows), never in `~/.claude/settings.json`. Set `CLAUDE_SEO_PROFILE_DIR`
to use a different config directory. Setting the `PROFOUND_API_KEY`
environment variable overrides the config file.

## Upgrading from v2.6.3 or earlier

Before v2.7.0 the key lived in `~/.claude/settings.json` as
`env.PROFOUND_API_KEY`. Rerun the installer: after it writes
`profound.json` it removes that legacy entry (atomically, and through a
symlinked `settings.json`) and tells you it was moved. Restart Claude Code
afterwards, because a session that is already running keeps the old value in
its environment, and the environment variable overrides the config file.

## Where the skill points

The installed skill calls the claude-seo launcher by absolute path. The
installer picks, in order: a manual install (`~/.claude/skills/seo`),
`CLAUDE_PLUGIN_ROOT` when set, the newest claude-seo version in
`~/.claude/plugins/cache` (2.10.0 counts as newer than 2.9.0), and only then
the checkout it is run from, and that only when the checkout has its own
runtime (`.venv`). Cloning the repository just to run this installer therefore
points the skill at your installed plugin, not at the clone. Rerun the
installer after a plugin update so the path follows the new version.

## Verify

Check credential status without printing the key:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension profound profound_auth.py --status
```

Expected JSON output: `{"configured": true, "source": "config"}` (or
`"env"` when `PROFOUND_API_KEY` is set in the environment).

Then make one real request. The helper reads the key itself, sends it only
to the vendor's API host, and prints the JSON response (never the key):

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension profound profound_api.py GET /v1/org/categories
```

It exits with code 2 and "no Profound API key is configured" when the
installer has not been run.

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

PowerShell manual removal (skip the skill lines on a plugin install that
has no personal skill copy):

```powershell
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo-profound" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo\extensions\profound" -ErrorAction SilentlyContinue
Remove-Item -Force "$HOME\.config\claude-seo\profound.json" -ErrorAction SilentlyContinue
```

There is no `uninstall.ps1`, so also remove a legacy `PROFOUND_API_KEY`
entry from `settings.json` if an install before v2.7.0 left one. Rerunning
`install.ps1` does this for you; to do it by hand:

```powershell
$Settings = "$HOME\.claude\settings.json"
if (Test-Path $Settings) {
    $Json = Get-Content $Settings -Raw | ConvertFrom-Json
    if ($Json.env -and $Json.env.PSObject.Properties['PROFOUND_API_KEY']) {
        Copy-Item $Settings "$Settings.bak"
        $Json.env.PSObject.Properties.Remove('PROFOUND_API_KEY')
        [System.IO.File]::WriteAllText((Resolve-Path $Settings), ($Json | ConvertTo-Json -Depth 100), (New-Object System.Text.UTF8Encoding $false))
    }
}
```

Check the file still looks right, then delete `settings.json.bak` (it holds
the old key).

## When to use Profound vs. SE Ranking

| Use Profound | Use SE Ranking |
|---|---|
| Trend analysis (week-over-week brand mention drift) | Single-shot SoV measurement |
| ChatGPT + Perplexity deep coverage | All 5 platforms in one call |
| Alerts on citation rate change | Competitor-keyword gap analysis |

The two are complementary, not redundant. Install both for full AI
visibility coverage; install one if budget-constrained.
