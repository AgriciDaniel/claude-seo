$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillDest = Join-Path $HOME ".claude\skills\seo-queryscope"

New-Item -ItemType Directory -Force -Path $SkillDest | Out-Null
Copy-Item -Force (Join-Path $ScriptDir "skills\seo-queryscope\SKILL.md") (Join-Path $SkillDest "SKILL.md")

if (Get-Command claude -ErrorAction SilentlyContinue) {
    claude mcp add --transport http queryscope https://mcp.queryscope.dev/mcp
    Write-Host "Installed seo-queryscope skill and registered QueryScope MCP server."
} else {
    Write-Host "Installed skill to $SkillDest."
    Write-Host "Run: claude mcp add --transport http queryscope https://mcp.queryscope.dev/mcp"
}
