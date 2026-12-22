#!/usr/bin/env pwsh
# claude-seo manual-install uninstaller (Windows)
#
# Removes the orchestrator skill (~/.claude/skills/seo), its sub-skills and its
# sub-agents, with the same rules as uninstall.sh.
#
# install.ps1 records every skill and agent it installs in
# ~/.claude/skills/seo/.claude-seo-manifest. When that manifest exists, only the
# entries it lists are removed, so a seo-* skill or agent you wrote yourself is
# left alone. Installs made before the manifest existed fall back to removing
# only the skills and agents those releases shipped, each when its frontmatter
# name matches its folder or file name. Any other seo-* item is left in place.
#
# Plugin-install users should use Claude Code's own command instead:
#   /plugin uninstall claude-seo@agricidaniel-claude-seo
#   /plugin marketplace remove agricidaniel-claude-seo

$ErrorActionPreference = "Stop"

function Write-Color($Color, $Text) {
    Write-Host $Text -ForegroundColor $Color
}

# Every skill and agent name that a claude-seo release shipped before this
# script wrote a manifest (v1.2.0 through v3.0.0; install.sh has had one since
# v3.0.0, so its lists end at v2.7.1). Frozen: later names are tracked by the
# manifest. install.ps1 and uninstall.ps1 hold the same lists.
$LegacySkills = ' seo seo-agentic seo-ahrefs seo-audit seo-backlinks seo-bing seo-cluster seo-competitor-pages seo-content seo-content-brief seo-dataforseo seo-drift seo-ecommerce seo-firecrawl seo-flow seo-geo seo-google seo-hreflang seo-image-gen seo-images seo-local seo-maps seo-matomo seo-page seo-plan seo-posthog seo-profound seo-programmatic seo-publish seo-schema seo-seranking seo-shopify seo-sitemap seo-sxo seo-technical seo-unlighthouse '
$LegacyAgents = ' seo-agentic seo-backlinks seo-cluster seo-content seo-dataforseo seo-drift seo-ecommerce seo-flow seo-geo seo-google seo-image-gen seo-local seo-maps seo-matomo seo-performance seo-posthog seo-schema seo-sitemap seo-sxo seo-technical seo-visual '

# True for a symbolic link or junction. The installer only creates real folders
# and files, so a link is always the user's.
function Test-IsLink([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    return ($null -ne $item) -and (@('SymbolicLink', 'Junction') -contains $item.LinkType)
}

# Return the name: field of a Markdown file's YAML frontmatter.
function Get-FrontmatterName([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return '' }
    $lines = @([System.IO.File]::ReadAllLines($Path))
    if ($lines.Count -eq 0 -or $lines[0] -cne '---') { return '' }
    for ($i = 1; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -ceq '---') { return '' }
        if ($lines[$i] -cmatch '^name:\s*(.*?)\s*$') { return $Matches[1].Trim('"', "'") }
    }
    return ''
}

function Main {
    $SkillDir = Join-Path (Join-Path $env:USERPROFILE ".claude") "skills"
    $AgentDir = Join-Path (Join-Path $env:USERPROFILE ".claude") "agents"

    Write-Color Cyan "=== Uninstalling claude-seo ==="
    Write-Host ""

    $removedSkills = 0
    $removedAgents = 0

    $claudeDir = Join-Path $env:USERPROFILE ".claude"
    $seoDir = Join-Path $SkillDir "seo"
    $manifest = Join-Path $seoDir ".claude-seo-manifest"

    if (Test-Path -LiteralPath $manifest -PathType Leaf) {
        # Read the whole manifest first: it lives inside skills/seo, which is
        # one of the entries removed below.
        foreach ($key in @([System.IO.File]::ReadAllLines($manifest))) {
            if (-not $key) { continue }
            # Accept only the exact shapes install.ps1 writes, so a damaged or
            # edited manifest can never point Remove-Item outside these folders.
            $isSkill = $key -cmatch '^skills/seo(-[A-Za-z0-9_-]+)?$'
            $isAgent = $key -cmatch '^agents/seo-[A-Za-z0-9_-]+\.md$'
            if (-not $isSkill -and -not $isAgent) {
                Write-Host "  Skipped unexpected manifest entry: $key"
                continue
            }
            $path = Join-Path $claudeDir $key
            if (Test-IsLink $path) {
                Write-Host "  Left in place (not installed by Claude SEO): $path"
            } elseif ($isSkill -and (Test-Path -LiteralPath $path -PathType Container)) {
                Remove-Item -Recurse -Force -LiteralPath $path
                Write-Color Green "  Removed: $path"
                $removedSkills++
            } elseif ($isAgent -and (Test-Path -LiteralPath $path -PathType Leaf)) {
                Remove-Item -Force -LiteralPath $path
                Write-Color Green "  Removed: $path"
                $removedAgents++
            }
        }
    } else {
        # An install made by v3.0.0 or earlier has no manifest on Windows.
        # Remove only what those releases shipped, and only a real folder or
        # file whose frontmatter name matches.
        Write-Host "  No install manifest found (older install); removing the skills and agents Claude SEO shipped."

        foreach ($subSkill in @(Get-ChildItem -Path $SkillDir -Directory -Filter "seo*" -ErrorAction SilentlyContinue)) {
            $name = $subSkill.Name
            if ($name -cne "seo" -and $name -notlike "seo-*") { continue }
            if (-not (Test-IsLink $subSkill.FullName) -and $LegacySkills.Contains(" $name ") -and
                ((Get-FrontmatterName (Join-Path $subSkill.FullName "SKILL.md")) -ceq $name)) {
                Remove-Item -Recurse -Force -LiteralPath $subSkill.FullName
                Write-Color Green "  Removed: $($subSkill.FullName)"
                $removedSkills++
            } else {
                Write-Host "  Left in place (not installed by Claude SEO): $($subSkill.FullName)"
            }
        }

        foreach ($agentFile in @(Get-ChildItem -Path $AgentDir -File -Filter "seo-*.md" -ErrorAction SilentlyContinue)) {
            $name = $agentFile.BaseName
            if (-not (Test-IsLink $agentFile.FullName) -and $LegacyAgents.Contains(" $name ") -and
                ((Get-FrontmatterName $agentFile.FullName) -ceq $name)) {
                Remove-Item -Force -LiteralPath $agentFile.FullName
                Write-Color Green "  Removed: $($agentFile.FullName)"
                $removedAgents++
            } else {
                Write-Host "  Left in place (not installed by Claude SEO): $($agentFile.FullName)"
            }
        }
    }

    Write-Host ""
    if ($removedSkills -eq 0 -and $removedAgents -eq 0) {
        Write-Color Yellow "Nothing to remove. Claude SEO does not appear to be installed."
        Write-Color Yellow "If you installed via /plugin install, run /plugin uninstall instead."
        return
    }

    Write-Color Cyan "=== claude-seo uninstalled ($removedSkills skill dirs, $removedAgents agent files) ==="
    Write-Host ""
    Write-Color Yellow "Restart Claude Code to complete removal."
}

Main
