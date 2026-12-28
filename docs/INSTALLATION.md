# Installation Guide

## Prerequisites

- **Python 3.11 to 3.14** with pip. Python 3.10 reached end of life in October 2026, and 3.15 waits on the Google Ads client library
- **Git** for cloning the repository
- **Claude Code 2.1.336 or newer** for the plugin install. The plugin's questions and guards are hooks, and these releases repaired something they need ([changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md), read 2026-12-23):
  - 2.1.211: auto mode no longer overrides a hook that asks before a command runs
  - 2.1.295: a guard that cannot start, fails or runs out of time blocks the call (`onFailure`)
  - 2.1.314: hooks for Bash also run for commands that the Monitor tool starts
  - 2.1.321: a hook's question is no longer lost when another hook defers
  - 2.1.326: input changed by a hook is kept in more cases when several hooks answer
  - 2.1.336: the plugin's hooks are no longer dropped after `/reload-plugins`

  `plugin.json` states this version too. On an older one, run `claude update`, then install or update the plugin again. What you see until then ([manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference#fields), read 2026-12-23):
  - 2.1.323 to 2.1.335: Claude Code does not install, update or load this release, and says that it needs `>=2.1.336`. A release you already have stays in place
  - 2.1.76 to 2.1.322: no message. These versions do not check the range, so the plugin loads without the repairs above
  - 2.0.15 to 2.1.75: the manifest is rejected with `Unrecognized key`, and the plugin does not load
- **Node.js** on your `PATH`. Every plugin hook in `hooks/hooks.json` except the approval question (which starts `python3` itself), including the PreToolUse security and DataForSEO budget guard, is started through `node`. Without `node`, those hooks fail to start: on Claude Code 2.1.336 or newer, the three MCP guard groups (`PostHog`, `DataForSEO`, and `Firecrawl` / `nanobanana-mcp`) set `"onFailure": "block"` so MCP calls fail closed, while the credential-file PreToolUse guard and the PostToolUse hooks set `"onFailure": "continue"` and let calls proceed without their check (under GitHub Copilot CLI, failing PreToolUse hooks deny the guarded calls). Any current Node.js release runs the hooks; extensions that install an MCP server or Unlighthouse require Node.js 22 or newer

Optional:
- **Playwright Chromium** - install.sh attempts this automatically; failure is non-fatal; needed only for SPA rendering and screenshots

## Quick Install

### Plugin Install (Claude Code 2.1.336 or newer)

The recommended path. Inside Claude Code:

```
/plugin marketplace add AgriciDaniel/claude-seo
/plugin install claude-seo@agricidaniel-claude-seo
/seo setup
```

Plugin installation does not run package managers. `/seo setup` is an explicit,
one-time provisioning step that writes the virtual environment and browser only
to Claude SEO's own data folder. It downloads about 500 MB and uses about 1.5 GB
of disk space, which takes a minute or two on a fast connection. Use
`/seo doctor` for a read-only check.

If you only want raw HTTP fetches, API checks, and report generation without
downloading Playwright Chromium on a plugin install (or when invoking the
setup launcher directly), pass `--skip-browser` (`scripts/runtime.py`; manual
`install.sh` / `install.ps1` already attempt Chromium during initial setup):

```bash
# Plugin install
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" setup --skip-browser

# Manual install
~/.claude/skills/seo/scripts/claude-seo setup --skip-browser
```

Run `/seo setup` (or the same command without `--skip-browser`) later if you
decide to add headless browser rendering and screenshots.

Setup uses your default Python when it is 3.11 to 3.14, otherwise the newest
supported one it finds. When there is none, it stops and names the versions it
found. Set `CLAUDE_SEO_PYTHON` to choose one yourself.

That folder is the one in `CLAUDE_PLUGIN_DATA`, but only when its name is
`claude-seo` or starts with `claude-seo-`. Another plugin can export its own
folder in that variable; Claude SEO then ignores it, says so, and uses the
folder below. Set `CLAUDE_SEO_DATA_DIR` to choose a folder yourself.

| System | Folder without a usable `CLAUDE_PLUGIN_DATA` |
|--------|------|
| Linux | `~/.local/share/claude-seo/` (or under `XDG_DATA_HOME`) |
| macOS | `~/Library/Application Support/claude-seo/` |
| Windows | `%LOCALAPPDATA%\claude-seo\` |

The Unlighthouse and Matomo extensions need a script install (`install.sh` or
`install.ps1`, below). Their installers stop on a plugin install.

### Manual Install (Unix, macOS, Linux)

```bash
git clone --depth 1 https://github.com/AgriciDaniel/claude-seo.git
bash claude-seo/install.sh
```

The clone lets you read `install.sh` first. The script does not install from that clone: it downloads the release tag pinned inside it and installs those files. Set `CLAUDE_SEO_TAG` to install another tag or branch.

Review-then-run alternative:

```bash
curl -fsSL https://raw.githubusercontent.com/AgriciDaniel/claude-seo/v3.1.0/install.sh > install.sh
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

The installer lists what it installed in
`~/.claude/skills/seo/.claude-seo-manifest`, and the uninstaller removes only
those items. A skill is removed as a whole folder, so keep your own files
elsewhere. If a skill or agent of your own already uses one of these names,
the installer moves it to `~/.claude/claude-seo-backup-<date>-<time>/`
(for example `claude-seo-backup-20261212-143005`) before copying.
An earlier Claude SEO install is upgraded in place and keeps its runtime. Files
that this release no longer ships are deleted; one that you changed stays, and
the installer names it.
The installers in `extensions/` follow the same rules, and they keep an MCP
server of the same name in `~/.claude.json` that they did not write.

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

On Windows, run `powershell -ExecutionPolicy Bypass -File claude-seo\uninstall.ps1` instead.

The uninstaller removes the skills and agents listed in `~/.claude/skills/seo/.claude-seo-manifest`, and nothing else. An older install has no manifest (v2.7.1 or earlier on macOS and Linux, v3.0.0 or earlier on Windows). There it removes `~/.claude/skills/seo/` and the `seo-*` skills and agents those releases shipped, each only when its frontmatter `name:` matches, and lists any other `seo-*` item it leaves in place. Do not maintain a hand-coded `rm` list. The shipped uninstaller is the canonical source.

After a plugin uninstall these folders stay. Delete them yourself:

| What | Folder |
|------|--------|
| Python environment and browser, about 1.5 GB | the data folder in the table under [Plugin Install](#plugin-install-claude-code-21336-or-newer) (Linux: `~/.local/share/claude-seo/`), or the one you set in `CLAUDE_SEO_DATA_DIR`. When setup used `CLAUDE_PLUGIN_DATA`, it is `~/.claude/plugins/data/claude-seo-agricidaniel-claude-seo/`, and Claude Code [deletes that folder with the plugin](https://code.claude.com/docs/en/plugins/cli-reference#what-an-uninstall-deletes-and-keeps) unless you keep its data |
| Claude Code's copy of the plugin, about 13 MB | `~/.claude/plugins/cache/agricidaniel-claude-seo/`. Claude Code [deletes it after 14 days](https://code.claude.com/docs/en/plugins/loading) (read 2026-12-24), but only while another plugin is installed |

After either uninstall `~/.cache/claude-seo/` stays, with the drift history and downloaded Common Crawl data. Delete it if you no longer need them. Plans and approvals of paid actions stay in `~/.local/state/skill-approvals/`, which other plugins may use too. On Linux the browser creates a small certificate store in `~/.local/share/pki/nssdb/`; Chrome uses the same one, so leave it. Setup in earlier builds without `--no-cache-dir` also left about 165 MB in pip's own cache; `python3 -m pip cache purge` empties that cache for all your projects.

Credentials and DataForSEO spend records in `~/.config/claude-seo/` (or your `CLAUDE_SEO_PROFILE_DIR` directory) and extension MCP server entries in `~/.claude.json` are left in place. Delete that directory yourself, and keep it if you still use Claude Blog, which reads its Google key and sign-in there. Also remove each MCP entry with that extension's own `uninstall.sh` (for example `bash claude-seo/extensions/dataforseo/uninstall.sh`) or with `claude mcp remove <name>`.

## Upgrading

Installed as a plugin: run these two commands in your terminal, in this order, then restart Claude
Code. Plugins from this marketplace do not update by themselves. The first command fetches the current
version list, the second installs the new version.

```bash
claude plugin marketplace update agricidaniel-claude-seo
claude plugin update claude-seo@agricidaniel-claude-seo
```

Installed manually: clone the release tag, inspect the scripts, then run the uninstaller and installer locally:

```bash
git clone --depth 1 --branch v3.1.0 https://github.com/AgriciDaniel/claude-seo.git
# Inspect claude-seo/uninstall.sh and claude-seo/install.sh before running
bash claude-seo/uninstall.sh
bash claude-seo/install.sh
```

## Troubleshooting

First check which install you have. Type `/plugin` in Claude Code: if `claude-seo` is in the
list of installed plugins, it is a plugin install. The paths under `~/.claude/skills/seo/`
below exist only after a manual install.

**Plugin install:** `/seo doctor` shows what is missing and changes nothing. `/seo setup` repairs
the Python environment and the headless browser. If `/seo` is not found, install the plugin
again with the commands in "Plugin Install" above and restart Claude Code.

**Manual install:** use the sections below.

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
