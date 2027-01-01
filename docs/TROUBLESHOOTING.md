# Troubleshooting

## Common Issues

### Skill Not Loading

**Symptom:** `/seo` command not recognized

**Solutions:**

For plugin installs, verify and reinstall through Claude Code:
```bash
/plugin list
/plugin marketplace add AgriciDaniel/claude-seo
/plugin install claude-seo@agricidaniel-claude-seo
```

For manual installs:

1. Verify installation:
```bash
ls ~/.claude/skills/seo/SKILL.md
```

2. Check SKILL.md has proper frontmatter:
```bash
head -5 ~/.claude/skills/seo/SKILL.md
```
Should start with `---` followed by YAML.

3. Restart Claude Code:
```bash
claude
```

4. Re-run the installer from a pinned release tag after inspecting `install.sh`:

```bash
git clone --depth 1 --branch v3.1.0 https://github.com/AgriciDaniel/claude-seo.git
cat claude-seo/install.sh
bash claude-seo/install.sh
```

---

### Python Dependency Errors

**Symptom:** `ModuleNotFoundError: No module named 'requests'`

**Solution:**

Dependencies belong in the managed runtime. For a plugin install, run:

```bash
/seo doctor
/seo setup
```

For a manual install, run:
```bash
~/.claude/skills/seo/scripts/claude-seo doctor
~/.claude/skills/seo/scripts/claude-seo setup
```

Do not install individual packages, use `pip --user`, or create a PATH shim.

### Setup Fails With "No module named 'encodings'"

**Symptom:** v3.0.0 or earlier stops at `pip bootstrap failed` or `virtual environment creation failed`, and the output has `ModuleNotFoundError: No module named 'encodings'`.

**Cause:** the chosen Python is a link into another folder, such as the `~/.local/bin/python3.13` that `uv python install` creates. An environment built through that link looks for its standard library in the wrong place.

**Solution:** update Claude SEO and run setup again; it now builds the environment from the real interpreter and checks that it starts. On an older version, name the real interpreter yourself:

```bash
export CLAUDE_SEO_PYTHON="$(realpath ~/.local/bin/python3.13)"
```

### "CLAUDE_PLUGIN_DATA names another plugin's folder"

**Symptom:** `/seo setup`, `/seo doctor` or a blocked command prints this notice, or `/seo doctor` reports `setup required` after an update although setup worked before.

**Cause:** another plugin exports its own data folder into every command of the session. The Codex plugin does this. Up to v3.0.0, Claude SEO then installed its runtime into that plugin's folder. It now ignores the variable and uses its own folder.

**Solution:** run `/seo setup` once. If the notice also lists files that an earlier setup left behind, they take up space but do no harm. Claude SEO never deletes them. To remove them, follow the steps in the notice: delete only the listed items, never the whole folder, because the rest belongs to the other plugin.

### "Another Claude SEO setup is already running"

**Solution:** wait until the other setup finishes. If it was killed, its lock expires 30 minutes after it started. A refused setup changes nothing.

### requirements.txt Not Found

**Symptom:** `No such file: requirements.txt` after install

**Solution:** For plugin installs, reinstall the plugin first:

```bash
/plugin install claude-seo@agricidaniel-claude-seo
```

For manual installs, requirements.txt is copied to the skill directory:

```bash
ls ~/.claude/skills/seo/requirements.txt
```

If missing, download it directly:
```bash
curl -fsSL https://raw.githubusercontent.com/AgriciDaniel/claude-seo/v3.1.0/requirements.txt \
  -o ~/.claude/skills/seo/requirements.txt
```

### Windows Python Detection Issues

**Symptom:** `python is not recognized` or `pip points to wrong Python`

**Solution (v1.2.0+):** The Windows installer now tries both `python` and `py -3`. If both fail:

