# shellcheck shell=bash
# Shared by the extension installers and uninstallers. Sourced, never run.
#
# One rule: never overwrite or delete a skill, an agent or an MCP server entry
# that a Claude SEO installer did not write. An installer records what it wrote
# in a .claude-seo-manifest file inside the skill folder, in the format that
# install.sh uses. extensions/common.ps1 is the Windows copy of this file.

EXT_CLAUDE_DIR="${HOME}/.claude"
EXT_MANIFEST_NAME=".claude-seo-manifest"
# Written by install.sh on a manual install. A link is the user's own folder.
EXT_MAIN_MANIFEST=""
if [ ! -L "${EXT_CLAUDE_DIR}/skills/seo" ] && [ -f "${EXT_CLAUDE_DIR}/skills/seo/${EXT_MANIFEST_NAME}" ]; then
    EXT_MAIN_MANIFEST="${EXT_CLAUDE_DIR}/skills/seo/${EXT_MANIFEST_NAME}"
fi

# Text found in every copy that releases up to v3.0.0 installed. Those releases
# kept no record, so this and the name: field identify their files. Frozen.
ext_signature() {
    case "$1" in
        skills/seo-bing) echo "The non-Google indexing surface. Google still rejects IndexNow (per" ;;
        skills/seo-dataforseo) echo "Before using any DataForSEO tool, verify the MCP server" ;;
        skills/seo-firecrawl) echo "Use \`fetch_page.py\` for single-page analysis (no API cost)" ;;
        skills/seo-matomo) echo "Always label the data source as \"Matomo Reporting API (live)\" to" ;;
        skills/seo-posthog) echo "author: AgriciDaniel" ;;
        skills/seo-shopify) echo "run shopify_env.py precheck <url>" ;;
        skills/seo-unlighthouse) echo "Run \`extensions/unlighthouse/install.sh\` (no API key needed)." ;;
        agents/seo-dataforseo.md | agents/seo-matomo.md | agents/seo-posthog.md)
            echo "Format output to match claude-seo conventions" ;;
        *) return 1 ;;
    esac
}

# Set INSTALL_MODE to manual, plugin or empty (not installed). A plugin install
# never creates ~/.claude/skills/seo, so the plugin folders are checked too.
# $1: the folder of the extension.
# shellcheck disable=SC2034  # read by the scripts that source this file
ext_find_claude_seo() {
    local own
    own="$(cd "$1/../.." >/dev/null 2>&1 && pwd || true)"
    INSTALL_MODE=""
    if [ -d "${EXT_CLAUDE_DIR}/skills/seo" ]; then
        INSTALL_MODE="manual"
    elif [ -n "${CLAUDE_PLUGIN_ROOT:-}" ] && [ -d "${CLAUDE_PLUGIN_ROOT}/skills/seo" ]; then
        INSTALL_MODE="plugin"
    elif [ -n "${own}" ] && [ -d "${own}/skills/seo" ] && [ -f "${own}/.claude-plugin/plugin.json" ]; then
        INSTALL_MODE="plugin"
    elif ls -d "${HOME}/.claude/plugins/cache/"*/claude-seo/*/skills/seo >/dev/null 2>&1; then
        INSTALL_MODE="plugin"
    fi
}

# Print the name: field of a Markdown file's YAML frontmatter (same as install.sh).
ext_frontmatter_name() {
    [ -f "$1" ] || return 0
    awk '
        NR == 1 { sub(/\r$/, ""); if ($0 != "---") exit; next }
        { sub(/\r$/, "") }
        $0 == "---" { exit }
        /^name:/ {
            sub(/^name:[ \t]*/, ""); sub(/[ \t]+$/, "")
            gsub(/^["\047]|["\047]$/, "")
            print; exit
        }
    ' "$1"
}

# True when a Claude SEO installer wrote the item.
# $1: key such as skills/seo-bing or agents/seo-matomo.md. $2: skill folder
# that holds the record.
ext_owned() {
    local path="${EXT_CLAUDE_DIR}/$1" manifest doc signature
    [ -L "${path}" ] && return 1
    for manifest in "${EXT_MAIN_MANIFEST}" "${EXT_CLAUDE_DIR}/skills/$2/${EXT_MANIFEST_NAME}"; do
        if [ -n "${manifest}" ] && [ -f "${manifest}" ] && grep -qxF -- "$1" "${manifest}"; then
            return 0
        fi
    done
    doc="${path}"
    [ -d "${path}" ] && doc="${path}/SKILL.md"
    signature=$(ext_signature "$1") || return 1
    [ -f "${doc}" ] && [ "$(ext_frontmatter_name "${doc}")" = "$(basename "$1" .md)" ] \
        && grep -qF -- "${signature}" "${doc}"
}

