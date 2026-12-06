# Creates (or with -Remove deletes) the ClipForge shortcuts. Run by scripts/install_desktop.sh.
param([string]$Dir, [switch]$Remove)
$desktop = [Environment]::GetFolderPath('Desktop')
$menu    = Join-Path ([Environment]::GetFolderPath('Programs')) 'ClipForge'
$items = @(
  @{ Place = $desktop; Name = 'ClipForge';      Script = 'ClipForge.ps1';      Icon = 'clipforge.ico';      Note = 'Open ClipForge' },
  @{ Place = $menu;    Name = 'ClipForge';      Script = 'ClipForge.ps1';      Icon = 'clipforge.ico';      Note = 'Open ClipForge' },
  @{ Place = $menu;    Name = 'Stop ClipForge'; Script = 'Stop-ClipForge.ps1'; Icon = 'clipforge-stop.ico'; Note = 'Stop the ClipForge server' }
)
if ($Remove) {
  foreach ($item in $items) { Remove-Item -ErrorAction SilentlyContinue (Join-Path $item.Place ($item.Name + '.lnk')) }
  Remove-Item -ErrorAction SilentlyContinue -Recurse $menu
  exit 0
}
New-Item -ItemType Directory -Force -Path $menu | Out-Null
$shell = New-Object -ComObject WScript.Shell
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
foreach ($item in $items) {
  $path = Join-Path $item.Place ($item.Name + '.lnk')
  $link = $shell.CreateShortcut($path)
  $link.TargetPath = $powershell
  $link.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Dir $item.Script) + '"'
  $link.WorkingDirectory = $Dir
  $link.IconLocation = (Join-Path $Dir $item.Icon) + ',0'
  $link.WindowStyle = 7  # minimised: no console flash before PowerShell hides itself
  $link.Description = $item.Note
  $link.Save()
  Write-Output $path
}
