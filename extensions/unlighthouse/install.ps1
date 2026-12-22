$ErrorActionPreference = "Stop"
if (-not (Get-Command node -ErrorAction SilentlyContinue))   { throw "Node.js 22+ required" }
$nodeMajor = [int](((node -v) -replace 'v', '') -split '\.')[0]
if ($nodeMajor -lt 22)                                       { throw "Node.js 22+ required (found v$nodeMajor)" }
if (-not (Get-Command npx -ErrorAction SilentlyContinue))    { throw "Node 22+ / npx required" }
$SkillDir = Join-Path $HOME ".claude/skills"
if (-not (Test-Path (Join-Path $SkillDir "seo"))) {
    throw "The Unlighthouse extension needs a script install of Claude SEO (~/.claude/skills/seo). Its skill cannot run the scripts of a plugin install. Nothing was installed. To make a script install, run install.ps1 of claude-seo. See docs/INSTALLATION.md."
}
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillTarget = Join-Path $SkillDir "seo-unlighthouse"
. (Join-Path (Split-Path -Parent $SourceDir) "common.ps1")
Protect-ExtItem "skills/seo-unlighthouse" "seo-unlighthouse"
New-Item -ItemType Directory -Path $SkillTarget -Force | Out-Null
$skillRaw = [System.IO.File]::ReadAllText((Join-Path $SourceDir "skills/seo-unlighthouse/SKILL.md"))
$skillRewritten = $skillRaw.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
[System.IO.File]::WriteAllText((Join-Path $SkillTarget "SKILL.md"), $skillRewritten, (New-Object System.Text.UTF8Encoding $false))
Save-ExtRecord "seo-unlighthouse" @("skills/seo-unlighthouse")
try {
    $ErrorActionPreference = "Continue"
    & npx --yes --package=unlighthouse@0.13.5 unlighthouse-ci --help *> $null
} finally {
    $ErrorActionPreference = "Stop"
}
Write-Host "Done."
