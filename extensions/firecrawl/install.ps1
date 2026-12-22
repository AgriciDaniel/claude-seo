# Firecrawl Extension Installer for Claude SEO (Windows)
$ErrorActionPreference = 'Stop'

Write-Host "====================================" -ForegroundColor Cyan
Write-Host "  Firecrawl Extension - Installer" -ForegroundColor Cyan
Write-Host "  For Claude SEO" -ForegroundColor Cyan
Write-Host "====================================" -ForegroundColor Cyan
Write-Host ""

$SkillDir = "$env:USERPROFILE\.claude\skills\seo-firecrawl"
# MCP servers live in ~/.claude.json (the file `claude mcp add` writes).
# NOT ~/.claude/settings.json - `mcpServers` is not a key Claude Code reads
# there, so entries written to settings.json silently never load.
$McpConfigFile = "$env:USERPROFILE\.claude.json"

# Determine source directory
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceDir = $null
if (Test-Path "$ScriptDir\skills\seo-firecrawl\SKILL.md") {
    $SourceDir = $ScriptDir
} elseif (Test-Path "$ScriptDir\extensions\firecrawl\skills\seo-firecrawl\SKILL.md") {
    $SourceDir = "$ScriptDir\extensions\firecrawl"
} else {
    Write-Host "x Cannot find extension source files." -ForegroundColor Red
    exit 1
}
. (Join-Path (Split-Path -Parent $SourceDir) "common.ps1")

# Check prerequisites
if (-not (Find-ClaudeSeo $SourceDir)) {
    Write-Host "x Claude SEO is not installed." -ForegroundColor Red
    Write-Host "  Install it first:"
    Write-Host "    git clone --depth 1 --branch v4.0.0 https://github.com/AgriciDaniel/claude-seo.git"
    Write-Host "    powershell -ExecutionPolicy Bypass -File claude-seo\install.ps1"
    exit 1
}
Write-Host "v Claude SEO detected" -ForegroundColor Green

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "x Node.js 22+ is required but not installed." -ForegroundColor Red
    exit 1
}
$nodeVersion = (node -v 2>$null) -replace 'v',''
if (-not $nodeVersion) {
    Write-Host "x Node.js 22+ is required but not installed." -ForegroundColor Red
    exit 1
}
$major = [int]($nodeVersion -split '\.')[0]
if ($major -lt 22) {
    Write-Host "x Node.js 22+ required (found v$nodeVersion)." -ForegroundColor Red
    exit 1
}
Write-Host "v Node.js v$nodeVersion detected" -ForegroundColor Green

# Prompt for API key
Write-Host ""
Write-Host "Firecrawl API key required." -ForegroundColor Yellow
Write-Host "Sign up at: https://www.firecrawl.dev/app/sign-up"
Write-Host "Plans, free credits and costs: https://docs.firecrawl.dev/billing"
Write-Host ""

$apiKey = Read-Host "Firecrawl API key" -AsSecureString
$apiKeyPlain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($apiKey))
if ([string]::IsNullOrWhiteSpace($apiKeyPlain)) {
    Write-Host "x API key cannot be empty." -ForegroundColor Red
    exit 1
}

Write-Host ""
# Configure MCP server
Write-Host "=> Configuring MCP server..." -ForegroundColor Yellow
$settingsContent = if (Test-Path $McpConfigFile) { [System.IO.File]::ReadAllText($McpConfigFile) | ConvertFrom-Json } else { [pscustomobject]@{} }
if (-not $settingsContent.mcpServers) { $settingsContent | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) -Force }
$existing = $settingsContent.mcpServers.'firecrawl-mcp'
if ($null -ne $existing -and -not (Test-ExtMcpEntry $existing 'firecrawl-mcp' 'FIRECRAWL_API_KEY')) {
    Write-Host "  ! ~/.claude.json already has a firecrawl-mcp server that this installer did not write. It was kept," -ForegroundColor Yellow
    Write-Host "    and the credentials you entered were not saved. To replace it, run:" -ForegroundColor Yellow
    Write-Host "    claude mcp remove firecrawl-mcp" -ForegroundColor Yellow
    Write-Host "    and then run this installer again." -ForegroundColor Yellow
} else {
    $settingsContent.mcpServers | Add-Member -NotePropertyName 'firecrawl-mcp' -NotePropertyValue @{
        command = 'npx'
        args = @('-y', 'firecrawl-mcp@3.11.0')
        env = @{ FIRECRAWL_API_KEY = $apiKeyPlain }
    } -Force
    # Write atomically: stage to a temp file in the same directory, then swap
    # it into place, so a crash mid-write never leaves ~/.claude.json truncated
    # or half-written (it is shared with Claude Code and other installers).
    # -Depth 100 (not the ConvertTo-Json default of 2, or the previous 10) so an
    # existing ~/.claude.json with deeply nested config round-trips intact.
    $TempConfigFile = Join-Path (Split-Path -Parent $McpConfigFile) ".claude.json.$([guid]::NewGuid().ToString('N')).tmp"
    $jsonText = $settingsContent | ConvertTo-Json -Depth 100
    # Write without a byte-order mark: on Windows PowerShell 5.1, Set-Content -Encoding UTF8
    # emits a BOM and Node's JSON.parse rejects it, which would make ~/.claude.json unreadable.
    [System.IO.File]::WriteAllText($TempConfigFile, $jsonText, (New-Object System.Text.UTF8Encoding $false))
    # Restrict the staged temp file to the current user by SID before swapping it
    # into place, eliminating any window where credentials inherit parent ACLs.
    try {
        $Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        & icacls $TempConfigFile /inheritance:r /grant:r "*$($Sid):F" | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  Note: could not restrict ~/.claude.json ACL; review manually." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "  Note: could not restrict ~/.claude.json ACL; review manually." -ForegroundColor Yellow
    }
    Move-Item -Path $TempConfigFile -Destination $McpConfigFile -Force
    Write-Host "  v MCP server configured" -ForegroundColor Green
}

# Install skill
Write-Host "=> Installing Firecrawl skill..." -ForegroundColor Yellow
# The plugin does not ship this skill, so it is copied on every install.
Protect-ExtItem "skills/seo-firecrawl" "seo-firecrawl"
New-Item -ItemType Directory -Force -Path $SkillDir | Out-Null
Copy-Item "$SourceDir\skills\seo-firecrawl\SKILL.md" "$SkillDir\SKILL.md" -Force
Save-ExtRecord "seo-firecrawl" @("skills/seo-firecrawl")

# Pre-warm (ignore non-fatal npm stderr notices under Stop)
Write-Host "=> Pre-downloading firecrawl-mcp..." -ForegroundColor Yellow
try {
    $ErrorActionPreference = 'Continue'
    & npx -y firecrawl-mcp@3.11.0 --help *> $null
} finally {
    $ErrorActionPreference = 'Stop'
}

Write-Host ""
Write-Host "v Firecrawl extension installed!" -ForegroundColor Green
Write-Host ""
Write-Host "Usage:"
Write-Host "  /seo firecrawl crawl https://example.com"
Write-Host "  /seo firecrawl map https://example.com"
Write-Host "  /seo firecrawl scrape https://example.com/page"
Write-Host '  /seo firecrawl search "site:example.com your query"'
