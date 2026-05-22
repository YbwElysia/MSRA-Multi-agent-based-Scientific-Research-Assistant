# PowerShell setup (optional): .\setup_conda.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command conda -ErrorAction SilentlyContinue)) {
    Write-Error "conda not found. Install Miniconda/Anaconda first."
}

$exists = conda env list | Select-String -Pattern "^\s*dianzianli\s"
if (-not $exists) {
    Write-Host "Creating env dianzianli ..."
    conda create -n dianzianli python=3.12 -y
}

Write-Host "Installing packages ..."
conda run -n dianzianli pip install -r backend\requirements.txt -r desktop\requirements.txt

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env - set LLM_API_KEY"
}

Write-Host "Done. Run: .\run_desktop.bat"
