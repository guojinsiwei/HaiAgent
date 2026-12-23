$ErrorActionPreference = 'Stop'
$records = Get-Content -Raw -Encoding utf8 (Join-Path $PSScriptRoot 'collect.py') | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=12 -J jumpServer surf3-new "cd /mnt/data3/surf3/swev-delta-r51-20261215 && venv/bin/python -B -"
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
$records | Set-Content -Encoding utf8 (Join-Path $PSScriptRoot 'observations.json')
