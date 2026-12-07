$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$paperDir = Join-Path $root '01_论文PDF'
New-Item -ItemType Directory -Force -Path $paperDir | Out-Null

$papers = @(
    @{ File = '01_MetaGPT_ICLR2024.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2024/file/6507b115562bb0a305f1958ccc87355a-Paper-Conference.pdf' },
    @{ File = '02_AgentVerse_ICLR2024.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2024/file/578e65cdee35d00c708d4c64bce32971-Paper-Conference.pdf' },
    @{ File = '03_ChatDev_ACL2024.pdf'; Url = 'https://aclanthology.org/2024.acl-long.810.pdf' },
    @{ File = '04_GPTSwarm_ICML2024.pdf'; Url = 'https://raw.githubusercontent.com/mlresearch/v235/main/assets/zhuge24a/zhuge24a.pdf' },
    @{ File = '05_MultiAgentDebate_ICML2024.pdf'; Url = 'https://raw.githubusercontent.com/mlresearch/v235/main/assets/smit24a/smit24a.pdf' },
    @{ File = '06_Reflexion_NeurIPS2023.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2023/file/1b44b878bb782e6954cd888628510e90-Paper-Conference.pdf' },
    @{ File = '07_SelfRefine_NeurIPS2023.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2023/file/91edff07232fb1b55a505a9e9f6c0ff3-Paper-Conference.pdf' },
    @{ File = '08_RISE_NeurIPS2024.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2024/file/639d992f819c2b40387d4d5170b8ffd7-Paper-Conference.pdf' },
    @{ File = '09_ADAS_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/36b7acf6f6010652b3f2a433774a66fe-Paper-Conference.pdf' },
    @{ File = '10_AgentSquare_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/0ae94013da7cd459402fd77874e09ee3-Paper-Conference.pdf' },
    @{ File = '11_GodelAgent_ACL2025.pdf'; Url = 'https://aclanthology.org/2025.acl-long.1354.pdf' }
)

foreach ($paper in $papers) {
    $target = Join-Path $paperDir $paper.File
    Invoke-WebRequest -Uri $paper.Url -OutFile $target -UseBasicParsing
    if ((Get-Item -LiteralPath $target).Length -lt 10000) {
        throw "Downloaded file is unexpectedly small: $target"
    }
}

Get-ChildItem -LiteralPath $paperDir -Filter '*.pdf' |
    Sort-Object Name |
    Select-Object Name, Length, @{Name='SHA256';Expression={(Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash}} |
    ConvertTo-Json -Depth 3 |
    Set-Content -LiteralPath (Join-Path $root '下载校验.json') -Encoding UTF8
