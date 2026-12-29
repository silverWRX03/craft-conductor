# every rclone of my home that starts, once each: when it started and what it does (for 20 minutes); and when my panel's program starts
$seen = @{}; $end = (Get-Date).AddMinutes(20)
while ((Get-Date) -lt $end) {
  Get-CimInstance Win32_Process -Filter "Name='rclone.exe' or Name='craft-conductor-windows-x64.exe'" | Where-Object { $_.Name -ne 'rclone.exe' -or $_.ExecutablePath -like '*v0.31.3-win11*h811*' } | ForEach-Object {
    if (-not $seen[$_.ProcessId]) { $seen[$_.ProcessId] = 1; $v = if ($_.Name -ne 'rclone.exe') { if ($_.CommandLine -like '*30130*') { 'PANEL C' } else { return } } elseif ($_.CommandLine -match ' (cat|rcat|lsjson|copyto|copy|deletefile|rcd|about) ') { $Matches[1] } else { 'other' }
      "$($_.CreationDate.ToString('HH:mm:ss')) $($_.ProcessId) $v" } }
  Start-Sleep -Milliseconds 700 }
