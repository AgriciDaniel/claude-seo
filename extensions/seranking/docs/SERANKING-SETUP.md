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

- On a plugin install, it stores your API key and, because the plugin does
  not bundle the `seo-seranking` skill, copies it to
  `~/.claude/skills/seo-seranking/` with its launcher path rewritten.
- On a manual install, it copies `SKILL.md` into
  `~/.claude/skills/seo-seranking/` with its launcher path rewritten for
  the manual layout and installs `seranking_auth.py` and `seranking_api.py`.
- Set `CLAUDE_SEO_PROFILE_DIR` to use a different config directory.
- Setting the `SERANKING_API_KEY` environment variable overrides the
  config file.

## Get an API key

https://seranking.com/api.html: pricing is credit-based and only successful
responses are billed. Per the Data API docs
(https://seranking.com/api/data/getting-started/), an AI search time series
costs 800 credits per engine and the AI search leaderboard 7,500 per request.

## Upgrading from v2.6.3 or earlier

Before v2.7.0 the key lived in `~/.claude/settings.json` as
`env.SERANKING_API_KEY`. Rerun the installer: after it writes
`seranking.json` it removes that legacy entry (atomically, and through a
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
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension seranking seranking_auth.py --status
```

Expected JSON output: `{"configured": true, "source": "config"}` (or
`"env"` when `SERANKING_API_KEY` is set in the environment).

Then make one real request. The helper reads the key itself, sends it only
to the vendor's API host, and prints the JSON response (never the key):

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run --extension seranking seranking_api.py GET /v1/account/subscription
```

It exits with code 2 and "no SE Ranking API key is configured" when the
installer has not been run.

Then test the skill:

```
/seo seranking ai-visibility "Claude SEO"
```

Expected output: the AI search figures SE Ranking returns per engine
(AI Overviews, ChatGPT, Gemini, AI Mode), after the skill has stated the
credit cost and you have agreed to it.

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

PowerShell manual removal (skip the skill lines on a plugin install that
has no personal skill copy):

```powershell
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo-seranking" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$HOME\.claude\skills\seo\extensions\seranking" -ErrorAction SilentlyContinue
Remove-Item -Force "$HOME\.config\claude-seo\seranking.json" -ErrorAction SilentlyContinue
```

There is no `uninstall.ps1`, so also remove a legacy `SERANKING_API_KEY`
entry from `settings.json` if an install before v2.7.0 left one. Rerunning
`install.ps1` does this for you; to do it by hand:

```powershell
$Settings = "$HOME\.claude\settings.json"
if (Test-Path $Settings) {
    $Json = Get-Content $Settings -Raw | ConvertFrom-Json
    if ($Json.env -and $Json.env.PSObject.Properties['SERANKING_API_KEY']) {
        Copy-Item $Settings "$Settings.bak"
        $Json.env.PSObject.Properties.Remove('SERANKING_API_KEY')
        [System.IO.File]::WriteAllText((Resolve-Path $Settings), ($Json | ConvertTo-Json -Depth 100), (New-Object System.Text.UTF8Encoding $false))
    }
}
```

Check the file still looks right, then delete `settings.json.bak` (it holds
the old key).
