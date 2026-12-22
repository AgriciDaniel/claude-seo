# Claude SEO Installer for Windows
# PowerShell installation script

$ErrorActionPreference = "Stop"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "|   Claude SEO - Installer             |" -ForegroundColor Cyan
Write-Host "|   Claude Code SEO Skill              |" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Supported range. scripts/runtime.py (MIN_PYTHON, MAX_PYTHON) is the source
# of truth; tests/test_python_range.py keeps this copy in step.
$MinMinor = 11
$MaxMinor = 14
$script:SeenPython = @()

function Resolve-Python {
    # An override must be supported; it is never silently replaced.
    if ($env:CLAUDE_SEO_PYTHON) {
        return Test-PythonCandidate -Exe $env:CLAUDE_SEO_PYTHON -Args @()
    }

    # The default interpreter first, so an existing runtime keeps its Python.
    # 'py -3' means the newest installed, which can be one we do not support yet.
    $candidates = @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python3'; Args = @() },
        @{ Exe = 'python'; Args = @() }
    )
    for ($minor = $MaxMinor; $minor -ge $MinMinor; $minor--) {
        $candidates += @{ Exe = 'py'; Args = @("-3.$minor") }
        $candidates += @{ Exe = "python3.$minor"; Args = @() }
    }

    foreach ($candidate in $candidates) {
        $resolved = Test-PythonCandidate -Exe $candidate.Exe -Args $candidate.Args
        if ($null -ne $resolved) {
            return $resolved
        }
    }

    return $null
}

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string[]]$Args,
        [switch]$Quiet
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $hasNativePreference = $null -ne (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue)
    if ($hasNativePreference) {
        $previousNativePreference = $PSNativeCommandUseErrorActionPreference
    }

    try {
        $ErrorActionPreference = 'Continue'
        if ($hasNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $false
        }

        $output = & $Exe @Args 2>&1 | ForEach-Object { $_.ToString() }
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        if ($hasNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $previousNativePreference
        }
    }

    if (-not $Quiet -and $null -ne $output -and $output.Count -gt 0) {
        $output | ForEach-Object { Write-Host $_ }
    }

    return @{ ExitCode = $exitCode; Output = $output }
}

function Test-PythonCandidate {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$Args = @()
    )

    $pythonCmd = Get-Command -Name $Exe -ErrorAction SilentlyContinue
    if ($null -eq $pythonCmd) {
        return $null
    }

    $probeCode = "import sys; print(sys.executable); print(sys.version.split()[0]); raise SystemExit(0 if (3, $MinMinor) <= sys.version_info[:2] <= (3, $MaxMinor) else 1)"
    $probe = Invoke-External -Exe $Exe -Args @($Args + @('-I', '-c', $probeCode)) -Quiet
    $probeText = ($probe.Output -join "`n")

    if ($probeText -match 'Microsoft Store|WindowsApps|App execution alias|was not found') {
        return $null
    }

    if ($probe.ExitCode -ne 0) {
        if ($probe.ExitCode -eq 1 -and $probe.Output.Count -ge 2 -and "$($probe.Output[1])" -match '^\d+\.\d+') {
            $script:SeenPython += "$($probe.Output[1]) ($(@($Exe) + $Args -join ' '))"
        }
        return $null
    }

    return @{ Exe = $Exe; Args = $Args }
}

# Check prerequisites
$python = Resolve-Python
if ($null -eq $python) {
    $found = 'no Python'
    if ($script:SeenPython.Count -gt 0) { $found = $script:SeenPython -join ', ' }
    if ($env:CLAUDE_SEO_PYTHON) {
        Write-Host "[x] CLAUDE_SEO_PYTHON must be Python 3.$MinMinor to 3.$MaxMinor. Found: $found." -ForegroundColor Red
    } else {
        Write-Host "[x] Claude SEO needs Python 3.$MinMinor to 3.$MaxMinor. Found: $found. Install Python 3.$MaxMinor from python.org or set CLAUDE_SEO_PYTHON." -ForegroundColor Red
    }
    exit 1
}

