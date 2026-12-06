# Stops the ClipForge server in WSL. Installed by scripts/install_desktop.sh.
# Asks first when something is still running or a story render is planned (planned renders only start while the
# server runs).
$Distro = '__DISTRO__'
$Repo   = '__REPO__'
$Port   = __PORT__
$Url    = "http://127.0.0.1:$Port/"  # not localhost: PowerShell tries ::1 first and hangs (mirrored networking)
$Shell  = New-Object -ComObject WScript.Shell

try { $activity = Invoke-RestMethod -Uri ($Url + 'api/activity') -TimeoutSec 10 } catch { $activity = $null }
if ($null -eq $activity) {
  $Shell.Popup('ClipForge is not running.', 4, 'ClipForge', 64) | Out-Null
  & wsl.exe -d $Distro -- bash "$Repo/scripts/start.sh" --stop | Out-Null  # clears a stale pid file
  exit 0
}

$lines = @()
foreach ($item in @($activity.items) | Select-Object -First 6) {
  $lines += ('- ' + $item.state + ': ' + $item.kind_label + ' "' + $item.label + '"')
}
foreach ($plan in @($activity.scheduled) | Select-Object -First 3) {
  $when = [DateTimeOffset]::FromUnixTimeSeconds([long]$plan.at).LocalDateTime.ToString('ddd HH:mm')
  $lines += ('- planned for ' + $when + ': "' + $plan.label + '" (only starts while ClipForge runs)')
}
if ($lines.Count -gt 0) {
  $text = "ClipForge is still busy:`n`n" + ($lines -join "`n") +
    "`n`nStop anyway? Work in progress is interrupted; you can try it again after the next start."
  if ($Shell.Popup($text, 0, 'Stop ClipForge', 4 + 48) -ne 6) { exit 0 }
}

& wsl.exe -d $Distro -- bash "$Repo/scripts/start.sh" --stop | Out-Null
$Shell.Popup('ClipForge stopped.', 3, 'ClipForge', 64) | Out-Null
