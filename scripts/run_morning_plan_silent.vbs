' Run run_morning_plan.bat without showing a console window (for Task Scheduler).
Option Explicit

Dim fso, scriptDir, repoRoot, batPath, shell
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
repoRoot = fso.GetParentFolderName(scriptDir)
batPath = scriptDir & "\run_morning_plan.bat"

Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = repoRoot
shell.Run """" & batPath & """", 0, True