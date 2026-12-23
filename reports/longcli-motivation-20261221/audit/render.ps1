$ErrorActionPreference = "Stop"
$path = (Get-Item -LiteralPath $args[0]).FullName
$dir = (Get-Item -LiteralPath $args[1]).FullName
$target = Join-Path $dir "print.pdf"
$wd = $null
$doc = $null
try {
    $wd = New-Object -ComObject Word.Application
    $wd.Visible = $false
    $wd.DisplayAlerts = 0
    $wd.AutomationSecurity = 3
    $doc = $wd.Documents.Open($path,$false,$true,$false)
    $doc.Repaginate()
    $n = $doc.ComputeStatistics(2)
    Write-Output "Word pages $n"
    $doc.ExportAsFixedFormat($target,17)
} finally {
    if ($null -ne $doc) { $doc.Close(0); [void][Runtime.Interopservices.Marshal]::ReleaseComObject($doc) }
    if ($null -ne $wd) { $wd.Quit(0); [void][Runtime.Interopservices.Marshal]::ReleaseComObject($wd) }
}
& 'C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1218-836-0_26.1218.836.0_x64__3k8sg7r9htsxt/dependencies/native/poppler/Library/bin/pdftoppm.exe' -r 122 -png $target (Join-Path $dir "page")
if ($LASTEXITCODE -ne 0) {throw "Preview failed"}
