<#
.SYNOPSIS
  One-step installer for Jarvis on Windows 10/11.

.DESCRIPTION
  Installs what is missing (Python, ffmpeg, Node.js, optionally Ollama) with winget, installs PyTorch for your
  hardware (CUDA if an NVIDIA GPU is found, otherwise CPU), the Python packages and the desktop app, runs a quick
  self-test and starts Jarvis. The app's setup wizard then picks the GPU, models and AI provider.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install.ps1
  powershell -ExecutionPolicy Bypass -File install.ps1 -WithOllama      # also install Ollama for local models
  powershell -ExecutionPolicy Bypass -File install.ps1 -Cpu             # no NVIDIA GPU / force CPU PyTorch
#>
param(
  [switch]$Cpu,        # install CPU PyTorch even if an NVIDIA GPU is present
  [switch]$WithOllama, # install Ollama (local models on this PC)
  [switch]$NoLaunch    # don't start the app at the end
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Check($what) { if ($LASTEXITCODE) { throw "$what failed (exit code $LASTEXITCODE)" } }
function RefreshPath {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function WingetInstall($id) {
  if (-not (Have winget)) { throw "winget is not available. Install '$id' manually, then run this script again." }
  winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements --disable-interactivity
  RefreshPath
}
function FindPython {
  # the py launcher finds the real interpreter even when "python" is only the Microsoft Store alias
  try { $p = (& py -3 -c "import sys; print(sys.executable)" 2>$null); if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } } catch { }
  return $null
}

Step 'Python 3'
$py = FindPython
if (-not $py) { WingetInstall 'Python.Python.3.12'; $py = FindPython }
if (-not $py) { throw 'Python was installed but cannot be found yet. Open a new PowerShell window and run this script again.' }
$ver = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]'3.10') { throw "Python $ver found at $py; Jarvis needs 3.10 or newer." }
Write-Host "Using Python $ver at $py"

Step 'ffmpeg (microphone capture)'
if (Have ffmpeg) { Write-Host 'Already installed' } else { WingetInstall 'Gyan.FFmpeg' }

Step 'Node.js (desktop app)'
if (Have npm) { Write-Host 'Already installed' } else { WingetInstall 'OpenJS.NodeJS.LTS' }

Step 'PyTorch'
$gpu = (-not $Cpu) -and (Have nvidia-smi)
$index = if ($gpu) { 'https://download.pytorch.org/whl/cu126' } else { 'https://download.pytorch.org/whl/cpu' }
Write-Host ($(if ($gpu) { 'NVIDIA GPU found: installing CUDA build' } else { 'Installing CPU build' }))
& $py -m pip install --upgrade pip; Check 'pip upgrade'
& $py -m pip install torch torchaudio --index-url $index; Check 'PyTorch install'

Step 'Python packages (speech recognition, neural voice, MCP server)'
& $py -m pip install -r "$root\requirements.txt"; Check 'pip install'

Step 'Desktop app (Electron)'
Push-Location "$root\jarvis-app"
try {
  npm install --no-audit --no-fund; Check 'npm install'
  $exe = 'node_modules\electron\dist\electron.exe'
  if (-not (Test-Path $exe)) { node node_modules\electron\install.js }
  if (-not (Test-Path $exe)) {
    # Electron's own unzip can fail on new Node versions; unpack the downloaded zip with Windows' tar instead
    $ev = (Get-Content node_modules\electron\package.json -Raw | ConvertFrom-Json).version
    $zip = Get-ChildItem "$env:LOCALAPPDATA\electron\Cache" -Recurse -Filter "electron-v$ev-win32-x64.zip" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $zip) { throw 'Electron did not download. Delete jarvis-app\node_modules and run this script again.' }
    Remove-Item node_modules\electron\dist -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory node_modules\electron\dist | Out-Null
    tar -xf $zip.FullName -C node_modules\electron\dist; Check 'Electron unzip'
    Set-Content node_modules\electron\path.txt 'electron.exe' -NoNewline -Encoding ascii
  }
} finally { Pop-Location }

if ($WithOllama) {
  Step 'Ollama (local models)'
  if (Have ollama) { Write-Host 'Already installed' } else { WingetInstall 'Ollama.Ollama' }
}

Step 'Self-test'
& $py "$root\jarvis_engine.py" --selftest --quick --data "$env:TEMP\jarvis-selftest"; Check 'Self-test'

Write-Host "`nJarvis is installed." -ForegroundColor Green
if (-not (Have claude)) {
  Write-Host 'Optional: to use Claude with your subscription, install Claude Code (npm install -g @anthropic-ai/claude-code) and sign in by running "claude" once.'
}
Write-Host 'The setup wizard picks your GPU, models and AI provider, and creates a desktop shortcut.'
if (-not $NoLaunch) {
  Start-Process "$root\jarvis-app\node_modules\electron\dist\electron.exe" -ArgumentList "`"$root\jarvis-app`""
}