try {
    $pythonVersion = & $python.Exe @($python.Args + @('--version')) 2>&1
    Write-Host "[+] $pythonVersion detected" -ForegroundColor Green
} catch {
    Write-Host "[x] Python is installed but could not be executed." -ForegroundColor Red
    exit 1
}

try {
    git --version | Out-Null
    Write-Host "[+] Git detected" -ForegroundColor Green
} catch {
    Write-Host "[x] Git is required but not installed." -ForegroundColor Red
    exit 1
}

# Set paths
$SkillDir = "$env:USERPROFILE\.claude\skills\seo"
$AgentDir = "$env:USERPROFILE\.claude\agents"
$RepoUrl = "https://github.com/AgriciDaniel/claude-seo"
# Pin to a specific release tag to prevent silent updates from main.
# This default MUST be bumped on every release. CI guard
# (tests/test_manifest_consistency.py) enforces this matches plugin.json.
# Override: $env:CLAUDE_SEO_TAG = 'main'; .\install.ps1
$RepoTag = if ($env:CLAUDE_SEO_TAG) { $env:CLAUDE_SEO_TAG } else { 'v4.0.0' }

# Track what this installer owns, as install.sh does. A skill or agent with the
# same name that an earlier claude-seo install did not create belongs to the
# user, so it is moved to a dated backup folder instead of being overwritten.
# The manifest also lets uninstall.ps1 remove only what was installed here.
$ClaudeDir = "$env:USERPROFILE\.claude"
$ManifestName = '.claude-seo-manifest'
$BackupDir = "$ClaudeDir\claude-seo-backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
$script:OldManifest = @()
$script:NewManifest = @()
$script:LegacyInstall = $false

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

# True when an earlier claude-seo install put the existing item there.
function Test-OwnedByClaudeSeo([string]$Path, [string]$Key) {
    if (Test-IsLink $Path) { return $false }
    if ($script:OldManifest -ccontains $Key) { return $true }
    if (-not $script:LegacyInstall) { return $false }
    if ($Key -cmatch '^skills/(.+)$') {
        $name = $Matches[1]
        return $LegacySkills.Contains(" $name ") -and ((Get-FrontmatterName (Join-Path $Path 'SKILL.md')) -ceq $name)
    }
    if ($Key -cmatch '^agents/(.+)\.md$') {
        $name = $Matches[1]
        return $LegacyAgents.Contains(" $name ") -and ((Get-FrontmatterName $Path) -ceq $name)
    }
    return $false
}

# Record $Key (relative to ~/.claude, with forward slashes) as installed here.
# An existing item that is not ours is moved to the backup folder first.
function Add-Claim([string]$Key) {
    if ($script:NewManifest -ccontains $Key) { return }
    $path = Join-Path $ClaudeDir $Key
    if (((Test-Path -LiteralPath $path) -or (Test-IsLink $path)) -and -not (Test-OwnedByClaudeSeo $path $Key)) {
        $saved = Join-Path $BackupDir $Key
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $saved) | Out-Null
        Move-Item -LiteralPath $path -Destination $saved
        Write-Host "  Backed up existing $path to $saved" -ForegroundColor Yellow
    }
    $script:NewManifest += $Key
}

# Clone to temp directory
$TempDir = Join-Path $env:TEMP "claude-seo-install"
if (Test-Path $TempDir) {
    Remove-Item -Recurse -Force $TempDir
}

$keepTemp = ($env:CLAUDE_SEO_KEEP_TEMP -eq '1')

