@echo off
REM Register 09:25 morning plan + 17:00 market review (lock-screen / wake / missed-start).
REM Right-click -> Run as administrator if S4U registration fails.
setlocal
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0register_dsa_scheduled_tasks.ps1" -Target All
endlocal