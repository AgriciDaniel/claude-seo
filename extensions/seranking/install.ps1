# Claude SEO - SE Ranking extension installer (Windows / PowerShell).
$ErrorActionPreference = "Stop"

function Resolve-Python {
    $candidates = @()
    if ($env:CLAUDE_SEO_PYTHON) { $candidates += @{ Exe = $env:CLAUDE_SEO_PYTHON; Args = @() } }
    $candidates += @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python3'; Args = @() },
        @{ Exe = 'python'; Args = @() }
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
        try {
            $ErrorActionPreference = "Continue"
            $out = & $c.Exe @($c.Args + @('-c', 'print("OK")')) 2>&1 | Out-String
            if ($LASTEXITCODE -eq 0 -and $out.Trim() -eq 'OK' -and $out -notmatch 'Microsoft Store|WindowsApps|App execution alias|was not found') {
                return $c
            }
        } catch { } finally { $ErrorActionPreference = "Stop" }
    }
    throw "Python 3 is required (tried CLAUDE_SEO_PYTHON, py -3, python3, python)."
}
$PyCmd = Resolve-Python

$SkillDir = Join-Path $HOME ".claude/skills"
$ConfigDir = if ($env:CLAUDE_SEO_PROFILE_DIR) { $env:CLAUDE_SEO_PROFILE_DIR } else { Join-Path $HOME ".config/claude-seo" }
$ConfigJson = Join-Path $ConfigDir "seranking.json"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Plugin installs copy the personal skill wrapper into ~/.claude/skills/seo-seranking
# (rewriting the launcher to the detected plugin root) when top-level skills/seo-seranking
# is not bundled in the plugin. Manual installs (~/.claude/skills/seo) copy the skill
# with its launcher path rewritten and install scripts/seranking_auth.py.
$InstallMode = ""
$PluginRoot = ""
if (Test-Path (Join-Path $SkillDir "seo")) {
    $InstallMode = "manual"
} elseif ($env:CLAUDE_PLUGIN_ROOT -and (Test-Path (Join-Path $env:CLAUDE_PLUGIN_ROOT "skills/seo"))) {
    $InstallMode = "plugin"; $PluginRoot = $env:CLAUDE_PLUGIN_ROOT
} else {
    $OwnRoot = Split-Path -Parent (Split-Path -Parent $SourceDir)
    if ((Test-Path (Join-Path $OwnRoot "skills/seo")) -and (Test-Path (Join-Path $OwnRoot ".claude-plugin/plugin.json"))) {
        $InstallMode = "plugin"; $PluginRoot = $OwnRoot
    } else {
        $Cached = Get-ChildItem -Path (Join-Path $HOME ".claude/plugins/cache/*/claude-seo/*/skills/seo") -Directory -ErrorAction SilentlyContinue | Select-Object -Last 1
        if ($Cached) { $InstallMode = "plugin"; $PluginRoot = Split-Path -Parent (Split-Path -Parent $Cached.FullName) }
    }
}
if (-not $InstallMode) {
    throw "claude-seo not installed (no plugin install and no ~/.claude/skills/seo)"
}
if ($InstallMode -eq "plugin") {
    if (Test-Path (Join-Path $PluginRoot "skills/seo-seranking/SKILL.md")) {
        Write-Host "claude-seo plugin detected (bundled seo-seranking skill): storing keys only."
    } else {
        Write-Host "claude-seo plugin detected: installing personal seo-seranking skill and storing keys."
    }
}

$Key = Read-Host "SE Ranking API key" -AsSecureString
$Plain = [System.Net.NetworkCredential]::new("", $Key).Password
if ([string]::IsNullOrWhiteSpace($Plain)) { throw "No key provided." }

