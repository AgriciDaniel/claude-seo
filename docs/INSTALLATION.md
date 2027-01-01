# Installation Guide

## Prerequisites

- **Python 3.11 to 3.14** with pip. Python 3.10 reached end of life in October 2026, and 3.15 waits on the Google Ads client library
- **Git** for cloning the repository
- **Claude Code CLI** installed and configured
- **Node.js** on your `PATH`. Every plugin hook in `hooks/hooks.json`, including the PreToolUse security and DataForSEO budget guard, is started through `node`; without it the hooks do not run, and under Claude Code tool calls go through unguarded (under GitHub Copilot CLI the guarded tool calls are denied instead). Any current Node.js release runs the hooks; extensions that install an MCP server or Unlighthouse require Node.js 22 or newer

Optional:
- **Playwright Chromium** - install.sh attempts this automatically; failure is non-fatal; needed only for SPA rendering and screenshots
- **Pango** - needed only for PDF reports; pip cannot install it. macOS: `brew install pango`. Debian and Ubuntu: `sudo apt install libpango-1.0-0 libpangoft2-1.0-0`. HTML reports work without it, and `/seo doctor` does not check for it

## Quick Install

### Plugin Install (Claude Code 1.0.33+)

The recommended path. Inside Claude Code, run these one at a time:

```
/plugin marketplace add AgriciDaniel/claude-seo
```

```
/plugin install claude-seo@agricidaniel-claude-seo
```

```
/seo setup
```

Plugin installation does not run package managers. `/seo setup` is an explicit,
one-time provisioning step that writes the virtual environment and browser only
to Claude's persistent plugin data. Use `/seo doctor` for a read-only check.

### Manual Install (Unix, macOS, Linux)

```bash
git clone --depth 1 https://github.com/AgriciDaniel/claude-seo.git
bash claude-seo/install.sh
```

The clone lets you read `install.sh` first. The script does not install from that clone: it downloads the release tag pinned inside it and installs those files. Set `CLAUDE_SEO_TAG` to install another tag or branch.

Review-then-run alternative:

```bash
curl -fsSL https://raw.githubusercontent.com/AgriciDaniel/claude-seo/v3.0.1/install.sh > install.sh
cat install.sh        # review
bash install.sh       # run when satisfied
rm install.sh
```

### Manual Install (Windows, PowerShell)

```powershell
git clone --depth 1 https://github.com/AgriciDaniel/claude-seo.git
powershell -ExecutionPolicy Bypass -File claude-seo\install.ps1
```

The Windows path uses `git clone` rather than `irm | iex` because Claude Code's own security guardrails flag piped remote-script execution. Inspect `install.ps1` before running.

## Manual Installation

1. **Clone the repository**

```bash
git clone https://github.com/AgriciDaniel/claude-seo.git
cd claude-seo
```

2. **Run the installer**

```bash
./install.sh
```

3. **Verify the managed runtime**

The installer delegates dependency and Chromium provisioning to the same runtime
used by every skill. It creates `~/.claude/skills/seo/.venv/` and never falls
back to global or user package installation.

```bash
~/.claude/skills/seo/scripts/claude-seo doctor
```

If core setup failed, rerun the inspected installer. If only Chromium failed,
the installer reports a degraded result and raw-fetch analysis remains available.

Chromium runs with its sandbox wherever the system can start it. On Ubuntu
23.10 and later, in most containers and as root it cannot, so pages are
rendered without the sandbox and a warning says so (`"sandbox": false` in JSON
results). Set `CLAUDE_SEO_CHROMIUM_REQUIRE_SANDBOX=1` to fail instead. See
[Troubleshooting](TROUBLESHOOTING.md) for how to enable the sandbox.

## Installation Paths

The installer copies files to:

| Component | Path |
|-----------|------|
| Main skill | `~/.claude/skills/seo/` |
| Sub-skills | `~/.claude/skills/seo-*/` |
| Subagents | `~/.claude/agents/seo-*.md` |
| Runtime launcher | `~/.claude/skills/seo/scripts/claude-seo` |
| Isolated Python | `~/.claude/skills/seo/.venv/` |

On macOS and Linux, `install.sh` lists what it installed in
`~/.claude/skills/seo/.claude-seo-manifest`, and `uninstall.sh` removes only
those items. If a skill or agent of your own already uses one of these names,
the installer moves it to `~/.claude/claude-seo-backup-<date>-<time>/`
(for example `claude-seo-backup-20261212-143005`) before copying.
An earlier Claude SEO install is upgraded in place and keeps its runtime.

## Verify Installation

1. Start Claude Code:

```bash
claude
```

2. Check that the skill is loaded:

```
/seo
```

You should see a help message or prompt for a URL.

## Uninstallation

If installed as a plugin:

```
/plugin uninstall claude-seo@agricidaniel-claude-seo
/plugin marketplace remove agricidaniel-claude-seo
```

If installed manually, run the uninstaller from a fresh clone:

```bash
git clone --depth 1 https://github.com/AgriciDaniel/claude-seo.git
bash claude-seo/uninstall.sh
```

On macOS and Linux, `uninstall.sh` removes the skills and agents listed in `~/.claude/skills/seo/.claude-seo-manifest`, and nothing else. For an install made by v2.7.1 or earlier, which has no manifest, it removes `~/.claude/skills/seo/` and the `seo-*` skills and agents those releases shipped, each only when its frontmatter `name:` matches, and lists any other `seo-*` item it leaves in place. On Windows, `uninstall.ps1` still removes `~/.claude/skills/seo/`, every `~/.claude/skills/seo-*/` directory and every `~/.claude/agents/seo-*.md` file. Do not maintain a hand-coded `rm` list. The shipped uninstaller is the canonical source.

Credentials and DataForSEO spend records in `~/.config/claude-seo/` (or your `CLAUDE_SEO_PROFILE_DIR` directory) and extension MCP server entries in `~/.claude.json` are left in place. Delete that directory yourself, and remove each MCP entry with that extension's own `uninstall.sh` (for example `bash claude-seo/extensions/dataforseo/uninstall.sh`) or with `claude mcp remove <name>`.

## Upgrading

To upgrade to the latest released version, clone the release tag, inspect the scripts, then run the uninstaller and installer locally:

```bash
git clone --depth 1 --branch v3.0.1 https://github.com/AgriciDaniel/claude-seo.git
# Inspect claude-seo/uninstall.sh and claude-seo/install.sh before running
bash claude-seo/uninstall.sh
bash claude-seo/install.sh
```

## Troubleshooting

### "Skill not found" error

Ensure the skill is installed in the correct location:

```bash
ls ~/.claude/skills/seo/SKILL.md
```

If the file doesn't exist, re-run the installer.

### Python dependency errors

Run the managed setup again:

```bash
~/.claude/skills/seo/scripts/claude-seo setup
```

### Playwright screenshot errors

Run the managed setup again and inspect the result:

```bash
~/.claude/skills/seo/scripts/claude-seo setup
~/.claude/skills/seo/scripts/claude-seo doctor
```

### Permission errors on Unix

Make sure scripts are executable:

```bash
chmod +x ~/.claude/skills/seo/scripts/*.py
```
