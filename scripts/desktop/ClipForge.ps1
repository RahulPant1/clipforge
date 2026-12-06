# ClipForge desktop launcher. Installed by scripts/install_desktop.sh (edit the copy in the repo, then run it again).
# Starts the server in WSL (hidden) unless it is already running, waits for it, then opens ClipForge in its own
# Edge window. Closing the window leaves the server running, so jobs and planned renders carry on;
# "Stop ClipForge" stops it.
$Distro = '__DISTRO__'
$Repo   = '__REPO__'
$Port   = __PORT__
$Url    = "http://127.0.0.1:$Port/"  # not localhost: PowerShell tries ::1 first and hangs (mirrored networking)
$Log    = "\\wsl.localhost\$Distro" + ($Repo -replace '/', '\') + '\backend\data\logs\server.log'

function Test-Up {
  try { return (Invoke-WebRequest -UseBasicParsing -Uri ($Url + 'api/health') -TimeoutSec 10).StatusCode -eq 200 }
  catch { return $false }
}
function Show-Message($text, $icon) {
  (New-Object -ComObject WScript.Shell).Popup($text, 0, 'ClipForge', $icon) | Out-Null
}

if (-not (Test-Up)) {
  $server = Start-Process -FilePath 'wsl.exe' -WindowStyle Hidden -PassThru -ArgumentList @(
    '-d', $Distro, '--', 'env', "PORT=$Port", 'CLIPFORGE_LOG=1', 'bash', "`"$Repo/scripts/start.sh`"")
  $deadline = (Get-Date).AddMinutes(4)  # the first start after an update also builds the screens
  while (-not (Test-Up)) {
    if ($server.HasExited) {
      Show-Message "ClipForge did not start.`n`nWhat happened is in the log:`n$Log" 16
      exit 1
    }
    if ((Get-Date) -gt $deadline) {
      Show-Message "ClipForge is taking too long to start.`n`nWhat happened is in the log:`n$Log" 48
      exit 1
    }
    Start-Sleep -Milliseconds 700
  }
}

# Its own Edge profile: the window never depends on the main Edge (a main Edge stuck without windows swallowed the
# launch), and the app's permissions (notifications) and window size are kept apart from your browsing
$Profile = Join-Path $PSScriptRoot 'edge-profile'
try {
  Start-Process -FilePath 'msedge.exe' -ErrorAction Stop -ArgumentList @(
    "--app=$Url", "`"--user-data-dir=$Profile`"", '--no-first-run', '--no-default-browser-check')
}
catch { Start-Process $Url }  # no Edge: the default browser
