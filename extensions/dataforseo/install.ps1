# DataForSEO Extension Installer for Claude SEO (Windows)
# PowerShell installation script

$ErrorActionPreference = "Stop"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "|   DataForSEO Extension - Installer   |" -ForegroundColor Cyan
Write-Host "|   For Claude SEO                     |" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Determine source directory
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Test-Path "$ScriptDir\skills\seo-dataforseo\SKILL.md") {
    $SourceDir = $ScriptDir
} elseif (Test-Path "$ScriptDir\extensions\dataforseo\skills\seo-dataforseo\SKILL.md") {
    $SourceDir = "$ScriptDir\extensions\dataforseo"
} else {
    Write-Host "[X] Cannot find extension source files." -ForegroundColor Red
    Write-Host "  Run this script from the claude-seo repo."
    exit 1
}
. (Join-Path (Split-Path -Parent $SourceDir) "common.ps1")

# Check prerequisites
$InstallMode = Find-ClaudeSeo $SourceDir
if (-not $InstallMode) {
    Write-Host "[X] Claude SEO is not installed." -ForegroundColor Red
    Write-Host "  Install it first:"
    Write-Host "    git clone --depth 1 --branch v4.0.0 https://github.com/AgriciDaniel/claude-seo.git"
    Write-Host "    powershell -ExecutionPolicy Bypass -File claude-seo\install.ps1"
    exit 1
}
Write-Host "[OK] Claude SEO detected" -ForegroundColor Green

$nodeCmd = Get-Command -Name node -ErrorAction SilentlyContinue
if ($null -eq $nodeCmd) {
    Write-Host "[X] Node.js is required but not installed." -ForegroundColor Red
    Write-Host "  Install Node.js 22+: https://nodejs.org/"
    exit 1
}

$nodeVersion = (node -v) -replace 'v','' -split '\.' | Select-Object -First 1
if ([int]$nodeVersion -lt 22) {
    Write-Host "[X] Node.js 22+ required (found v$nodeVersion)." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Node.js $(node -v) detected" -ForegroundColor Green

$npxCmd = Get-Command -Name npx -ErrorAction SilentlyContinue
if ($null -eq $npxCmd) {
    Write-Host "[X] npx is required but not found (comes with npm)." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] npx detected" -ForegroundColor Green

# Prompt for credentials
Write-Host ""
Write-Host "DataForSEO API credentials required." -ForegroundColor Yellow
Write-Host "Sign up at: https://app.dataforseo.com/register"
Write-Host ""

$DfseUsername = Read-Host "DataForSEO username (email)"
if ([string]::IsNullOrEmpty($DfseUsername)) {
    Write-Host "[X] Username cannot be empty." -ForegroundColor Red
    exit 1
}

Write-Host "DataForSEO creates the API password itself. It is not your account password."
Write-Host "Find it at: https://app.dataforseo.com/api-access"
$DfsePasswordSecure = Read-Host "DataForSEO API password" -AsSecureString
$DfsePassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($DfsePasswordSecure)
)
if ([string]::IsNullOrEmpty($DfsePassword)) {
    Write-Host "[X] API password cannot be empty." -ForegroundColor Red
    exit 1
}

# Set paths
$SkillDir = "$env:USERPROFILE\.claude\skills\seo-dataforseo"
$AgentDir = "$env:USERPROFILE\.claude\agents"
# MCP servers live in ~/.claude.json (the file `claude mcp add` writes).
# NOT ~/.claude/settings.json - `mcpServers` is not a key Claude Code reads
# there, so entries written to settings.json silently never load.
$McpConfigFile = "$env:USERPROFILE\.claude.json"
$FieldConfigPath = "$env:USERPROFILE\.claude\skills\seo\dataforseo-field-config.json"

Write-Host ""
# Merge MCP config into ~/.claude.json
Write-Host "-> Configuring MCP server..." -ForegroundColor Yellow

