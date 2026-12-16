' Run run_daily_market_review.bat without showing a console window (for Task Scheduler).
Option Explicit

Dim fso, scriptDir, repoRoot, batPath, shell
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
repoRoot = fso.GetParentFolderName(scriptDir)
batPath = scriptDir & "\run_daily_market_review.bat"

Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = repoRoot
' WindowStyle 0 = hidden; True = wait until market review finishes.
shell.Run """" & batPath & """", 0, True