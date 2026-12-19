Option Explicit

Dim wsh, fso, csvDir, latestFile, targetFile, folder, file, newestDate
Set wsh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

csvDir     = wsh.ExpandEnvironmentStrings("%USERPROFILE%") & "\Documents\PriceToCSV\"
latestFile = csvDir & "prices_" & Year(Date) & Right("0" & Month(Date), 2) & Right("0" & Day(Date), 2) & ".csv"

' ── If today's file is missing, offer the newest prices_*.csv ──
If Not fso.FileExists(latestFile) Then
	targetFile = ""
	newestDate = Empty
	If fso.FolderExists(csvDir) Then
		Set folder = fso.GetFolder(csvDir)
		For Each file In folder.Files
			If LCase(Left(file.Name, 7)) = "prices_" And LCase(fso.GetExtensionName(file.Name)) = "csv" Then
				If IsEmpty(newestDate) Then
					newestDate = file.DateLastModified
					targetFile = file.Path
				ElseIf file.DateLastModified > newestDate Then
					newestDate = file.DateLastModified
					targetFile = file.Path
				End If
			End If
		Next
	End If

	If targetFile = "" Then
		MsgBox "No price files found in:" & vbCrLf & csvDir & vbCrLf & vbCrLf & _
		       "Run PriceToCSV --run first.", vbExclamation + vbSystemModal, "Quicken Update"
		WScript.Quit 1
	End If

	If MsgBox("Today's prices file not found:" & vbCrLf & latestFile & vbCrLf & vbCrLf & _
	          "Import the newest available file instead?" & vbCrLf & _
	          fso.GetFileName(targetFile), _
	          vbYesNo + vbQuestion + vbSystemModal, "Quicken Update") <> vbYes Then
		WScript.Quit 1
	End If
	latestFile = targetFile
End If

' ── Helper: activate window with retries ─────────────────────
Function ActivateWindow(title, retries)
	Dim i
	For i = 1 To retries
		If wsh.AppActivate(title) Then
			WScript.Sleep 300
			ActivateWindow = True
			Exit Function
		End If
		WScript.Sleep 500
	Next
	MsgBox "Could not activate: " & title & vbCrLf & "Aborting.", vbCritical + vbSystemModal, "Quicken Update"
	WScript.Quit 1
End Function

' ── Helper: SendKeys with built-in delay ─────────────────────
Sub Send(keys, delay)
	wsh.SendKeys keys
	WScript.Sleep delay
End Sub

' ── Helper: escape SendKeys metacharacters ───────────────────
Function EscapeSendKeys(text)
	Dim i, ch, out
	out = ""
	For i = 1 To Len(text)
		ch = Mid(text, i, 1)
		If InStr("{}+^%~()[]", ch) > 0 Then
			out = out & "{" & ch & "}"
		Else
			out = out & ch
		End If
	Next
	EscapeSendKeys = out
End Function

' ── Navigate to Portfolio so Import Prices is available ──────
ActivateWindow "Quicken", 8
Send "{ESC}{ESC}{ESC}", 400       ' Clear any open menus or half-typed entries
Send "^u", 2000              ' Ctrl+U = Investing -> Portfolio

' ── Step 1: Import security prices ───────────────────────────
ActivateWindow "Quicken", 8
Send "%f", 400               ' File menu
Send "i", 400                ' Import submenu
Send "i", 800                ' Import Security Prices
ActivateWindow "Import Price", 12
Send EscapeSendKeys(latestFile), 800
Send "{TAB}{TAB}", 300
Send " ", 500
ActivateWindow "Quicken", 10
Send "{ENTER}", 800

' ── Step 2: Update currency rates via One Step Update ────────
ActivateWindow "Quicken", 8
Send "^1", 1500              ' Ctrl+1 = One Step Update
ActivateWindow "One Step Update", 12
Send "%u", 3000              ' Alt+U = Update Now
ActivateWindow "Summary", 25
Send "{ENTER}", 300          ' Close Summary

MsgBox "Done: prices and currency rates updated.", vbInformation + vbSystemModal, "Quicken Update"