$settingsContent = if (Test-Path $McpConfigFile) { [System.IO.File]::ReadAllText($McpConfigFile) | ConvertFrom-Json } else { [pscustomobject]@{} }
if (-not $settingsContent.mcpServers) { $settingsContent | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) -Force }
$existing = $settingsContent.mcpServers.'dataforseo'
if ($null -ne $existing -and -not (Test-ExtMcpEntry $existing 'dataforseo-mcp-server' 'DATAFORSEO_PASSWORD' @('DATAFORSEO_USERNAME', 'ENABLED_MODULES', 'FIELD_CONFIG_PATH'))) {
    Write-Host "  ! ~/.claude.json already has a dataforseo server that this installer did not write. It was kept," -ForegroundColor Yellow
    Write-Host "    and the credentials you entered were not saved. To replace it, run:" -ForegroundColor Yellow
    Write-Host "    claude mcp remove dataforseo" -ForegroundColor Yellow
    Write-Host "    and then run this installer again." -ForegroundColor Yellow
} else {
    $settingsContent.mcpServers | Add-Member -NotePropertyName 'dataforseo' -NotePropertyValue @{
        command = 'npx'
        args = @('-y', 'dataforseo-mcp-server@2.8.10')
        env = @{
            DATAFORSEO_USERNAME = $DfseUsername
            DATAFORSEO_PASSWORD = $DfsePassword
            ENABLED_MODULES = 'SERP,KEYWORDS_DATA,ONPAGE,DATAFORSEO_LABS,BACKLINKS,DOMAIN_ANALYTICS,BUSINESS_DATA,CONTENT_ANALYSIS,AI_OPTIMIZATION'
        }
    } -Force
    # Write atomically: stage to a temp file in the same directory, then swap
    # it into place, so a crash mid-write never leaves ~/.claude.json truncated
    # or half-written (it is shared with Claude Code and other installers).
    # -Depth 100 (not the ConvertTo-Json default of 2) so an existing
    # ~/.claude.json with deeply nested config round-trips intact.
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
    Write-Host "  [OK] MCP server configured in ~/.claude.json" -ForegroundColor Green
}

if ($InstallMode -eq "manual") {
    # Install skill
    Write-Host "-> Installing DataForSEO skill..." -ForegroundColor Yellow
    Protect-ExtItem "agents/seo-dataforseo.md" "seo-dataforseo"
    Protect-ExtItem "skills/seo-dataforseo" "seo-dataforseo"
    New-Item -ItemType Directory -Force -Path $SkillDir | Out-Null
    $skillRaw = [System.IO.File]::ReadAllText("$SourceDir\skills\seo-dataforseo\SKILL.md")
    $skillRewritten = $skillRaw.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
    [System.IO.File]::WriteAllText("$SkillDir\SKILL.md", $skillRewritten, (New-Object System.Text.UTF8Encoding $false))
    New-Item -ItemType Directory -Force -Path "$SkillDir\references" | Out-Null
    Get-ChildItem -File -Path "$SourceDir\skills\seo-dataforseo\references" | ForEach-Object {
        $refRaw = [System.IO.File]::ReadAllText($_.FullName)
        $refRewritten = $refRaw.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
        [System.IO.File]::WriteAllText("$SkillDir\references\$($_.Name)", $refRewritten, (New-Object System.Text.UTF8Encoding $false))
    }

    # Install agent
    Write-Host "-> Installing DataForSEO agent..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $AgentDir | Out-Null
    $agentRaw = [System.IO.File]::ReadAllText("$SourceDir\agents\seo-dataforseo.md")
    $agentRewritten = $agentRaw.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
    [System.IO.File]::WriteAllText("$AgentDir\seo-dataforseo.md", $agentRewritten, (New-Object System.Text.UTF8Encoding $false))

    Save-ExtRecord "seo-dataforseo" @("skills/seo-dataforseo", "agents/seo-dataforseo.md")

    # Older releases installed a field config that the pinned server rejects.
    # The entry written above no longer names it, so the old copy can go.
    Remove-Item -Force -ErrorAction SilentlyContinue $FieldConfigPath
} else {
    # A copy would call a launcher path that only a manual install has.
    Write-Host "[OK] claude-seo plugin detected: its own DataForSEO skill and agent are used, nothing to copy." -ForegroundColor Green
    Move-ExtOldCopy "agents/seo-dataforseo.md" "seo-dataforseo"
    Move-ExtOldCopy "skills/seo-dataforseo" "seo-dataforseo"
}

# Pre-warm npx package
Write-Host "-> Pre-downloading dataforseo-mcp-server..." -ForegroundColor Yellow
try {
    & npx -y dataforseo-mcp-server@2.8.10 --help 2>&1 | Out-Null
} catch {
    # Ignore errors from pre-warm
}

Write-Host ""
Write-Host "[OK] DataForSEO extension installed successfully!" -ForegroundColor Green
Write-Host ""
Write-Host "Usage:" -ForegroundColor Cyan
Write-Host "  1. Start Claude Code:  claude"
Write-Host "  2. Run commands:"
Write-Host "     /seo dataforseo serp best coffee shops"
Write-Host "     /seo dataforseo keywords seo tools"
Write-Host "     /seo dataforseo backlinks example.com"
Write-Host "     /seo dataforseo ai-mentions your brand"
Write-Host ""
Write-Host "All 23 commands: see extensions\dataforseo\README.md"
Write-Host "To uninstall: .\extensions\dataforseo\uninstall.ps1"
