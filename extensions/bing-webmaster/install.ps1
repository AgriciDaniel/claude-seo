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
            $out = & $c.Exe @($c.Args + @('-I', '-c', 'print("OK")')) 2>&1 | Out-String
            if ($LASTEXITCODE -eq 0 -and $out.Trim() -eq 'OK' -and $out -notmatch 'Microsoft Store|WindowsApps|App execution alias|was not found') {
                return $c
            }
        } catch { } finally { $ErrorActionPreference = "Stop" }
    }
    throw "Python 3 required (tried CLAUDE_SEO_PYTHON, py -3, python3, python)."
}
$PyCmd = Resolve-Python
$SkillDir = Join-Path $HOME ".claude/skills"
$ConfigDir = if ($env:CLAUDE_SEO_PROFILE_DIR) { $env:CLAUDE_SEO_PROFILE_DIR } else { Join-Path $HOME ".config/claude-seo" }
$ConfigJson = Join-Path $ConfigDir "bing-webmaster.json"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
# Plugin installs already ship the skill (skills/seo-bing), so only the keys are
# stored. Manual installs (~/.claude/skills/seo) also get the skill copied with
# its launcher path rewritten, because they have no ${CLAUDE_PLUGIN_ROOT}.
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
if (-not $InstallMode) { throw "claude-seo not installed (no plugin install and no ~/.claude/skills/seo)" }
if ($InstallMode -eq "plugin") {
    Write-Host "claude-seo plugin detected: storing keys only."
    if (-not (Test-Path (Join-Path $PluginRoot "skills/seo-bing/SKILL.md"))) {
        Write-Host "! This plugin version does not ship the seo-bing skill yet. Update the claude-seo plugin, then /seo bing will load."
    }
}
$BingKey = (Read-Host "Bing Webmaster Tools API key" -AsSecureString)
$IdxKey  = Read-Host "IndexNow host key (8 to 128 letters, digits or dashes)"
$IdxLoc  = Read-Host "IndexNow keyLocation URL"
$BingPlain = [System.Net.NetworkCredential]::new("", $BingKey).Password
if (-not $BingPlain -and -not $IdxKey) { throw "Provide at least one of: Bing API key, IndexNow key." }
if ($InstallMode -eq "manual") {
    $SkillTarget = Join-Path $SkillDir "seo-bing"
    . (Join-Path (Split-Path -Parent $SourceDir) "common.ps1")
    Protect-ExtItem "skills/seo-bing" "seo-bing"
    New-Item -ItemType Directory -Path $SkillTarget -Force | Out-Null
    # Same rewrite the main installer applies; Claude Code's Bash tool expands $HOME on Windows too.
    $Doc = [System.IO.File]::ReadAllText((Join-Path $SourceDir "skills/seo-bing/SKILL.md"))
    $Doc = $Doc.Replace('"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo"', '"$HOME/.claude/skills/seo/scripts/claude-seo"')
    # Read-tool paths need the absolute skills directory, not a variable.
    $Doc = $Doc.Replace('${CLAUDE_PLUGIN_ROOT}/skills/', (($SkillDir -replace '\\', '/') + '/'))
    [System.IO.File]::WriteAllText((Join-Path $SkillTarget "SKILL.md"), $Doc, (New-Object System.Text.UTF8Encoding $false))
    Save-ExtRecord "seo-bing" @("skills/seo-bing")
    Write-Host "Installed skill: $SkillTarget"
}
$ConfigParent = Split-Path -Parent $ConfigJson
if (-not (Test-Path $ConfigParent)) { New-Item -ItemType Directory -Path $ConfigParent -Force | Out-Null }
$Sid = ""
try {
    $Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
} catch { $Sid = "" }
$py = @"
import json, os, re, subprocess, sys, tempfile

path = sys.argv[1]
idx_loc = sys.argv[2] if len(sys.argv) > 2 else ''
bing = os.environ.get('CLAUDE_SEO_SECRET', '')
idx_key = os.environ.get('CLAUDE_SEO_INDEXNOW_KEY', '')
data = {}
if os.path.exists(path):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except ValueError:
        sys.exit('x ' + path + ' is not valid JSON. Nothing was changed; fix it and rerun.')
if bing:
    data['BING_WEBMASTER_API_KEY'] = bing
if idx_key:
    data['INDEXNOW_KEY'] = idx_key
if idx_loc:
    data['INDEXNOW_KEY_LOCATION'] = idx_loc
os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.bing-webmaster.', suffix='.json')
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
$env:CLAUDE_SEO_SECRET = $BingPlain
$env:CLAUDE_SEO_INDEXNOW_KEY = $IdxKey
$env:CLAUDE_SEO_WIN_SID = $Sid
try {
    $py | & $PyCmd.Exe @($PyCmd.Args + @('-I', '-', $ConfigJson, $IdxLoc))
    # A native command's non-zero exit does not throw, even with Stop.
    if ($LASTEXITCODE -ne 0) { throw "Nothing was saved (python exited $LASTEXITCODE). See the message above." }
} finally {
    Remove-Item Env:CLAUDE_SEO_SECRET -ErrorAction SilentlyContinue
    Remove-Item Env:CLAUDE_SEO_INDEXNOW_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:CLAUDE_SEO_WIN_SID -ErrorAction SilentlyContinue
}
Write-Host "Done. Wrote Bing + IndexNow credentials to $ConfigJson (env vars override the file)."
Write-Host "Run: /seo bing verify-indexnow --host example.com"
