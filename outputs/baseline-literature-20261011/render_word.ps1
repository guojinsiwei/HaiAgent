param([string]$InputDocx, [string]$OutputPdf)
$ErrorActionPreference = 'Stop'
$taskWord = $null
$taskOpenDoc = $null
try {
    $taskWord = New-Object -ComObject Word.Application
    $taskWord.Visible = $false
    $taskWord.DisplayAlerts = 0
    $taskWord.AutomationSecurity = 3
    $taskOpenDoc = $taskWord.Documents.Open($InputDocx, $false, $true, $false)
    $taskOpenDoc.Repaginate()
    $taskOpenDoc.ExportAsFixedFormat($OutputPdf,17)
    Write-Output $OutputPdf
} finally {
    if ($null -ne $taskOpenDoc) {
        $taskOpenDoc.Close(0)
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($taskOpenDoc)
    }
    if ($null -ne $taskWord) {
        $taskWord.Quit(0)
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($taskWord)
    }
}
