# Shared by the extension installers and uninstallers for Windows. Dot-sourced,
# never run. Same rules as extensions/common.sh: never overwrite or delete a
# skill, an agent or an MCP server entry that a Claude SEO installer did not
# write. Keep both files in step (tests/test_extension_ownership.py).

$ExtClaudeDir = Join-Path $(if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }) ".claude"
$ExtManifestName = ".claude-seo-manifest"

# Text found in every copy that releases up to v3.0.0 installed. Frozen.
$ExtSignatures = @{
    'skills/seo-bing' = 'The non-Google indexing surface. Google still rejects IndexNow (per'
    'skills/seo-dataforseo' = 'Before using any DataForSEO tool, verify the MCP server'
    'skills/seo-firecrawl' = 'Use `fetch_page.py` for single-page analysis (no API cost)'
    'skills/seo-matomo' = 'Always label the data source as "Matomo Reporting API (live)" to'
    'skills/seo-posthog' = 'author: AgriciDaniel'
    'skills/seo-shopify' = 'run shopify_env.py precheck <url>'
    'skills/seo-unlighthouse' = 'Run `extensions/unlighthouse/install.sh` (no API key needed).'
    'agents/seo-dataforseo.md' = 'Format output to match claude-seo conventions'
    'agents/seo-matomo.md' = 'Format output to match claude-seo conventions'
    'agents/seo-posthog.md' = 'Format output to match claude-seo conventions'
}

function Test-ExtLink([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    return ($null -ne $item) -and (@('SymbolicLink', 'Junction') -contains $item.LinkType)
}

# The manifest install.ps1 wrote on a manual install, or an empty string.
function Get-ExtMainManifest {
    $seo = Join-Path $ExtClaudeDir "skills/seo"
    $path = Join-Path $seo $ExtManifestName
    if ((Test-Path -LiteralPath $path -PathType Leaf) -and -not (Test-ExtLink $seo)) { return $path }
    return ''
}

# Return manual, plugin or an empty string (not installed). A plugin install
# never creates ~/.claude/skills/seo, so the plugin folders are checked too.
# $SourceDir: the folder of the extension.
function Find-ClaudeSeo([string]$SourceDir) {
    if (Test-Path (Join-Path $ExtClaudeDir "skills/seo")) { return 'manual' }
    if ($env:CLAUDE_PLUGIN_ROOT -and (Test-Path (Join-Path $env:CLAUDE_PLUGIN_ROOT "skills/seo"))) { return 'plugin' }
    $own = Split-Path -Parent (Split-Path -Parent $SourceDir)
    if ((Test-Path (Join-Path $own "skills/seo")) -and (Test-Path (Join-Path $own ".claude-plugin/plugin.json"))) { return 'plugin' }
    if (Test-Path (Join-Path $ExtClaudeDir "plugins/cache/*/claude-seo/*/skills/seo")) { return 'plugin' }
    return ''
}

function Get-ExtFrontmatterName([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return '' }
    $lines = @([System.IO.File]::ReadAllLines($Path))
    if ($lines.Count -eq 0 -or $lines[0] -cne '---') { return '' }
    for ($i = 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -ceq '---') { return '' }
        if ($lines[$i] -cmatch '^name:\s*(.*?)\s*$') { return $Matches[1].Trim('"', "'") }
    }
    return ''
}

# True when a Claude SEO installer wrote the item. $Key: such as
# skills/seo-bing. $Skill: the skill folder that holds the record.
function Test-ExtOwned([string]$Key, [string]$Skill) {
    $path = Join-Path $ExtClaudeDir $Key
    if (Test-ExtLink $path) { return $false }
    $own = Join-Path (Join-Path $ExtClaudeDir "skills/$Skill") $ExtManifestName
    foreach ($manifest in @((Get-ExtMainManifest), $own)) {
        if ($manifest -and (Test-Path -LiteralPath $manifest -PathType Leaf)) {
            if (@([System.IO.File]::ReadAllLines($manifest)) -ccontains $Key) { return $true }
        }
    }
    $doc = $path
    if (Test-Path -LiteralPath $path -PathType Container) { $doc = Join-Path $path "SKILL.md" }
    $name = (Split-Path -Leaf $Key) -replace '\.md$', ''
    if ((Get-ExtFrontmatterName $doc) -cne $name) { return $false }
    return [System.IO.File]::ReadAllText($doc).Contains($ExtSignatures[$Key])
}

