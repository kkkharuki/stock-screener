Attribute VB_Name = "MergeWorkbooks"
'==============================================================
' フォルダ内のExcelファイルを1枚のシートにまとめるマクロ（デモ）
'
' ・フォルダを選ぶだけで、中の .xlsx / .xlsm / .xls の1枚目のシートを結合
' ・見出しは最初のファイルのものを1回だけ使う
' ・左端に「元ファイル名」の列を追加（どこから来たデータか分かる）
' ・見出しの並びが違うファイルは結合せず、最後に一覧で知らせる
'==============================================================
Option Explicit

Private Const OUTPUT_SHEET As String = "結合結果"

Public Sub MergeFolder()
    Dim folderPath As String
    folderPath = PickFolder()
    If folderPath = "" Then Exit Sub

    Dim outWs As Worksheet
    Set outWs = PrepareOutputSheet()

    Dim prevScreen As Boolean, prevCalc As XlCalculation
    prevScreen = Application.ScreenUpdating
    prevCalc = Application.Calculation
    Application.ScreenUpdating = False
    Application.Calculation = xlCalculationManual
    On Error GoTo Cleanup

    Dim fileName As String, nextRow As Long, merged As Long
    Dim header As Variant, skipped As String
    Dim wb As Workbook, src As Worksheet, data As Variant
    Dim rowCount As Long, colCount As Long
    nextRow = 2
    fileName = Dir(folderPath & "*.xls*")

    Do While fileName <> ""
        If Left$(fileName, 2) <> "~$" And fileName <> ThisWorkbook.Name Then
            Set wb = Workbooks.Open(folderPath & fileName, ReadOnly:=True, UpdateLinks:=False)
            Set src = wb.Worksheets(1)
            data = src.UsedRange.Value

            If IsArray(data) Then
                If IsEmpty(header) Then
                    header = RowOf(data, 1)
                    outWs.Cells(1, 1).Value = "元ファイル名"
                    outWs.Cells(1, 2).Resize(1, UBound(header) + 1).Value = header
                    outWs.Rows(1).Font.Bold = True
                End If

                If SameHeader(header, RowOf(data, 1)) Then
                    rowCount = UBound(data, 1) - 1
                    colCount = UBound(data, 2)
                    If rowCount > 0 Then
                        outWs.Cells(nextRow, 1).Resize(rowCount, 1).Value = fileName
                        outWs.Cells(nextRow, 2).Resize(rowCount, colCount).Value = BodyOf(data)
                        nextRow = nextRow + rowCount
                    End If
                    merged = merged + 1
                Else
                    skipped = skipped & vbLf & "・" & fileName
                End If
            End If
            wb.Close SaveChanges:=False
            Set wb = Nothing
        End If
        fileName = Dir()
    Loop

    outWs.Columns.AutoFit
    If outWs.AutoFilterMode Then outWs.AutoFilterMode = False
    If nextRow > 2 Then outWs.Range("A1").CurrentRegion.AutoFilter

    Dim msg As String
    msg = merged & " ファイル・" & (nextRow - 2) & " 行を結合しました。"
    If skipped <> "" Then msg = msg & vbLf & vbLf & "見出しが違うため結合しなかったファイル:" & skipped
    MsgBox msg, vbInformation

Cleanup:
    Dim errNo As Long, errMsg As String
    errNo = Err.Number: errMsg = Err.Description
    On Error Resume Next
    If Not wb Is Nothing Then wb.Close SaveChanges:=False   ' エラーで途中終了しても開いたファイルを閉じる
    Application.ScreenUpdating = prevScreen
    Application.Calculation = prevCalc
    If errNo <> 0 Then
        MsgBox "エラーが起きました: " & errMsg & vbLf & "（処理中のファイル: " & fileName & "）", vbExclamation
    End If
End Sub

' ---- フォルダ選択ダイアログ。キャンセルなら "" ----
Private Function PickFolder() As String
    With Application.FileDialog(msoFileDialogFolderPicker)
        .Title = "結合するExcelファイルが入ったフォルダを選んでください"
        If .Show = -1 Then
            PickFolder = .SelectedItems(1)
            If Right$(PickFolder, 1) <> Application.PathSeparator Then
                PickFolder = PickFolder & Application.PathSeparator
            End If
        End If
    End With
End Function

' ---- 結果シートを用意（あれば中身を消す） ----
Private Function PrepareOutputSheet() As Worksheet
    Dim ws As Worksheet
    On Error Resume Next
    Set ws = ThisWorkbook.Worksheets(OUTPUT_SHEET)
    On Error GoTo 0
    If ws Is Nothing Then
        Set ws = ThisWorkbook.Worksheets.Add(After:=ThisWorkbook.Worksheets(ThisWorkbook.Worksheets.Count))
        ws.Name = OUTPUT_SHEET
    Else
        ws.Cells.Clear
    End If
    Set PrepareOutputSheet = ws
End Function

' ---- 2次元配列の r 行目を 0 始まりの1次元配列で返す（見出しの前後空白は削る） ----
Private Function RowOf(data As Variant, r As Long) As Variant
    Dim c As Long, out() As Variant
    ReDim out(0 To UBound(data, 2) - 1)
    For c = 1 To UBound(data, 2)
        out(c - 1) = Trim$(CStr(data(r, c)))
    Next c
    RowOf = out
End Function

' ---- 見出しを除いた本体（2行目以降） ----
Private Function BodyOf(data As Variant) As Variant
    Dim r As Long, c As Long, out() As Variant
    ReDim out(1 To UBound(data, 1) - 1, 1 To UBound(data, 2))
    For r = 2 To UBound(data, 1)
        For c = 1 To UBound(data, 2)
            out(r - 1, c) = data(r, c)
        Next c
    Next r
    BodyOf = out
End Function

Private Function SameHeader(a As Variant, b As Variant) As Boolean
    Dim i As Long
    If UBound(a) <> UBound(b) Then Exit Function
    For i = 0 To UBound(a)
        If a(i) <> b(i) Then Exit Function
    Next i
    SameHeader = True
End Function
