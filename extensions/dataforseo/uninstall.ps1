# DataForSEO Extension Uninstaller for Claude SEO (Windows)

$ErrorActionPreference = "Stop"

Write-Host "-> Uninstalling DataForSEO extension..." -ForegroundColor Yellow

. (Join-Path (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) "common.ps1")

Remove-ExtItem "agents/seo-dataforseo.md" "seo-dataforseo"
Remove-ExtItem "skills/seo-dataforseo" "seo-dataforseo"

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
            $out = & $c.Exe @($c.Args + @('-I', '-c', 'print("OK")')) 2>&1 | Out-String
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
entry = (settings.get('mcpServers') or {}).get('dataforseo')
names = {'DATAFORSEO_USERNAME', 'DATAFORSEO_PASSWORD', 'ENABLED_MODULES', 'FIELD_CONFIG_PATH'}
ours = (
    isinstance(entry, dict) and set(entry) == {'command', 'args', 'env'}
    and entry['command'] == 'npx'
    and isinstance(entry['args'], list) and len(entry['args']) == 2 and entry['args'][0] == '-y'
    and str(entry['args'][1]).split('@')[0] == 'dataforseo-mcp-server'
    and isinstance(entry['env'], dict) and 'DATAFORSEO_PASSWORD' in entry['env'] and set(entry['env']) <= names
)
if entry is None:
    print('  No dataforseo entry in ~/.claude.json')
elif not ours:
    print('  Left in place (not written by this installer): the dataforseo server in ~/.claude.json')
    print('  To remove it yourself, run: claude mcp remove dataforseo')
else:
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
    print('  [OK] Removed dataforseo from ~/.claude.json')
'@
        $env:CLAUDE_SEO_WIN_SID = $Sid
        try {
            $result = $pyScript | & $pyCmd.Exe @($pyCmd.Args + @('-I', '-', $settingsFile)) 2>&1
            $pyExit = $LASTEXITCODE
        } finally {
            Remove-Item Env:CLAUDE_SEO_WIN_SID -ErrorAction SilentlyContinue
        }
        if ($pyExit -eq 0) {
            $result | ForEach-Object { Write-Host $_ }
        } else {
            Write-Host "  [!]  Could not auto-remove MCP config. Remove 'dataforseo' from ~\.claude.json manually." -ForegroundColor Yellow
        }
    } else {
        Write-Host "  [!]  Python not found. Remove 'dataforseo' from ~\.claude.json manually." -ForegroundColor Yellow
    }
}

Write-Host "[OK] DataForSEO extension uninstalled." -ForegroundColor Green
