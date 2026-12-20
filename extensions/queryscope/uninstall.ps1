$ErrorActionPreference = "Stop"

$SkillDest = Join-Path $HOME ".claude\skills\seo-queryscope"
if (Test-Path $SkillDest) {
    Remove-Item -Recurse -Force $SkillDest
}
if (Get-Command claude -ErrorAction SilentlyContinue) {
    claude mcp remove queryscope
}
Write-Host "Removed seo-queryscope skill and QueryScope MCP registration."
