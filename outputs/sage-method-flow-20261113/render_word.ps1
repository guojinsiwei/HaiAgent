$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$wordApp = $null
$wordDoc = $null
$saveChanges = 0
try {
    $wordApp = New-Object -ComObject Word.Application
    $wordApp.Visible = $false
    $wordApp.DisplayAlerts = 0
    $wordApp.AutomationSecurity = 3
    $inputPath = Join-Path $taskRoot 'SAGE中文方法论叙述优化版.docx'
    $pdfPath = Join-Path $taskRoot 'qa-render.pdf'
    $confirmConversions = $false
    $readOnly = $true
    $addRecent = $false
    $wordDoc = $wordApp.Documents.Open($inputPath, $false, $true, $false)
    $wordDoc.Repaginate()
    $wordDoc.ExportAsFixedFormat($pdfPath, 17)
    Write-Output ('Pages: ' + $wordDoc.ComputeStatistics(2))
    $wordDoc.Close([ref]$saveChanges)
    $wordDoc = $null
    Write-Output $pdfPath
} finally {
    if ($null -ne $wordDoc) { $wordDoc.Close([ref]$saveChanges) }
    if ($null -ne $wordApp) { $wordApp.Quit([ref]$saveChanges); [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) }
}
