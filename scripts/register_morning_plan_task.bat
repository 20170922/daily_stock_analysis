@echo off
REM Re-register DSA-MorningPlan-0925-WD. For lock-screen / logged-off runs, right-click and Run as administrator.
setlocal
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0register_dsa_scheduled_tasks.ps1" -Target Morning
endlocal