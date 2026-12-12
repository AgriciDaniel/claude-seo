# Claude SEO - Ahrefs extension installer (Windows / PowerShell).
# Mirrors extensions/ahrefs/install.sh.
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

function Test-Cmd($name) {
    $null = Get-Command $name -ErrorAction SilentlyContinue
    return $?
}

if (-not (Test-Cmd node)) { throw "Node.js 22+ is required." }
$nodeMajor = [int](((node -v) -replace 'v', '') -split '\.')[0]
if ($nodeMajor -lt 22) { throw "Node.js 22+ is required (found v$nodeMajor)." }
if (-not (Test-Cmd npx)) { throw "Node 22+ / npx is required." }

$SkillDir = Join-Path $HOME ".claude/skills"
# MCP servers live in ~/.claude.json (the file `claude mcp add` writes).
# NOT ~/.claude/settings.json - `mcpServers` is not a key Claude Code reads
# there, so entries written to settings.json silently never load.
$McpConfigJson = Join-Path $HOME ".claude.json"

if (-not (Test-Path (Join-Path $SkillDir "seo"))) {
    Write-Host "Install claude-seo first:"
    Write-Host "  git clone --depth 1 --branch v2.7.1 https://github.com/AgriciDaniel/claude-seo.git"
    Write-Host "  powershell -ExecutionPolicy Bypass -File claude-seo\install.ps1"
    throw "claude-seo base plugin not installed."
}

$Token = Read-Host "Ahrefs API token" -AsSecureString
$Plain = [System.Net.NetworkCredential]::new("", $Token).Password
if (-not $Plain) { throw "No token provided." }

$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillTarget = Join-Path $SkillDir "seo-ahrefs"
New-Item -ItemType Directory -Path $SkillTarget -Force | Out-Null
$skillRaw = [System.IO.File]::ReadAllText((Join-Path $SourceDir "skills/seo-ahrefs/SKILL.md"))
$skillRewritten = $skillRaw.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
[System.IO.File]::WriteAllText((Join-Path $SkillTarget "SKILL.md"), $skillRewritten, (New-Object System.Text.UTF8Encoding $false))
Write-Host "[OK] Installed skill: $SkillTarget"

# Pre-warm (ignore non-fatal npm stderr notices under Stop).
try {
    $ErrorActionPreference = "Continue"
    & npx --yes --package=@ahrefs/mcp@0.0.11 mcp --help *> $null
} finally {
    $ErrorActionPreference = "Stop"
}

# Merge ~/.claude.json.
$settingsContent = if (Test-Path $McpConfigJson) { [System.IO.File]::ReadAllText($McpConfigJson) | ConvertFrom-Json } else { [pscustomobject]@{} }
if (-not $settingsContent.mcpServers) { $settingsContent | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) -Force }
$settingsContent.mcpServers | Add-Member -NotePropertyName 'ahrefs' -NotePropertyValue @{
    command = 'npx'
    args = @('--yes', '--package=@ahrefs/mcp@0.0.11', 'mcp')
    env = @{ AHREFS_API_TOKEN = $Plain }
} -Force
# Write atomically: stage to a temp file in the same directory, then swap
# it into place, so a crash mid-write never leaves ~/.claude.json truncated
# or half-written (it is shared with Claude Code and other installers).
# -Depth 100 (not the ConvertTo-Json default of 2) so an existing
# ~/.claude.json with deeply nested config round-trips intact.
$TempConfigJson = Join-Path (Split-Path -Parent $McpConfigJson) ".claude.json.$([guid]::NewGuid().ToString('N')).tmp"
$jsonText = $settingsContent | ConvertTo-Json -Depth 100
# Write without a byte-order mark: on Windows PowerShell 5.1, Set-Content -Encoding UTF8
# emits a BOM and Node's JSON.parse rejects it, which would make ~/.claude.json unreadable.
[System.IO.File]::WriteAllText($TempConfigJson, $jsonText, (New-Object System.Text.UTF8Encoding $false))
# Restrict the staged temp file to the current user by SID before swapping it
# into place, eliminating any window where credentials inherit parent ACLs.
try {
    $Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls $TempConfigJson /inheritance:r /grant:r "*$($Sid):F" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  Note: could not restrict ~/.claude.json ACL; review manually." -ForegroundColor Yellow
    }
} catch {
    Write-Host "  Note: could not restrict ~/.claude.json ACL; review manually." -ForegroundColor Yellow
}
Move-Item -Path $TempConfigJson -Destination $McpConfigJson -Force
Write-Host "Wrote mcpServers.ahrefs to $McpConfigJson"

Write-Host ""
Write-Host "Done. Open a new Claude Code session and run /seo ahrefs metrics <url>."
