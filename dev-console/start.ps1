param(
    [int]$Port = 5055,
    [string]$Repo = "EmirSlhSnbl/cost-aware-cicd-aws",
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Url = "http://127.0.0.1:$Port"

if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($TargetUrl)
        Start-Sleep -Seconds 2
        Start-Process $TargetUrl
    } -ArgumentList $Url | Out-Null
}

python "$Root\server.py" --host 127.0.0.1 --port $Port --repo $Repo
