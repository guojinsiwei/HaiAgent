$ErrorActionPreference = 'Stop'
$collector = Get-Content -Raw -Encoding utf8 (Join-Path $PSScriptRoot 'collect.py')
$retry = Get-Content -Raw -Encoding utf8 (Join-Path $PSScriptRoot 'retry_extract.py')
$source = "__name__ = 'collect_retry'`n" + $collector + "`n" + $retry
$records = $source | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=12 -J jumpServer surf3-new "cd /mnt/data3/surf3/swev-delta-r51-20261215 && venv/bin/python -B -"
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
$records | Set-Content -Encoding utf8 (Join-Path $PSScriptRoot 'retry_observation.json')
