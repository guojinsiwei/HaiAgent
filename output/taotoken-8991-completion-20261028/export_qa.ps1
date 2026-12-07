$ErrorActionPreference='Stop'
$qaFolder='C:\Users\54177\Documents\ChatGPT\mcts\output\taotoken-8991-completion-20261028'
$qaDocPath=Join-Path $qaFolder 'TaoToken两个账号支付截图.docx'
$qaPdfPath=Join-Path $qaFolder 'TaoToken两个账号支付截图.pdf'
$qaWps=New-Object -ComObject KWPS.Application
$qaDoc=$qaWps.Documents.Open($qaDocPath,$false,$true)
try {$qaDoc.ExportAsFixedFormat($qaPdfPath,17); Write-Output 'QA PDF exported'} finally {$qaDoc.Close(0)}