try {
    Write-Host ">> Downloading Claude SEO ($RepoTag)..." -ForegroundColor Yellow
    $clone = Invoke-External -Exe 'git' -Args @('clone','-c','core.autocrlf=false','--depth','1','--branch',$RepoTag,$RepoUrl,$TempDir) -Quiet
    if ($clone.ExitCode -ne 0) {
        throw "git clone failed. Output:`n$($clone.Output -join "`n")"
    }

    # Every release since v1.2.0 put the orchestrator SKILL.md (name: seo) and
    # these two scripts in skills\seo, which identifies an install that has no
    # manifest.
    $oldManifestPath = Join-Path $SkillDir $ManifestName
    if (-not (Test-IsLink $SkillDir)) {
        if (Test-Path -LiteralPath $oldManifestPath -PathType Leaf) {
            $script:OldManifest = @([System.IO.File]::ReadAllLines($oldManifestPath))
        } elseif (((Get-FrontmatterName (Join-Path $SkillDir 'SKILL.md')) -ceq 'seo') -and
            (Test-Path (Join-Path $SkillDir 'scripts\fetch_page.py')) -and
            (Test-Path (Join-Path $SkillDir 'scripts\parse_html.py'))) {
            $script:LegacyInstall = $true
            Write-Host "  Found an earlier Claude SEO install; upgrading it in place."
        }
    }

    # Copy skill files
    Write-Host "=> Installing skill files..." -ForegroundColor Yellow
    $skillSource = Join-Path $TempDir 'skills\seo'
    if (-not (Test-Path $skillSource)) {
        throw "Could not find skill source folder in repo clone."
    }
    Add-Claim 'skills/seo'
    New-Item -ItemType Directory -Force -Path $SkillDir | Out-Null
    New-Item -ItemType Directory -Force -Path $AgentDir | Out-Null
    Copy-Item -Recurse -Force (Join-Path $skillSource '*') $SkillDir

    # Copy sub-skills
    $SkillsPath = "$TempDir\skills"
    if (Test-Path $SkillsPath) {
        Get-ChildItem -Directory $SkillsPath | ForEach-Object {
            Add-Claim "skills/$($_.Name)"
            $target = "$env:USERPROFILE\.claude\skills\$($_.Name)"
            New-Item -ItemType Directory -Force -Path $target | Out-Null
            Copy-Item -Recurse -Force "$($_.FullName)\*" $target
        }
    }

    # Copy schema templates
    $SchemaPath = "$TempDir\schema"
    if (Test-Path $SchemaPath) {
        $SkillSchema = "$SkillDir\schema"
        New-Item -ItemType Directory -Force -Path $SkillSchema | Out-Null
        Copy-Item -Recurse -Force "$SchemaPath\*" $SkillSchema
    }

    # Copy deterministic data files consumed by bundled scripts such as
    # seo_updates.py. Keep the repository-relative data\ layout intact.
    $DataPath = "$TempDir\data"
    if (Test-Path $DataPath) {
        $SkillData = "$SkillDir\data"
        New-Item -ItemType Directory -Force -Path $SkillData | Out-Null
        Copy-Item -Recurse -Force "$DataPath\*" $SkillData
    }

    # Copy reference docs
    $PdfPath = "$TempDir\pdf"
    if (Test-Path $PdfPath) {
        $SkillPdf = "$SkillDir\pdf"
        New-Item -ItemType Directory -Force -Path $SkillPdf | Out-Null
        Copy-Item -Recurse -Force "$PdfPath\*" $SkillPdf
    }

    # Copy agents
    Write-Host "=> Installing subagents..." -ForegroundColor Yellow
    $AgentsPath = Join-Path $TempDir 'agents'
    if (Test-Path $AgentsPath) {
        Get-ChildItem -File -Path $AgentsPath -Filter '*.md' | ForEach-Object {
            Add-Claim "agents/$($_.Name)"
            Copy-Item -Force $_.FullName $AgentDir
        }
    }

    # Copy shared scripts
    $ScriptsPath = "$TempDir\scripts"
    if (Test-Path $ScriptsPath) {
        $SkillScripts = "$SkillDir\scripts"
        New-Item -ItemType Directory -Force -Path $SkillScripts | Out-Null
        Copy-Item -Recurse -Force "$ScriptsPath\*" $SkillScripts
    }

    # Copy the stable launcher used by skill and agent instructions. It ships in
    # scripts/ (never a top-level bin/, which hosted marketplaces reject) and
    # resolves runtime.py as a sibling, so it lands beside the copied scripts.
    $LauncherSource = Join-Path $ScriptsPath 'claude-seo'
    $SkillLauncherDir = Join-Path $SkillDir 'scripts'
    if (Test-Path $LauncherSource) {
        New-Item -ItemType Directory -Force -Path $SkillLauncherDir | Out-Null
        Copy-Item -Force $LauncherSource (Join-Path $SkillLauncherDir 'claude-seo')
    }

    # Copy hooks
    Write-Host "  Note: hook enforcement requires plugin install; manual hook copy is best-effort." -ForegroundColor Yellow
    $HooksPath = "$TempDir\hooks"
    if (Test-Path $HooksPath) {
        $SkillHooks = "$SkillDir\hooks"
        New-Item -ItemType Directory -Force -Path $SkillHooks | Out-Null
        Copy-Item -Recurse -Force "$HooksPath\*" $SkillHooks
    }

    # Copy extensions (optional add-ons: dataforseo, banana)
    $ExtensionsPath = Join-Path $TempDir 'extensions'
    if (Test-Path $ExtensionsPath) {
        Write-Host "=> Installing extensions..." -ForegroundColor Yellow
        Get-ChildItem -Directory $ExtensionsPath | ForEach-Object {
            $extName = $_.Name
            $extDir = $_.FullName
            # Extension skills
            $extSkills = Join-Path $extDir 'skills'
            if (Test-Path $extSkills) {
                Get-ChildItem -Directory $extSkills | ForEach-Object {
                    Add-Claim "skills/$($_.Name)"
                    $target = "$env:USERPROFILE\.claude\skills\$($_.Name)"
                    New-Item -ItemType Directory -Force -Path $target | Out-Null
                    Copy-Item -Recurse -Force "$($_.FullName)\*" $target
                }
            }
            # Extension agents
            $extAgents = Join-Path $extDir 'agents'
            if (Test-Path $extAgents) {
                Get-ChildItem -File -Path $extAgents -Filter '*.md' | ForEach-Object {
                    Add-Claim "agents/$($_.Name)"
                    Copy-Item -Force $_.FullName $AgentDir
                }
            }
            # Extension references
            $extRefs = Join-Path $extDir 'references'
            if (Test-Path $extRefs) {
                $refTarget = "$SkillDir\extensions\$extName\references"
                New-Item -ItemType Directory -Force -Path $refTarget | Out-Null
                Copy-Item -Recurse -Force "$extRefs\*" $refTarget
            }
            # Extension scripts
            $extScripts = Join-Path $extDir 'scripts'
            if (Test-Path $extScripts) {
                $scriptTarget = "$SkillDir\extensions\$extName\scripts"
                New-Item -ItemType Directory -Force -Path $scriptTarget | Out-Null
                Copy-Item -Recurse -Force "$extScripts\*" $scriptTarget
            }
        }
    }

    # Copying over an earlier install leaves the files this release no longer
    # ships. Delete each one whose text a release shipped; keep a changed one.
    $retiredList = Join-Path $TempDir 'data\retired-files.txt'
    if (Test-Path -LiteralPath $retiredList -PathType Leaf) {
        $removedFiles = 0
        foreach ($line in [System.IO.File]::ReadAllLines($retiredList)) {
            $key, $blobs = $line.Trim() -split ' '
            if ($key -cnotmatch '^skills/') { continue }
            $path = Join-Path $ClaudeDir $key
            if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or (Test-IsLink $path)) { continue }
            $blob = "$(git hash-object --no-filters -- $path)"
            if ($blob.Length -ge 12 -and $blobs -ccontains $blob.Substring(0, 12)) {
                Remove-Item -LiteralPath $path -Force
                $folder = Split-Path -Parent $path
                if (-not (Get-ChildItem -LiteralPath $folder -Force)) {
                    Remove-Item -LiteralPath $folder -Force
                }
                $removedFiles++
            } else {
                Write-Host "  Left in place (changed since it was installed, no longer used): $path" -ForegroundColor Yellow
            }
        }
        if ($removedFiles) { Write-Host "  Removed $removedFiles file(s) of an older release that are no longer used." }
    }

    # Keep the earlier manifest's entries that are still on disk but that this
    # release no longer ships, so uninstall.ps1 can still remove them.
    foreach ($key in $script:OldManifest) {
        if ($key -cnotmatch '^(skills/seo-[A-Za-z0-9_-]+|agents/seo-[A-Za-z0-9_-]+\.md)$') { continue }
        $path = Join-Path $ClaudeDir $key
        if ((Test-Path -LiteralPath $path) -and -not (Test-IsLink $path) -and $script:NewManifest -cnotcontains $key) {
            $script:NewManifest += $key
        }
    }

    # An install from before the manifest can hold skills and agents that this
    # release no longer ships. Record those too, or uninstall.ps1 would leave them.
    if ($script:LegacyInstall) {
        $legacyKeys = @($LegacySkills.Trim() -split ' ' | ForEach-Object { "skills/$_" })
        $legacyKeys += @($LegacyAgents.Trim() -split ' ' | ForEach-Object { "agents/$_.md" })
        foreach ($key in $legacyKeys) {
            if ($script:NewManifest -cnotcontains $key -and (Test-OwnedByClaudeSeo (Join-Path $ClaudeDir $key) $key)) {
                $script:NewManifest += $key
            }
        }
    }

    # Record what this install owns, for the next install and for uninstall.ps1.
    [System.IO.File]::WriteAllText((Join-Path $SkillDir $ManifestName), (($script:NewManifest -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
    if (Test-Path -LiteralPath $BackupDir) {
        Write-Host "  Your own files that shared a name with Claude SEO are in $BackupDir" -ForegroundColor Yellow
    }

    # Copy requirements.txt to skill dir for retry
    $reqFile = Join-Path $TempDir 'requirements.txt'
    $installedReqFile = Join-Path $SkillDir 'requirements.txt'
    if (Test-Path $reqFile) {
        Copy-Item -Force $reqFile $installedReqFile
    }
    $pluginManifest = Join-Path $TempDir '.claude-plugin\plugin.json'
    if (Test-Path $pluginManifest) {
        Copy-Item -Force $pluginManifest (Join-Path $SkillDir 'runtime-plugin.json')
    }

    # Manual installs have no ${CLAUDE_PLUGIN_ROOT}. Rewrite the canonical
    # launcher token in installed Markdown to the absolute installed path.
    # Claude Code's Bash tool expands $HOME on Windows as well as Unix. The
    # replacement consumes the plugin-root token, so a second pass is a no-op.
    $pluginRunner = '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run'
    $manualRunner = '"$HOME/.claude/skills/seo/scripts/claude-seo" run'
    $installedDocs = @()
    Get-ChildItem -Path $SkillsPath -Directory | ForEach-Object {
        $sourceRoot = $_.FullName
        $targetRoot = "$env:USERPROFILE\.claude\skills\$($_.Name)"
        $installedDocs += Get-ChildItem -Path $sourceRoot -Recurse -File -Filter '*.md' | ForEach-Object {
            $relative = $_.FullName.Substring($sourceRoot.Length).TrimStart('\','/')
            Get-Item (Join-Path $targetRoot $relative) -ErrorAction SilentlyContinue
        }
    }
    Get-ChildItem -Path $ExtensionsPath -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $extName = $_.Name
        $extSkills = Join-Path $_.FullName 'skills'
        Get-ChildItem -Path $extSkills -Directory -ErrorAction SilentlyContinue | ForEach-Object {
            $sourceRoot = $_.FullName
            $targetRoot = "$env:USERPROFILE\.claude\skills\$($_.Name)"
            $installedDocs += Get-ChildItem -Path $sourceRoot -Recurse -File -Filter '*.md' | ForEach-Object {
                $relative = $_.FullName.Substring($sourceRoot.Length).TrimStart('\','/')
                Get-Item (Join-Path $targetRoot $relative) -ErrorAction SilentlyContinue
            }
        }
        $extRefs = Join-Path $_.FullName 'references'
        if (Test-Path $extRefs) {
            $targetRefs = Join-Path $SkillDir "extensions\$extName\references"
            $installedDocs += Get-ChildItem -Path $extRefs -Recurse -File -Filter '*.md' | ForEach-Object {
                $relative = $_.FullName.Substring($extRefs.Length).TrimStart('\','/')
                Get-Item (Join-Path $targetRefs $relative) -ErrorAction SilentlyContinue
            }
        }
    }
    $agentSources = @()
    $agentSources += Get-ChildItem -Path $AgentsPath -File -Filter '*.md' -ErrorAction SilentlyContinue
    $agentSources += Get-ChildItem -Path $ExtensionsPath -Recurse -File -Filter '*.md' -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq 'agents' }
    $installedDocs += $agentSources | ForEach-Object {
        Get-Item (Join-Path $AgentDir $_.Name) -ErrorAction SilentlyContinue
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $installedDocs | ForEach-Object {
        $text = [System.IO.File]::ReadAllText($_.FullName)
        $pluginSetup = '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" setup'
        $pluginDoctor = '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" doctor'
        $manualSetup = '"$HOME/.claude/skills/seo/scripts/claude-seo" setup'
        $manualDoctor = '"$HOME/.claude/skills/seo/scripts/claude-seo" doctor'
        $updated = $text.Replace($pluginRunner, $manualRunner)
        $updated = $updated.Replace($pluginSetup, $manualSetup)
        $updated = $updated.Replace($pluginDoctor, $manualDoctor)
        # Read-tool paths need the absolute skills directory, not a variable.
        $updated = $updated.Replace('${CLAUDE_PLUGIN_ROOT}/skills/', (($env:USERPROFILE -replace '\\', '/') + '/.claude/skills/'))
        if ($updated -ne $text) {
            [System.IO.File]::WriteAllText($_.FullName, $updated, $utf8NoBom)
        }
    }

    # Use the same standard-library runtime on Windows. It creates an isolated
    # .venv with Scripts\python.exe and installs Chromium through that interpreter.
    Write-Host "=> Creating isolated Python runtime..." -ForegroundColor Yellow
    $runtimeScript = Join-Path $SkillDir 'scripts\runtime.py'
    $runtime = Invoke-External -Exe $python.Exe -Args @($python.Args + @($runtimeScript,'setup'))
    if ($runtime.ExitCode -ne 0 -and $runtime.ExitCode -ne 10) {
        throw "Core Python runtime setup failed. Installation is incomplete."
    }
    if ($runtime.ExitCode -eq 10) {
        Write-Host "  [!] Core runtime installed, but Chromium setup is incomplete." -ForegroundColor Yellow
    }
} catch {
    Write-Host ""
    Write-Host "[x] Installation failed: $($_.Exception.Message)" -ForegroundColor Red
    if ($keepTemp -and (Test-Path $TempDir)) {
        Write-Host "Temp dir kept at: $TempDir" -ForegroundColor Yellow
    }
    throw
} finally {
    if (-not $keepTemp -and (Test-Path $TempDir)) {
        Remove-Item -Recurse -Force $TempDir
    }
}

Write-Host ""
Write-Host "[+] Claude SEO installed successfully!" -ForegroundColor Green
Write-Host ""
Write-Host "Usage:" -ForegroundColor Cyan
Write-Host "  1. Start Claude Code:  claude"
Write-Host "  2. Run commands:       /seo audit https://example.com"
Write-Host ""
Write-Host "Python deps location: $installedReqFile" -ForegroundColor Gray
