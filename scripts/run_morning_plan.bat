@echo off
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
"C:\Users\Axzo\AppData\Local\Programs\Python\Python313\python.exe" main.py --morning-plan >> logs\scheduled_morning_plan.log 2>&1
endlocal