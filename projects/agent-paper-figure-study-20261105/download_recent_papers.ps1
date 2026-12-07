$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$paperDir = Join-Path $root '01_论文PDF'
New-Item -ItemType Directory -Force -Path $paperDir | Out-Null

$papers = @(
    @{ File = '12_EvoMAC_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/39af4f2f9399122a14ccf95e2d2e7122-Paper-Conference.pdf' },
    @{ File = '13_AFlow_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/5492ecbce4439401798dcd2c90be94cd-Paper-Conference.pdf' },
    @{ File = '14_WebRL_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/c66e1fcc9691aae706250638f36f681b-Paper-Conference.pdf' },
    @{ File = '15_MultiagentFinetuning_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/1d50221b03ced7152d8750c9d1e66cba-Paper-Conference.pdf' },
    @{ File = '16_AgentPrune_ICLR2025.pdf'; Url = 'https://proceedings.iclr.cc/paper_files/paper/2025/file/bbc461518c59a2a8d64e70e2c38c4a0e-Paper-Conference.pdf' },
    @{ File = '17_EvolvingOrchestration_NeurIPS2025.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2025/file/f1320d2e2842169c6fc89dcbd80e94d0-Paper-Conference.pdf' },
    @{ File = '18_AgentNet_NeurIPS2025.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2025/file/9a379c1b05793d1c42dc832269834515-Paper-Conference.pdf' },
    @{ File = '19_MetaFlowLLM_NeurIPS2025.pdf'; Url = 'https://proceedings.neurips.cc/paper_files/paper/2025/file/5c882988ce5fac487974ee4f415b96a9-Paper-Conference.pdf' },
    @{ File = '20_EvoMAS_ICML2026.pdf'; Url = 'https://raw.githubusercontent.com/mlresearch/v306/main/assets/hu26bg/hu26bg.pdf' },
    @{ File = '21_EvolveR_ICML2026.pdf'; Url = 'https://raw.githubusercontent.com/mlresearch/v306/main/assets/wu26bf/wu26bf.pdf' },
    @{ File = '22_Mem2Evolve_ACL2026.pdf'; Url = 'https://aclanthology.org/2026.acl-long.952.pdf' },
    @{ File = '23_EvolvingAgents_ACL2026.pdf'; Url = 'https://aclanthology.org/2026.acl-long.754.pdf' }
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