# Make room for an item: move one that is not ours to a dated backup folder.
function Protect-ExtItem([string]$Key, [string]$Skill) {
    $path = Join-Path $ExtClaudeDir $Key
    if (-not (Test-Path -LiteralPath $path) -and -not (Test-ExtLink $path)) { return }
    if (Test-ExtOwned $Key $Skill) { return }
    $backup = Join-Path $ExtClaudeDir "claude-seo-backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')/$Key"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
    Move-Item -LiteralPath $path -Destination $backup
    Write-Host "  Backed up existing $path to $backup"
}

# On a plugin install: put a copy that an older release made in the dated backup
# folder, because the plugin brings its own. It is moved and not deleted, since
# an edited copy looks like one from another release. Move the agent before the
# skill: the record is inside the skill folder.
function Move-ExtOldCopy([string]$Key, [string]$Skill) {
    $path = Join-Path $ExtClaudeDir $Key
    if (-not (Test-Path -LiteralPath $path) -and -not (Test-ExtLink $path)) { return }
    if (-not (Test-ExtOwned $Key $Skill)) {
        Write-Host "  Left in place (not installed by Claude SEO): $path"
        return
    }
    $backup = Join-Path $ExtClaudeDir "claude-seo-backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')/$Key"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
    Move-Item -LiteralPath $path -Destination $backup
    Write-Host "  Moved the copy of an older Claude SEO release from $path to $backup"
}

function Write-ExtManifest([string]$Path, [string[]]$Keys) {
    $text = ''
    if ($Keys) { $text = ($Keys -join "`n") + "`n" }
    [System.IO.File]::WriteAllText($Path, $text, (New-Object System.Text.UTF8Encoding $false))
}

# Record what was installed, in the skill folder and in the main manifest.
function Save-ExtRecord([string]$Skill, [string[]]$Keys) {
    Write-ExtManifest (Join-Path (Join-Path $ExtClaudeDir "skills/$Skill") $ExtManifestName) $Keys
    $main = Get-ExtMainManifest
    if ($main) {
        $listed = @([System.IO.File]::ReadAllLines($main))
        Write-ExtManifest $main @($listed + @($Keys | Where-Object { $listed -cnotcontains $_ }))
    }
}

# Delete an item only when it is ours, and forget it in the main manifest.
# Remove the agent before the skill: the record is inside the skill folder.
function Remove-ExtItem([string]$Key, [string]$Skill) {
    $path = Join-Path $ExtClaudeDir $Key
    if (-not (Test-Path -LiteralPath $path) -and -not (Test-ExtLink $path)) {
        Write-Host "  Not installed: $path"
    } elseif (Test-ExtOwned $Key $Skill) {
        Remove-Item -LiteralPath $path -Recurse -Force
        Write-Host "  Removed: $path" -ForegroundColor Green
    } else {
        Write-Host "  Left in place (not installed by Claude SEO): $path"
    }
    $main = Get-ExtMainManifest
    if ($main) {
        $listed = @([System.IO.File]::ReadAllLines($main))
        if ($listed -ccontains $Key) { Write-ExtManifest $main @($listed | Where-Object { $_ -cne $Key }) }
    }
}

# True when an mcpServers entry has the exact shape the installer writes.
function Test-ExtMcpEntry($Entry, [string]$Package, [string]$Required, [string[]]$Optional) {
    $keys = @($Entry.PSObject.Properties | ForEach-Object { $_.Name } | Sort-Object) -join ','
    if ($keys -cne 'args,command,env' -or $Entry.command -cne 'npx') { return $false }
    $entryArgs = @($Entry.args)
    if ($entryArgs.Count -ne 2 -or $entryArgs[0] -cne '-y') { return $false }
    if (("$($entryArgs[1])" -split '@')[0] -cne $Package) { return $false }
    $names = @($Entry.env.PSObject.Properties | ForEach-Object { $_.Name })
    if ($names -cnotcontains $Required) { return $false }
    foreach ($name in $names) {
        if ($name -cne $Required -and $Optional -cnotcontains $name) { return $false }
    }
    return $true
}
