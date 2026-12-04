# Plays an alarm sound twice through the speakers so the person notices the agent needs them.
# Usage: powershell -NoProfile -File scripts/alert_user.ps1
$wav = "$env:WINDIR\Media\Alarm01.wav"
if (-not (Test-Path $wav)) { $wav = "$env:WINDIR\Media\Windows Notify System Generic.wav" }
$p = New-Object System.Media.SoundPlayer $wav
1..2 | ForEach-Object { $p.PlaySync() }