# Make room for an item: move one that is not ours to a dated backup folder.
ext_claim() {
    local path="${EXT_CLAUDE_DIR}/$1" backup
    { [ -e "${path}" ] || [ -L "${path}" ]; } || return 0
    if ext_owned "$1" "$2"; then
        return 0
    fi
    backup="${EXT_CLAUDE_DIR}/claude-seo-backup-$(date +%Y%m%d-%H%M%S)/$1"
    mkdir -p "$(dirname "${backup}")"
    mv "${path}" "${backup}"
    echo "  Backed up existing ${path} to ${backup}"
}

# On a plugin install: put a copy that an older release made in the dated backup
# folder, because the plugin brings its own. It is moved and not deleted, since
# an edited copy looks like one from another release. Move the agent before the
# skill: the record is inside the skill folder.
ext_retire_copy() {
    local path="${EXT_CLAUDE_DIR}/$1" backup
    { [ -e "${path}" ] || [ -L "${path}" ]; } || return 0
    if ! ext_owned "$1" "$2"; then
        echo "  Left in place (not installed by Claude SEO): ${path}"
        return 0
    fi
    backup="${EXT_CLAUDE_DIR}/claude-seo-backup-$(date +%Y%m%d-%H%M%S)/$1"
    mkdir -p "$(dirname "${backup}")"
    mv "${path}" "${backup}"
    echo "  Moved the copy of an older Claude SEO release from ${path} to ${backup}"
}

# Record what was installed. $1: skill folder, then every key, the skill's too.
ext_record() {
    local folder="${EXT_CLAUDE_DIR}/skills/$1" key
    shift
    printf '%s\n' "$@" > "${folder}/${EXT_MANIFEST_NAME}"
    [ -n "${EXT_MAIN_MANIFEST}" ] || return 0
    for key in "$@"; do
        grep -qxF -- "${key}" "${EXT_MAIN_MANIFEST}" || echo "${key}" >> "${EXT_MAIN_MANIFEST}"
    done
}

# Delete an item only when it is ours, and forget it in the main manifest, so a
# later file of the user with the same name is not taken for ours. Remove the
# agent before the skill: the record is inside the skill folder.
ext_remove() {
    local path="${EXT_CLAUDE_DIR}/$1"
    if [ ! -e "${path}" ] && [ ! -L "${path}" ]; then
        echo "  Not installed: ${path}"
    elif ext_owned "$1" "$2"; then
        rm -rf -- "${path}"
        echo "✓ Removed ${path}"
    else
        echo "  Left in place (not installed by Claude SEO): ${path}"
    fi
    if [ -n "${EXT_MAIN_MANIFEST}" ] && grep -qxF -- "$1" "${EXT_MAIN_MANIFEST}"; then
        grep -vxF -- "$1" "${EXT_MAIN_MANIFEST}" > "${EXT_MAIN_MANIFEST}.tmp" || true
        mv "${EXT_MAIN_MANIFEST}.tmp" "${EXT_MAIN_MANIFEST}"
    fi
}

# Remove our MCP server from ~/.claude.json, in one atomic write. An entry that
# does not look like the one the installer writes is the user's and stays.
# $1: server name, $2: npm package, $3: required env name, then optional ones.
ext_remove_mcp() {
    local config="${HOME}/.claude.json"
    [ -f "${config}" ] || return 0
    python3 -I - "${config}" "$@" <<'PY' || echo "  ! ~/.claude.json was not changed. To remove the server, run: claude mcp remove $1"
import json, os, sys, tempfile

name, package, required = sys.argv[2:5]
optional = set(sys.argv[5:])
# A linked ~/.claude.json (dotfiles) stays a link: write to its target.
path = os.path.realpath(sys.argv[1])
try:
    with open(path, encoding="utf-8") as fh:
        settings = json.load(fh)
except (OSError, ValueError) as exc:
    sys.exit(f"  ! Could not read ~/.claude.json: {type(exc).__name__}")
servers = settings.get("mcpServers") if isinstance(settings, dict) else None
entry = servers.get(name) if isinstance(servers, dict) else None
if entry is None:
    print(f"  No {name} entry in ~/.claude.json")
    sys.exit(0)


def written_by_installer(entry):
    if not isinstance(entry, dict) or set(entry) != {"command", "args", "env"}:
        return False
    args, env = entry["args"], entry["env"]
    return (
        entry["command"] == "npx"
        and isinstance(args, list) and len(args) == 2 and args[0] == "-y"
        and str(args[1]).split("@")[0] == package
        and isinstance(env, dict) and required in env and set(env) <= optional | {required}
    )


if not written_by_installer(entry):
    print(f"  Left in place (not written by this installer): the {name} server in ~/.claude.json")
    print(f"  To remove it yourself, run: claude mcp remove {name}")
    sys.exit(0)
del servers[name]
if not servers:
    del settings["mcpServers"]
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".claude.json.", suffix=".tmp")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
print(f"✓ Removed {name} from ~/.claude.json")
PY
}
