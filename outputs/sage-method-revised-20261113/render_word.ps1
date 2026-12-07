$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$wordApp = $null
$wordDoc = $null
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $wordApp.AutomationSecurity = 3
    $inputPath = Join-Path $taskRoot 'SAGE中文方法论修订稿.docx'
    $pdfPath = Join-Path $taskRoot 'qa-render.pdf'
    $wordDoc = $wordApp.Documents.Open($inputPath, $false, $true, $false)
    $wordDoc.Repaginate()
    $wordDoc.ExportAsFixedFormat($pdfPath, 17)
    Write-Output ('Pages: ' + $wordDoc.ComputeStatistics(2))
    $wordDoc.Close(0)
    $wordDoc = $null
    Write-Output $pdfPath
} finally {
    if ($null -ne $wordDoc) { $wordDoc.Close(0) }
    if ($null -ne $wordApp) { $wordApp.Quit(0); [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) }
}
