$ErrorActionPreference = 'Stop'
$base = $PSScriptRoot
$desktop = 'C:/Users/54177/Desktop'
$groups = [ordered]@{
    overview = @{ folder = 'SAGE总览图-02手写版'; names = @('SAGE总览图.drawio','SAGE总览图.svg','SAGE总览图-高清.png') }
    case = @{ folder = '图三-06桉叶绿'; names = @('图三-06桉叶绿.drawio','图三-06桉叶绿.svg','图三-06桉叶绿.pdf','图三-06桉叶绿.png') }
}
$items = foreach ($key in $groups.Keys) {
    $g = $groups[$key]
    $dir = (Resolve-Path -LiteralPath (Join-Path $desktop $g.folder)).Path
    if ((Get-Item -LiteralPath $dir).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected linked folder: $dir" }
    foreach ($name in $g.names) {
        $dst = Join-Path $dir $name
        $src = Join-Path (Join-Path $base $key) $name
        $old = Join-Path (Join-Path (Join-Path $base 'originals') $key) $name
        $srcHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $src).Hash
        $oldHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $old).Hash
        $dstHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dst).Hash
        if ($srcHash -eq $oldHash) { throw "Figure has no changes: $src" }
        if ($dstHash -ne $oldHash -and $dstHash -ne $srcHash) { throw "Desktop file changed since edit began: $dst" }
        if ((Get-Item -LiteralPath $dst).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected linked file: $dst" }
        [pscustomobject]@{ Src=$src; Dst=$dst; Old=$old; Before=$oldHash; After=$srcHash; Skip=($dstHash -eq $srcHash) }
    }
}
$published = [Collections.Generic.List[object]]::new()
try {
    foreach ($i in $items) {
        if ($i.Skip) { continue }
        if ((Get-FileHash -LiteralPath $i.Dst).Hash -ne $i.Before) { throw "Concurrent edit: $($i.Dst)" }
        $published.Add($i)
        Copy-Item -LiteralPath $i.Src -Destination $i.Dst -Force
        if ((Get-FileHash -LiteralPath $i.Dst).Hash -ne $i.After) { throw "Hash mismatch: $($i.Dst)" }
    }
} catch {
    $originalError = $_
    foreach ($i in $published) {
        if ((Get-FileHash -LiteralPath $i.Dst).Hash -eq $i.After) {
            Copy-Item -LiteralPath $i.Old -Destination $i.Dst -Force
        }
    }
    throw $originalError
}
foreach ($i in $items) { Get-FileHash -Algorithm SHA256 -LiteralPath $i.Dst | Select-Object Hash,Path }
