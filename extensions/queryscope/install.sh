#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DEST="${HOME}/.claude/skills/seo-queryscope"

mkdir -p "${SKILL_DEST}"
cp "${SCRIPT_DIR}/skills/seo-queryscope/SKILL.md" "${SKILL_DEST}/SKILL.md"

if command -v claude >/dev/null 2>&1; then
  claude mcp add --transport http queryscope https://mcp.queryscope.dev/mcp || true
  echo "Installed seo-queryscope skill and registered QueryScope MCP server."
else
  echo "Installed skill to ${SKILL_DEST}."
  echo "Run: claude mcp add --transport http queryscope https://mcp.queryscope.dev/mcp"
fi
