<#
.SYNOPSIS
    FinOps Guard tek komutluk kurulum betiği (Windows PowerShell 5.1+).

.DESCRIPTION
    Hedef Terraform + AWS GitHub deposuna FinOps Guard maliyet ve güvenlik
    korumalarını tek komutla ekler:
      1) Seçilen profile göre finops-guard.yml oluşturur (solo | startup | enterprise)
      2) .github/workflows/finops-guard.yml çağırıcı iş akışını üretir
      3) İsteğe bağlı olarak (-ShowOidcIds) GitHub sayısal owner/repo kimliklerini getirir
      4) İsteğe bağlı olarak (-SetupGitHub) GitHub Variable ve Secret'larını güvenli biçimde tanımlar

.EXAMPLE
    .\scripts\bootstrap.ps1 -TargetDir C:\dev\deneme-repo -Profile solo -TerraformDir terraform/envs/dev

.EXAMPLE
    .\scripts\bootstrap.ps1 -TargetDir C:\dev\deneme-repo -Profile startup -DryRun

.EXAMPLE
    .\scripts\bootstrap.ps1 -TargetDir C:\dev\deneme-repo -Profile solo -ShowOidcIds -SetupGitHub
#>

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$TargetDir = ".",

    [ValidateSet("solo", "startup", "enterprise")]
    [string]$Profile = "solo",

    [string]$TerraformDir = "terraform/envs/dev",

    [string]$CheckovDir = "terraform",

    [string]$AwsRegion = "eu-central-1",

    [string]$GuardRepo = "EmirSlhSnbl/cost-aware-cicd-aws",

    [string]$GuardRef = "main",

    [switch]$EnableAdvisor,

    [switch]$ShowOidcIds,

    [switch]$SetupGitHub,

    [switch]$DryRun,

    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Info([string]$Msg) { Write-Host "[INFO] $Msg" -ForegroundColor Cyan }
function Write-Ok([string]$Msg)   { Write-Host "[OK]   $Msg" -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host "[UYARI] $Msg" -ForegroundColor Yellow }

function Write-Utf8NoBom([string]$Path, [string]$Text) {
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $normalized = $Text -replace "`r`n", "`n"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $normalized, $utf8NoBom)
}

function Resolve-Target([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Hedef klasör bulunamadı: $Path"
    }
    return (Resolve-Path -LiteralPath $Path).Path
}

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Gerekli komut bulunamadı: '$Name'. Lütfen kurup PATH'e ekleyin."
    }
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$templatesDir = Join-Path $repoRoot "templates"
$presetFile = Join-Path $templatesDir ("finops-guard.{0}.yml" -f $Profile)
$callerTemplate = Join-Path $templatesDir "caller-pr.yml"

if (-not (Test-Path -LiteralPath $presetFile)) {
    throw "Profil şablonu bulunamadı: $presetFile"
}
if (-not (Test-Path -LiteralPath $callerTemplate)) {
    throw "Çağırıcı iş akışı şablonu bulunamadı: $callerTemplate"
}

$target = Resolve-Target $TargetDir
$destConfig = Join-Path $target "finops-guard.yml"
$destWorkflow = Join-Path $target ".github\workflows\finops-guard.yml"

Write-Info "FinOps Guard kurulumu başlatılıyor..."
Write-Host "  Hedef depo    : $target"
Write-Host "  Profil        : $Profile"
Write-Host "  Terraform     : $TerraformDir"
Write-Host "  Checkov dizin : $CheckovDir"
Write-Host "  AWS bölgesi   : $AwsRegion"
Write-Host "  Guard kaynağı : $GuardRepo@$GuardRef"
if ($DryRun) {
    Write-Warn "DRY-RUN modu etkin: hiçbir dosya yazılmayacak veya GitHub ayarı değiştirilmeyecek."
}

# 1. finops-guard.yml oluştur
$presetContent = Get-Content -LiteralPath $presetFile -Raw -Encoding UTF8
if ((Test-Path -LiteralPath $destConfig) -and -not $Force) {
    Write-Warn "Zaten var, atlandı (üzerine yazmak için -Force kullanın): $destConfig"
} elseif ($DryRun) {
    Write-Info "[DRY-RUN] Yazılacak: $destConfig (profil: $Profile)"
} else {
    Write-Utf8NoBom -Path $destConfig -Text $presetContent
    Write-Ok "Oluşturuldu: $destConfig"
}

# 2. .github/workflows/finops-guard.yml üret
$advisorVal = if ($EnableAdvisor) { "true" } else { "false" }
$workflowContent = (Get-Content -LiteralPath $callerTemplate -Raw -Encoding UTF8) `
    -replace "__GUARD_REPO__", $GuardRepo `
    -replace "__GUARD_REF__", $GuardRef `
    -replace "__TERRAFORM_DIR__", $TerraformDir `
    -replace "__CHECKOV_DIR__", $CheckovDir `
    -replace "__AWS_REGION__", $AwsRegion `
    -replace "__ENABLE_ADVISOR__", $advisorVal

