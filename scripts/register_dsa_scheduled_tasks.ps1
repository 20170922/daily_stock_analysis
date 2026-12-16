# Register DSA weekday tasks (morning plan 09:25 + market review 17:00) for lock-screen / background run.
param(
    [ValidateSet('All', 'Morning', 'MarketReview')]
    [string]$Target = 'All'
)

$ErrorActionPreference = 'Stop'

function Register-DsaTask {
    param(
        [string]$TaskName,
        [string]$XmlFileName,
        [int]$ExecutionHours = 2
    )
    $xmlPath = Join-Path $PSScriptRoot $XmlFileName
    if (-not (Test-Path $xmlPath)) {
        throw "Missing task XML: $xmlPath"
    }

    try {
        Register-ScheduledTask -TaskName $TaskName -Xml (Get-Content -Raw -Path $xmlPath) -Force | Out-Null
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest
        Set-ScheduledTask -TaskName $TaskName -Principal $principal | Out-Null
        Write-Host "[$TaskName] principal=S4U" -ForegroundColor Cyan
    } catch {
        Write-Warning "[$TaskName] S4U failed ($($_.Exception.Message)); XML-only fallback."
        schtasks.exe /Create /TN $TaskName /XML $xmlPath /F | Out-Null
        Write-Host "[$TaskName] principal=Interactive (fallback)" -ForegroundColor Yellow
    }

    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -WakeToRun `
        -MultipleInstances Queue `
        -ExecutionTimeLimit (New-TimeSpan -Hours $ExecutionHours)
    Set-ScheduledTask -TaskName $TaskName -Settings $settings | Out-Null

    $principal = (Get-ScheduledTask -TaskName $TaskName).Principal
    Write-Host "[$TaskName] UserId=$($principal.UserId) LogonType=$($principal.LogonType) RunLevel=$($principal.RunLevel)"
}

$tasks = @()
if ($Target -in @('All', 'Morning')) {
    $tasks += @{ Name = 'DSA-MorningPlan-0925-WD'; Xml = 'DSA-MorningPlan-0925-WD.xml'; Hours = 2 }
}
if ($Target -in @('All', 'MarketReview')) {
    $tasks += @{ Name = 'DSA-MarketReview-1600-WD'; Xml = 'DSA-MarketReview-1700-WD.xml'; Hours = 3 }
}

foreach ($t in $tasks) {
    Register-DsaTask -TaskName $t.Name -XmlFileName $t.Xml -ExecutionHours $t.Hours
}

Write-Host 'Done. If S4U failed, run this script as Administrator or set tasks to' `
    '"Run whether user is logged on or not" in Task Scheduler (taskschd.msc).' -ForegroundColor Green