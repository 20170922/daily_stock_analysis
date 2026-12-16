# Register morning plan task: runs at 09:25 when screen locked (S4U, background session).
$ErrorActionPreference = 'Stop'
$xmlPath = Join-Path $PSScriptRoot 'DSA-MorningPlan-0925-WD.xml'
$taskName = 'DSA-MorningPlan-0925-WD'

try {
    Register-ScheduledTask -TaskName $taskName -Xml (Get-Content -Raw -Path $xmlPath) -Force | Out-Null
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest
    Set-ScheduledTask -TaskName $taskName -Principal $principal | Out-Null
} catch {
    Write-Warning "S4U registration failed ($($_.Exception.Message)); falling back to XML-only (interactive logon)."
    schtasks.exe /Create /TN $taskName /XML $xmlPath /F | Out-Null
}

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -WakeToRun `
    -MultipleInstances Queue `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Set-ScheduledTask -TaskName $taskName -Settings $settings | Out-Null

Get-ScheduledTask -TaskName $taskName | Select-Object TaskName, State
Get-ScheduledTask -TaskName $taskName | Select-Object -ExpandProperty Principal |
    Format-List UserId, LogonType, RunLevel
Write-Host 'OK' -ForegroundColor Green