if ((Test-Path -LiteralPath $destWorkflow) -and -not $Force) {
    Write-Warn "Zaten var, atlandı (üzerine yazmak için -Force kullanın): $destWorkflow"
} elseif ($DryRun) {
    Write-Info "[DRY-RUN] Yazılacak: $destWorkflow"
} else {
    Write-Utf8NoBom -Path $destWorkflow -Text $workflowContent
    Write-Ok "Oluşturuldu: $destWorkflow"
}

# 3. İsteğe bağlı: GitHub OIDC sayısal ID'lerini getir
if ($ShowOidcIds) {
    Require-Command "gh"
    Write-Info "GitHub OIDC sayısal kimlikleri sorgulanıyor..."
    Push-Location $target
    try {
        $repoJson = gh repo view --json owner,name 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "gh repo view başarısız: $repoJson"
        }
        $parsed = $repoJson | ConvertFrom-Json
        $ownerLogin = $parsed.owner.login
        $repoName = $parsed.name
        $apiData = gh api "repos/$ownerLogin/$repoName" | ConvertFrom-Json
        Write-Host ""
        Write-Ok "terraform/bootstrap/terraform.tfvars için hazır OIDC değerleri:"
        Write-Host ('  github_owner    = "{0}"' -f $apiData.owner.login)
        Write-Host ('  github_owner_id = "{0}"' -f $apiData.owner.id)
        Write-Host ('  github_repo     = "{0}"' -f $apiData.name)
        Write-Host ('  github_repo_id  = "{0}"' -f $apiData.id)
        Write-Host ""
    } finally {
        Pop-Location
    }
}

# 4. İsteğe bağlı: GitHub Variable ve Secret kurulumu (sırlar asla ekrana yazılmaz)
if ($SetupGitHub) {
    Require-Command "gh"
    if ($DryRun) {
        Write-Info "[DRY-RUN] gh variable set AWS_PLAN_ROLE_ARN"
        Write-Info "[DRY-RUN] gh secret set INFRACOST_API_KEY"
        if ($EnableAdvisor) {
            Write-Info "[DRY-RUN] gh secret set ANTHROPIC_API_KEY"
        }
    } else {
        Push-Location $target
        try {
            $planArn = Read-Host "AWS_PLAN_ROLE_ARN (Repository Variable - boş bırakılırsa atlanır)"
            if (-not [string]::IsNullOrWhiteSpace($planArn)) {
                gh variable set AWS_PLAN_ROLE_ARN --body $planArn.Trim()
                if ($LASTEXITCODE -ne 0) { throw "AWS_PLAN_ROLE_ARN ayarlanamadı." }
                Write-Ok "Variable ayarlandı: AWS_PLAN_ROLE_ARN"
            }

            $secInfracost = Read-Host "INFRACOST_API_KEY (Repository Secret - boş bırakılırsa atlanır)" -AsSecureString
            $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secInfracost)
            try {
                $plainInfracost = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
            } finally {
                [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
            }
            if (-not [string]::IsNullOrWhiteSpace($plainInfracost)) {
                $plainInfracost.Trim() | gh secret set INFRACOST_API_KEY
                if ($LASTEXITCODE -ne 0) { throw "INFRACOST_API_KEY ayarlanamadı." }
                Write-Ok "Secret ayarlandı: INFRACOST_API_KEY"
            }
            $plainInfracost = $null

            if ($EnableAdvisor) {
                $secAnthropic = Read-Host "ANTHROPIC_API_KEY (İsteğe bağlı AI Danışman Secret - boş bırakılırsa atlanır)" -AsSecureString
                $bstr2 = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secAnthropic)
                try {
                    $plainAnthropic = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr2)
                } finally {
                    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr2)
                }
                if (-not [string]::IsNullOrWhiteSpace($plainAnthropic)) {
                    $plainAnthropic.Trim() | gh secret set ANTHROPIC_API_KEY
                    if ($LASTEXITCODE -ne 0) { throw "ANTHROPIC_API_KEY ayarlanamadı." }
                    Write-Ok "Secret ayarlandı: ANTHROPIC_API_KEY"
                }
                $plainAnthropic = $null
            }
        } finally {
            Pop-Location
        }
    }
}

Write-Host ""
Write-Ok "Kurulum adımları tamamlandı! Sonraki adımlar:"
Write-Host "  1. finops-guard.yml içindeki bütçe ve ortam değerlerini gözden geçirin."
Write-Host "  2. GitHub > Settings > Secrets and variables > Actions bölümünde tanımlı olduğundan emin olun:"
Write-Host "       - Secret   : INFRACOST_API_KEY (zorunlu)"
Write-Host "       - Variable : AWS_PLAN_ROLE_ARN (terraform plan + OPA için)"
Write-Host "       - Secret   : ANTHROPIC_API_KEY (yalnızca -EnableAdvisor açıksa)"
Write-Host "  3. GitHub > Settings > Rules > Rulesets içinde 'main' dalı için zorunlu denetimleri ekleyin:"
Write-Host "       - finops-cost (ve OIDC açıksa finops-terraform, finops-security)"
Write-Host "  4. Değişiklikleri bir feature dalından PR olarak açıp korumayı doğrulayın."
