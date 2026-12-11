# DataForSEO Extension Uninstaller for Claude SEO (Windows)

$ErrorActionPreference = "Stop"

Write-Host "-> Uninstalling DataForSEO extension..." -ForegroundColor Yellow

# Remove skill
if (Test-Path "$env:USERPROFILE\.claude\skills\seo-dataforseo") {
    Remove-Item -Recurse -Force "$env:USERPROFILE\.claude\skills\seo-dataforseo"
}

# Remove agent
$agentFile = "$env:USERPROFILE\.claude\agents\seo-dataforseo.md"
if (Test-Path $agentFile) {
    Remove-Item -Force $agentFile
}

# Remove field config
$fieldConfig = "$env:USERPROFILE\.claude\skills\seo\dataforseo-field-config.json"
if (Test-Path $fieldConfig) {
    Remove-Item -Force $fieldConfig
}

# Remove MCP server entry from ~/.claude.json
$settingsFile = "$env:USERPROFILE\.claude.json"
if (Test-Path $settingsFile) {
    $pyCmd = $null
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
            $out = & $c.Exe @($c.Args + @('-c', 'print("OK")')) 2>&1 | Out-String
            if ($LASTEXITCODE -eq 0 -and $out.Trim() -eq 'OK' -and $out -notmatch 'Microsoft Store|WindowsApps|App execution alias|was not found') {
                $pyCmd = $c
                break
            }
        } catch { }
    }

    if ($null -ne $pyCmd) {
        $Sid = ""
        try {
            $Sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        } catch { $Sid = "" }
        $pyScript = @'
import json, os, re, subprocess, sys, tempfile

settings_path = sys.argv[1]
with open(settings_path, 'r', encoding='utf-8') as f:
    settings = json.load(f)
if 'mcpServers' in settings and 'dataforseo' in settings['mcpServers']:
    del settings['mcpServers']['dataforseo']
    if not settings['mcpServers']:
        del settings['mcpServers']
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(settings_path) or '.',
        prefix='.claude.json.',
        suffix='.tmp',
    )
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=2)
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
        os.replace(tmp, settings_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    print('  ok')
'@
        $env:CLAUDE_SEO_WIN_SID = $Sid
        try {
            $result = $pyScript | & $pyCmd.Exe @($pyCmd.Args + @('-', $settingsFile)) 2>&1
            $pyExit = $LASTEXITCODE
        } finally {
            Remove-Item Env:CLAUDE_SEO_WIN_SID -ErrorAction SilentlyContinue
        }
        if ($pyExit -eq 0) {
            Write-Host "  [OK] Removed dataforseo from ~/.claude.json" -ForegroundColor Green
        } else {
            Write-Host "  [!]  Could not auto-remove MCP config. Remove 'dataforseo' from ~\.claude.json manually." -ForegroundColor Yellow
        }
    } else {
        Write-Host "  [!]  Python not found. Remove 'dataforseo' from ~\.claude.json manually." -ForegroundColor Yellow
    }
}

Write-Host "[OK] DataForSEO extension uninstalled." -ForegroundColor Green
