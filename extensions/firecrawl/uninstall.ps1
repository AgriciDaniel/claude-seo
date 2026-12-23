# Firecrawl Extension Uninstaller for Claude SEO (Windows)
$ErrorActionPreference = 'Stop'

Write-Host "Removing Firecrawl extension..." -ForegroundColor Yellow

$McpConfigFile = "$env:USERPROFILE\.claude.json"

. (Join-Path (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) "common.ps1")

Remove-ExtItem "skills/seo-firecrawl" "seo-firecrawl"

if (Test-Path $McpConfigFile) {
    $settings = [System.IO.File]::ReadAllText($McpConfigFile) | ConvertFrom-Json
    $entry = $settings.mcpServers.'firecrawl-mcp'
    if ($null -ne $entry -and -not (Test-ExtMcpEntry $entry 'firecrawl-mcp' 'FIRECRAWL_API_KEY')) {
        Write-Host "  Left in place (not written by this installer): the firecrawl-mcp server in ~/.claude.json"
        Write-Host "  To remove it yourself, run: claude mcp remove firecrawl-mcp"
    } elseif ($null -ne $entry) {
        $settings.mcpServers.PSObject.Properties.Remove('firecrawl-mcp')
        # Write atomically: stage to a temp file in the same directory, then
        # swap it into place, so a crash mid-write never leaves
        # ~/.claude.json truncated or half-written (it is shared with
        # Claude Code and other installers).
        # -Depth 100 (not the ConvertTo-Json default of 2, or the previous
        # 10) so an existing ~/.claude.json with deeply nested config
        # round-trips intact.
        $TempConfigFile = Join-Path (Split-Path -Parent $McpConfigFile) ".claude.json.$([guid]::NewGuid().ToString('N')).tmp"
        $jsonText = $settings | ConvertTo-Json -Depth 100
        # Write without a byte-order mark: on Windows PowerShell 5.1, Set-Content -Encoding UTF8
        # emits a BOM and Node's JSON.parse rejects it, which would make ~/.claude.json unreadable.
        [System.IO.File]::WriteAllText($TempConfigFile, $jsonText, (New-Object System.Text.UTF8Encoding $false))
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
        Write-Host "v Removed MCP server from ~/.claude.json" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "v Firecrawl extension uninstalled." -ForegroundColor Green
Write-Host "  Core Claude SEO skills are unchanged."
