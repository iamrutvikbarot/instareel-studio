$ErrorActionPreference = "Stop"
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment..."
    py -m venv (Join-Path $PSScriptRoot ".venv")
    & $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
}
Write-Host "Starting InstaReel Studio at http://127.0.0.1:8000"
& $venvPython -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
