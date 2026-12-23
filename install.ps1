<#
.SYNOPSIS
  One-step installer for Jarvis on Windows 10/11. Works on a brand-new PC: nothing needs to be installed first.

.DESCRIPTION
  Paste into PowerShell (Start menu -> type "PowerShell" -> Enter):

      irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1 | iex

  It downloads Jarvis (no git needed), installs what is missing (Python, ffmpeg, the Visual C++ runtime,
  optionally Ollama) with winget or, if winget isn't available, straight from the official sites. It then sets up
  a private Python environment with PyTorch for your hardware (CUDA if an NVIDIA GPU is found, otherwise CPU),
  downloads the desktop app, runs a self-test, adds Jarvis to the Start menu and opens the setup wizard.

  Options (from the web):  & ([scriptblock]::Create((irm https://raw.githubusercontent.com/kffod/jarvis-mcp-full-pc/main/install.ps1))) -WithOllama
  Options (from a clone):  powershell -ExecutionPolicy Bypass -File install.ps1 -WithOllama
#>
param(
  [switch]$Cpu,        # install CPU PyTorch even if an NVIDIA GPU is present
  [switch]$WithOllama, # install Ollama (local models on this PC)
  [switch]$NoLaunch,   # don't start the app at the end
  [string]$InstallDir = '' # where to put Full PC MCP when run from the web (default: %LOCALAPPDATA%\Programs\Jarvis-source)
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue' # the progress bar makes downloads in Windows PowerShell 5.1 many times slower
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$Repo = 'kffod/jarvis-mcp-full-pc'

# ---------- helpers ----------
function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Check($what) { if ($LASTEXITCODE) { throw "$what failed (exit code $LASTEXITCODE)" } }
function RefreshPath {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function AddUserPath($dir) {
  $user = [Environment]::GetEnvironmentVariable('Path', 'User')
  if (($user -split ';') -notcontains $dir) { [Environment]::SetEnvironmentVariable('Path', "$user;$dir".TrimStart(';'), 'User') }
  RefreshPath
}
function Download($url, $name) {
  $out = Join-Path $env:TEMP $name
  Write-Host "Downloading $url"
  Invoke-WebRequest $url -OutFile $out -UseBasicParsing
  return $out
}
function Unzip($zip, $dest) {
  New-Item -ItemType Directory -Force $dest | Out-Null
  if (Have tar.exe) { tar.exe -xf $zip -C $dest; Check 'unzip' } else { Expand-Archive $zip $dest -Force }
}
function Winget($id) {
  # true if winget ran and succeeded; false means "use the direct download instead"
  if (-not (Have winget)) { return $false }
  try {
    # Out-Host: winget's text must not become part of this function's return value
    winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements --disable-interactivity | Out-Host
    $ok = $LASTEXITCODE -eq 0
  } catch { Write-Host "winget could not run ($($_.Exception.Message)); using the direct download"; $ok = $false }
  RefreshPath
  return $ok
}
# 3.12 is the tested target; the voice package (coqui-tts) needs Python below 3.15, and PyTorch needs 64-bit
$Supported = '3.12', '3.13', '3.11', '3.10', '3.14'
function FindPython {
  # the py launcher finds real installs even when "python" is only the Microsoft Store alias
  foreach ($v in $Supported) {
    try {
      $p = (& py "-$v" -c "import sys, struct; assert struct.calcsize('P') == 8; print(sys.executable)" 2>$null)
      if ($LASTEXITCODE -eq 0 -and $p) { return "$p".Trim() }
    } catch { }
  }
  foreach ($v in $Supported) {
    $n = 'Python' + ($v -replace '\.', '')  # 64-bit installs only; 32-bit ones live in Python312-32
    foreach ($p in "$env:LOCALAPPDATA\Programs\Python\$n\python.exe", "$env:ProgramFiles\$n\python.exe") { if (Test-Path $p) { return $p } }
  }
  return $null
}
function HaveVcRuntime { (Test-Path "$env:WINDIR\System32\msvcp140.dll") -and (Test-Path "$env:WINDIR\System32\vcruntime140_1.dll") }

# ---------- get Full PC MCP itself ----------
$root = $PSScriptRoot
if (-not $root -or -not ((Test-Path (Join-Path $root 'pc-mcp-engine\jarvis_engine.py')) -or (Test-Path (Join-Path $root 'jarvis_engine.py')))) {
  if (-not $InstallDir) {
    # 1.0.x put the source in Programs\Jarvis: keep updating it there. New installs use their own folder, because
    # the app from the Windows installer (Full-PC-MCP-Setup-<version>.exe) installs to Programs\Jarvis and its uninstaller deletes that whole folder.
    $old = Join-Path $env:LOCALAPPDATA 'Programs\Jarvis'
    $InstallDir = Join-Path $env:LOCALAPPDATA 'Programs\Jarvis-source'
    if (((Test-Path (Join-Path $old 'jarvis_engine.py')) -or (Test-Path (Join-Path $old 'pc-mcp-engine\jarvis_engine.py'))) -and -not (Test-Path (Join-Path $old 'Uninstall Jarvis.exe'))) { $InstallDir = $old }
  }
  if (Test-Path (Join-Path $InstallDir 'Uninstall Jarvis.exe')) {
    throw "$InstallDir holds the Jarvis app from the Windows installer. Pick another folder with -InstallDir."
  }
  Step "Downloading Jarvis to $InstallDir"
  $ref = 'refs/heads/main'
  try { $ref = 'refs/tags/' + (Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -UseBasicParsing).tag_name } catch { }
  $zip = Download "https://github.com/$Repo/archive/$ref.zip" 'jarvis-src.zip'
  $tmp = Join-Path $env:TEMP "jarvis-src-$(Get-Random)"
  Unzip $zip $tmp
  $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
  New-Item -ItemType Directory -Force $InstallDir | Out-Null
  if (Test-Path (Join-Path $src.FullName 'pc-mcp-engine')) {
    # the engine used to sit at the top and the app in jarvis-app: remove those, so nothing runs stale code
    foreach ($f in 'server.py', 'jarvis_engine.py', 'requirements.txt', 'jarvis-app') { Remove-Item (Join-Path $InstallDir $f) -Recurse -Force -ErrorAction SilentlyContinue }
  }
  Copy-Item (Join-Path $src.FullName '*') $InstallDir -Recurse -Force # an update keeps the Python env and app runtime
  Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
  $root = $InstallDir
}
# releases up to 1.2.0 have the engine at the top and the app in jarvis-app
$engine = if (Test-Path (Join-Path $root 'pc-mcp-engine')) { Join-Path $root 'pc-mcp-engine' } else { $root }
$app = if (Test-Path (Join-Path $root 'full-pc-mcp-app')) { Join-Path $root 'full-pc-mcp-app' } else { Join-Path $root 'jarvis-app' }
Write-Host "Jarvis folder: $root"

# ---------- system parts ----------
Step 'Python 3'
$py = FindPython
if (-not $py) {
  Write-Host "No 64-bit Python $($Supported -join ', ') found; installing 3.12 (other versions stay as they are)"
  if (-not (Winget 'Python.Python.3.12') -or -not (FindPython)) {
    $exe = Download 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' 'python-setup.exe'
    Start-Process $exe -ArgumentList '/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0' -Wait
    RefreshPath
  }
  $py = FindPython
  if (-not $py) { throw 'Python was installed but cannot be found yet. Open a new PowerShell window and run the installer again.' }
}
Write-Host "Using $py"

Step 'Microsoft Visual C++ runtime (needed by PyTorch)'
if (HaveVcRuntime) { Write-Host 'Already installed' }
else {
  if (-not (Winget 'Microsoft.VCRedist.2015+.x64') -or -not (HaveVcRuntime)) {
    $exe = Download 'https://aka.ms/vs/17/release/vc_redist.x64.exe' 'vc_redist.x64.exe'
    Start-Process $exe -ArgumentList '/install /quiet /norestart' -Wait  # asks for administrator permission
  }
  if (-not (HaveVcRuntime)) {
    throw 'The Microsoft Visual C++ runtime is required. Accept the administrator prompt, or install https://aka.ms/vs/17/release/vc_redist.x64.exe yourself, then run this installer again.'
  }
}

Step 'ffmpeg (microphone capture)'
if (Have ffmpeg) { Write-Host 'Already installed' }
elseif (-not (Winget 'Gyan.FFmpeg') -or -not (Have ffmpeg)) {
  $zip = Download 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' 'ffmpeg.zip'
  $dest = Join-Path $env:LOCALAPPDATA 'Programs\ffmpeg'
  Unzip $zip $dest
  AddUserPath (Get-ChildItem $dest -Recurse -Filter ffmpeg.exe | Select-Object -First 1).DirectoryName
  Remove-Item $zip -Force
}

if ($WithOllama) {
  Step 'Ollama (local models)'
  if (Have ollama) { Write-Host 'Already installed' }
  elseif (-not (Winget 'Ollama.Ollama')) {
    $exe = Download 'https://ollama.com/download/OllamaSetup.exe' 'OllamaSetup.exe'
    # wait for the installer only: -Wait would also wait for the Ollama tray app it starts
    $p = Start-Process $exe -ArgumentList '/VERYSILENT /NORESTART' -PassThru; $null = $p.Handle; $p.WaitForExit()
    if ($p.ExitCode) { throw "Ollama setup failed (exit code $($p.ExitCode))" }
    RefreshPath
  }
}

# ---------- Python environment ----------
Step 'Python environment (private to Jarvis)'
$venv = Join-Path $root '.venv'
$vpy = Join-Path $venv 'Scripts\python.exe'
if (Test-Path $vpy) {
  # an interrupted first run, or a removed Python, leaves an environment that can never work: rebuild it
  $ok = $false
  try { $vv = (& $vpy -c "import sys, pip; print('%d.%d' % sys.version_info[:2])" 2>$null); $ok = ($LASTEXITCODE -eq 0) -and ($Supported -contains "$vv".Trim()) } catch { }
  if (-not $ok) { Write-Host 'The existing environment is broken or uses an unsupported Python; rebuilding it'; Remove-Item $venv -Recurse -Force }
}
if (-not (Test-Path $vpy)) { & $py -m venv $venv; Check 'Creating the Python environment' }
& $vpy -m pip install --upgrade pip --quiet; Check 'pip upgrade'

Step 'PyTorch (about 2.5 GB with CUDA; this takes a while)'
$build = 'cpu'
if (-not $Cpu -and (Have nvidia-smi)) {
  $gpu = ''
  try { $gpu = "$(& nvidia-smi --query-gpu=compute_cap,driver_version --format=csv,noheader 2>$null | Select-Object -First 1)".Trim() } catch { }
  # CUDA 13.2 (current PyTorch) needs driver 580+ and a Turing or newer card (compute 7.5+).
  # cu126 (PyTorch 2.14) still runs older cards and older drivers, but has no kernels for RTX 50 (compute 10+).
  if ($gpu -match '^(\d+)\.(\d+),\s*(\d+)') {
    $cc = [int]$Matches[1] * 10 + [int]$Matches[2]
    $driver = [int]$Matches[3]
    if ($driver -ge 580 -and $cc -ge 75) { $build = 'cu132' }
    elseif ($cc -ge 50 -and $cc -lt 100 -and $driver -ge 525) { $build = 'cu126' }
    elseif ($cc -lt 50) { Write-Host "This NVIDIA GPU (compute $($Matches[1]).$($Matches[2])) is too old for PyTorch's GPU builds; using the CPU build" -ForegroundColor Yellow }
    else { Write-Host "NVIDIA GPU (compute $($Matches[1]).$($Matches[2]), driver $driver) needs a newer driver for GPU speed: update it to 580 or newer, then run this installer again. Using the CPU build for now." -ForegroundColor Yellow }
  }
  else { Write-Host 'Could not read the NVIDIA GPU details (the driver may be too old); using the CPU build' -ForegroundColor Yellow }
}
Write-Host "PyTorch build: $build"
$installed = ''
try { $installed = "$(& $vpy -c "import torch; print('cu' + torch.version.cuda.replace('.', '') if torch.version.cuda else 'cpu')" 2>$null)".Trim() } catch { }
if ($installed -and $installed -ne $build) {
  Write-Host "Replacing the installed $installed build"  # pip would otherwise keep it ("Requirement already satisfied")
  & $vpy -m pip uninstall -y torch torchaudio; Check 'Removing the old PyTorch'
}
& $vpy -m pip install torch torchaudio --index-url "https://download.pytorch.org/whl/$build"; Check 'PyTorch install'
& $vpy -c "import torch"; Check 'Loading PyTorch (a missing Visual C++ runtime is the usual cause)'

Step 'Python packages (speech recognition, neural voice, MCP server)'
& $vpy -m pip install -r (Join-Path $engine 'requirements.txt'); Check 'pip install'
if ($build -eq 'cu132') {
  # faster-whisper's CTranslate2 is a CUDA 12 build; CUDA 13 PyTorch doesn't bring the cuBLAS 12 it loads
  & $vpy -m pip install nvidia-cublas-cu12; Check 'cuBLAS 12 install (GPU speech recognition)'
}

# ---------- desktop app ----------
Step 'Desktop app (Electron)'
# regex, not ConvertFrom-Json: Windows PowerShell 5.1 can't read the lockfile's empty-string key
if ((Get-Content (Join-Path $app 'package-lock.json') -Raw) -notmatch '"node_modules/electron":\s*\{\s*"version":\s*"([^"]+)"') { throw 'Electron version not found in package-lock.json' }
$ev = $Matches[1]
$dist = Join-Path $app 'node_modules\electron\dist'
$exe = Join-Path $dist 'electron.exe'
$have = if (Test-Path "$dist\version") { (Get-Content "$dist\version" -Raw).Trim().TrimStart('v') } else { '' }
if ((Test-Path $exe) -and $have -eq $ev) { Write-Host "Electron $ev already installed" }
else {
  # the app has no npm dependencies besides Electron itself, so no Node.js is needed: fetch the official build
  $zip = Download "https://github.com/electron/electron/releases/download/v$ev/electron-v$ev-win32-x64.zip" 'electron.zip'
  Remove-Item $dist -Recurse -Force -ErrorAction SilentlyContinue
  Unzip $zip $dist
  Set-Content (Join-Path $app 'node_modules\electron\path.txt') 'electron.exe' -NoNewline -Encoding ascii
  Remove-Item $zip -Force
}

Step 'Self-test'
& $vpy (Join-Path $engine 'jarvis_engine.py') --selftest --quick --data (Join-Path $env:TEMP 'jarvis-selftest'); Check 'Self-test'

# Start menu entry, so Full PC MCP can be found even before the setup wizard makes a desktop shortcut
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis.lnk'))
$lnk.TargetPath = $exe
$lnk.Arguments = "`"$app`""
$lnk.IconLocation = Join-Path $app 'icon.ico'
$lnk.Description = 'Jarvis voice assistant'
$lnk.Save()

Write-Host "`nJarvis is installed in $root" -ForegroundColor Green
Write-Host 'Start it any time from the Start menu: Jarvis. The setup wizard picks your GPU, models and AI provider.'
if (-not (Have claude)) {
  Write-Host 'Optional: to use Claude with your subscription, install Claude Code (https://docs.anthropic.com/en/docs/claude-code) and sign in once.'
}
if (-not $NoLaunch) { Start-Process $exe -ArgumentList "`"$app`"" }