if ($InstallMode -eq "manual") {
    $SkillTarget = Join-Path $SkillDir "seo-seranking"
    $SkillScripts = Join-Path $SkillTarget "scripts"
    $ExtScripts = Join-Path $SkillDir "seo/extensions/seranking/scripts"
    New-Item -ItemType Directory -Path $SkillScripts -Force | Out-Null
    New-Item -ItemType Directory -Path $ExtScripts -Force | Out-Null
    # Same rewrite the main installer applies; Claude Code's Bash tool expands $HOME on Windows too.
    $Doc = [System.IO.File]::ReadAllText((Join-Path $SourceDir "skills/seo-seranking/SKILL.md"))
    $Doc = $Doc.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
    [System.IO.File]::WriteAllText((Join-Path $SkillTarget "SKILL.md"), $Doc, (New-Object System.Text.UTF8Encoding $false))
    $AuthSrc = Join-Path $SourceDir "scripts/seranking_auth.py"
    Copy-Item -Path $AuthSrc -Destination (Join-Path $SkillScripts "seranking_auth.py") -Force
    Copy-Item -Path $AuthSrc -Destination (Join-Path $ExtScripts "seranking_auth.py") -Force
    Write-Host "Installed skill: $SkillTarget"
} elseif (-not (Test-Path (Join-Path $PluginRoot "skills/seo-seranking/SKILL.md"))) {
    # Plugin discovery only loads <plugin_root>/skills/*/SKILL.md. Install a
    # personal skill copy rewritten to the detected plugin root launcher.
    $SkillTarget = Join-Path $SkillDir "seo-seranking"
    $SkillScripts = Join-Path $SkillTarget "scripts"
    New-Item -ItemType Directory -Path $SkillScripts -Force | Out-Null
    $PluginLauncher = ($PluginRoot.Replace('\', '/').TrimEnd('/')) + "/scripts/claude-seo"
    $Doc = [System.IO.File]::ReadAllText((Join-Path $SourceDir "skills/seo-seranking/SKILL.md"))
    $Doc = $Doc.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"' + $PluginLauncher + '"')
    [System.IO.File]::WriteAllText((Join-Path $SkillTarget "SKILL.md"), $Doc, (New-Object System.Text.UTF8Encoding $false))
    $AuthSrc = Join-Path $SourceDir "scripts/seranking_auth.py"
    Copy-Item -Path $AuthSrc -Destination (Join-Path $SkillScripts "seranking_auth.py") -Force
    Write-Host "Installed skill: $SkillTarget"
}

$ConfigParent = Split-Path -Parent $ConfigJson
if (-not (Test-Path $ConfigParent)) { New-Item -ItemType Directory -Path $ConfigParent -Force | Out-Null }
$Sid = ""
try {
    $Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
} catch { $Sid = "" }

$pyScript = @"
import json, os, re, subprocess, sys, tempfile

path = sys.argv[1]
key = os.environ.get('CLAUDE_SEO_SECRET', '').strip()
if not key:
    sys.exit('x No key provided.')
data = {}
if os.path.exists(path):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except ValueError:
        sys.exit('x ' + path + ' is not valid JSON. Nothing was changed; fix it and rerun.')
data['SERANKING_API_KEY'] = key
os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.seranking.', suffix='.json')
try:
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    if os.name == 'nt':
        sid = os.environ.get('CLAUDE_SEO_WIN_SID', '').strip()
        if not sid:
            try:
                res = subprocess.run(['whoami', '/user', '/fo', 'csv', '/nh'], check=False, capture_output=True, text=True, timeout=10)
                m = re.search(r'S-\d-\d+(?:-\d+)+', res.stdout or '')
                if m:
                    sid = m.group(0)
            except Exception:
                sid = ''
        if sid:
            subprocess.run(['icacls', tmp, '/inheritance:r', '/grant:r', '*' + sid + ':F'], check=False, capture_output=True, text=True, timeout=10)
    os.replace(tmp, path)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
"@
$env:CLAUDE_SEO_SECRET = $Plain
$env:CLAUDE_SEO_WIN_SID = $Sid
try {
    $pyScript | & $PyCmd.Exe @($PyCmd.Args + @('-', $ConfigJson))
    # A native command's non-zero exit does not throw, even with Stop.
    if ($LASTEXITCODE -ne 0) { throw "Nothing was saved (python exited $LASTEXITCODE). See the message above." }
} finally {
    Remove-Item Env:CLAUDE_SEO_SECRET -ErrorAction SilentlyContinue
    Remove-Item Env:CLAUDE_SEO_WIN_SID -ErrorAction SilentlyContinue
}
Write-Host "Done. Wrote SE Ranking credentials to $ConfigJson (SERANKING_API_KEY env var still overrides)."
Write-Host "Try: /seo seranking ai-visibility brandname"
