@echo off
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
"C:\Users\Axzo\AppData\Local\Programs\Python\Python313\python.exe" main.py --market-review >> logs\scheduled_market_review.log 2>&1
endlocal