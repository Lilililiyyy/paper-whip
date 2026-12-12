Option Explicit

Dim files, shell, project, python, config, command
Set files = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
project = files.GetParentFolderName(files.GetParentFolderName(WScript.ScriptFullName))
python = files.BuildPath(project, ".venv\Scripts\pythonw.exe")
config = files.BuildPath(project, "config.yaml")
If WScript.Arguments.Count > 0 Then config = files.GetAbsolutePathName(WScript.Arguments(0))

If Not files.FileExists(python) Then
    WScript.Echo "Run scripts\setup.ps1 before starting Paper Whip."
    WScript.Quit 1
End If

shell.CurrentDirectory = project
shell.Environment("PROCESS")("PYTHONUTF8") = "1"
command = Quoted(python) & " -m paper_whip --config " & Quoted(config) & " desktop --start-activitywatch"
shell.Run command, 0, False

Function Quoted(value)
    Quoted = Chr(34) & value & Chr(34)
End Function