1. Install Python from [python.org](https://python.org) and check "Add to PATH"
2. Rerun `install.ps1`. It uses `CLAUDE_SEO_PYTHON` when set, otherwise the first of `py -3`, `python3` and `python` that is Python 3.11 to 3.14, otherwise the newest of `py -3.14` down to `py -3.11`
3. If `py -3` is a newer Python that Claude SEO does not support yet (such as 3.15), install 3.14 alongside it, or set `CLAUDE_SEO_PYTHON` to a supported `python.exe`
4. Run `/seo doctor` after installation

---

### Playwright Screenshot Errors

**Symptom:** `playwright._impl._errors.Error: Executable doesn't exist`

**Solution:** rerun managed setup so the browser is installed through the same
interpreter and persistent browser directory:
```bash
/seo setup
/seo doctor
```

---

### Chromium Sandbox Warning

**Symptom:** rendering, screenshots or visual analysis work, but stderr shows
`claude-seo warning: Chromium's sandbox is unavailable on this system, so the
page is rendered without it` (or `running as root`, or `disabled by
CLAUDE_SEO_CHROMIUM_NO_SANDBOX`), and the JSON result has `"sandbox": false`.

**Cause:** Claude SEO starts Chromium with its sandbox wherever the system can
start it. Some systems cannot:

- **Ubuntu 23.10 and later** (and GitHub's Ubuntu runners): AppArmor blocks
  unprivileged user namespaces by default, which the sandbox needs.
- **Docker and other containers:** the default seccomp profile blocks user
  namespaces, and most images run as root.
- **root:** Chromium does not run sandboxed as root.

There the browser is launched once more without the sandbox, behind the same
egress guard. The audit still works, but a browser exploit served by an audited
page is not contained (as root, it runs as root).

**Solution:** to get the sandbox back:

- Ubuntu: follow Chromium's guide on AppArmor user namespace restrictions:
  <https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md>
- Containers: run as a non-root user and allow user namespaces (Playwright's
  Docker guide ships a seccomp profile for this).
- root: run Claude SEO as a regular user.

Two environment variables change the policy:

| Variable | Effect |
|----------|--------|
| `CLAUDE_SEO_CHROMIUM_REQUIRE_SANDBOX=1` | Strict mode: never render without the sandbox; fail instead |
| `CLAUDE_SEO_CHROMIUM_NO_SANDBOX=1` | Skip the sandbox attempt (the warning still appears) |

Accepted values are `1`, `true`, `yes` and `on`.

---

### Chromium Sandbox Required but Unavailable

**Symptom:** the result's `error` says `Chromium's sandbox could not start on
this system` (or `cannot start as root`) `and CLAUDE_SEO_CHROMIUM_REQUIRE_SANDBOX
is set, so nothing was rendered`, or that both variables are set and contradict
each other.

**Cause:** strict mode is on and the sandbox cannot start (see the entry above
for why). With both variables set, strict mode wins and the launch is refused.

**Solution:** enable the sandbox as described above, or unset
`CLAUDE_SEO_CHROMIUM_REQUIRE_SANDBOX` to allow the automatic fallback with a
warning. For the conflict, unset one of the two variables.

---

### Refusing Configured HTTP Proxy

**Symptom:** every live fetch, or every browser command (`--render`, screenshots, Unlighthouse), fails with one of:

```text
Refusing configured HTTP proxy '127.0.0.1': non-public address 127.0.0.1. ... name it in CLAUDE_SEO_TRUSTED_PROXIES (host:port).
Unsupported proxy for browser rendering: scheme 'socks5'. Only http:// proxies are supported
```

**Cause:** `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` points at a proxy on loopback or a private address. That is refused by default, because anything that can set an environment variable could otherwise route every audit through a local service. Claude Code cloud and sandbox sessions, cntlm and px all work this way.

**Solution:** if the proxy is yours or your platform's, name it, with its port:

```bash
export CLAUDE_SEO_TRUSTED_PROXIES=127.0.0.1:3128
```

- The value is a comma-separated list of `host` or `host:port`. No scheme, no credentials, no wildcard, no CIDR range: such an entry is ignored. Use the host exactly as the proxy variable spells it (`localhost:3128` for `http://localhost:3128`), and brackets for IPv6 with a port (`[::1]:3128`).
- It trusts the proxy only. The site you audit, every redirect and everything a rendered page loads must still be public. To audit a local or staging host over raw HTTP, see `CLAUDE_SEO_LOCAL_TARGETS` in SECURITY.md.
- A proxy on a link-local address or a cloud metadata address (`169.254.169.254`, `100.100.100.200`, `192.0.0.192`, `fd00:ec2::254`, `fd20:ce::254`, the `metadata.*` names, and these addresses wrapped in IPv4-mapped or 6to4 form) is refused even when listed. The message then does not mention the variable.
- The browser needs an `http://` proxy. A SOCKS or `https://` proxy URL is refused for browser commands even when listed; plain fetches are not affected by that limit.
- claude-seo still resolves each destination itself before it hands the request to the proxy, so "DNS resolution failed" behind a proxy means this machine cannot resolve public names, and listing the proxy will not change that.

See "Trusting a local proxy" in SECURITY.md for what the proxy is trusted with.

### Permission Denied Errors

**Symptom:** `Permission denied` when running scripts

**Solution:**
```bash
chmod +x ~/.claude/skills/seo/scripts/claude-seo
```

---

### Subagent Not Found

**Symptom:** `Agent 'seo-technical' not found`

**Solution:**

For plugin installs, check `/plugin list` and reinstall `claude-seo@agricidaniel-claude-seo`; subagents load from the plugin, not `~/.claude/agents/`.

For manual installs:

1. Verify agent files exist:
```bash
ls ~/.claude/agents/seo-*.md
```

2. Check agent frontmatter:
```bash
head -5 ~/.claude/agents/seo-technical.md
```

3. If files are missing, run the installer again. Do not copy the agent files by
hand: the installer also sets the path to the bundled tools in them.

---

### Timeout Errors

**Symptom:** `Request timed out after 30 seconds`

**Solutions:**

1. The target site may be slow: try again
2. Increase timeout in script calls
3. Check your network connection
4. Some sites block automated requests

---

### Schema Validation False Positives

**Symptom:** Hook blocks valid schema

**Check:**

1. Ensure placeholders are replaced
2. Verify @context is `https://schema.org`
3. Check for deprecated/retired types: the hook stops at `HowTo`, `SpecialAnnouncement`, `OccupationAggregationByEmployer` and at feature names used as a type (`CourseInfo`, `EstimatedSalary`, `LearningVideo`, `VehicleListing`). `ClaimReview` only gives a warning
4. FAQPage rich results were retired for all sites on 2026-05-07. The hook does not block it because it remains a valid Schema.org type, but no AI or ranking benefit is confirmed.
5. Validate at [Google's Rich Results Test](https://search.google.com/test/rich-results)

---

### Slow Audit Performance

**Symptom:** Full audit takes too long

**Solutions:**

1. An audit crawls 100 pages by default and 500 at most: large sites take time
2. Subagents run in parallel to speed up analysis
3. For faster checks, use `/seo page` on specific URLs
4. Check if site has slow response times

---

## Getting Help

1. **Check the docs:** Review [COMMANDS.md](COMMANDS.md) and [ARCHITECTURE.md](ARCHITECTURE.md)

2. **GitHub Issues:** Report bugs at the repository

3. **Logs:** Check Claude Code's output for error details

## Debug Mode

To see detailed output, check Claude Code's internal logs or run scripts directly through the launcher, which uses the managed runtime (manual-install paths shown):

```bash
# Test fetch
~/.claude/skills/seo/scripts/claude-seo run fetch_page.py https://example.com

# Test parse
~/.claude/skills/seo/scripts/claude-seo run parse_html.py page.html --json

# Test screenshot
~/.claude/skills/seo/scripts/claude-seo run capture_screenshot.py https://example.com
```
