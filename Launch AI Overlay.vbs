' Launches the overlay HIDDEN (no console window). Portable: looks for files next to itself.
' Order: built exe -> pyw (Python launcher) -> pythonw from PATH.
Option Explicit
Dim sh, fso, dir, exe, script
Set sh  = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir

exe    = dir & "\dist\AI Overlay.exe"
script = dir & "\ai_overlay.py"

On Error Resume Next
If fso.FileExists(exe) Then
    sh.Run """" & exe & """", 0, False
Else
    sh.Run "pyw """ & script & """", 0, False          ' py launcher (windowless)
    If Err.Number <> 0 Then
        Err.Clear
        sh.Run "pythonw """ & script & """", 0, False  ' pythonw from PATH
    End If
End If
