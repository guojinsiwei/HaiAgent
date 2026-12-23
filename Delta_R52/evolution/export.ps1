$ErrorActionPreference="Stop"
$obs=(Get-Content -Raw Delta_R52/src/route-observation.mjs).Replace("'./policy.mjs'","'./frozen_delta/policy.mjs'")
($obs + "`n" + (Get-Content -Raw Delta_R52/evolution/export.mjs)) | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=12 -J jumpServer surf3-new "cd /mnt/data3/surf3/swev-delta-r5-20261215 && assets/node/bin/node --input-type=module" | Set-Content -Encoding utf8 Delta_R52/records/windows.jsonl
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
(Get-Content Delta_R52/records/windows.jsonl).Count

