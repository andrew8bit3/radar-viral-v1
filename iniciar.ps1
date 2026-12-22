$ErrorActionPreference = "Stop"
$BaseDir = $PSScriptRoot
$HostAddr = "127.0.0.1"
$Port = 8765
$Url = "http://${HostAddr}:$Port"
$TmpDir = Join-Path $BaseDir "_tmp"
$PythonBin = Join-Path $BaseDir ".venv\Scripts\python.exe"

Write-Host "=== INICIANDO RADAR VIRAL ===" -ForegroundColor Cyan

# 1. Evitar doble instancia si ya responde el puerto 8765
try {
    $resp = Invoke-WebRequest -Uri "$Url/api/status" -TimeoutSec 2 -UseBasicParsing -ErrorAction SilentlyContinue
    if ($resp -and $resp.StatusCode -eq 200) {
        Write-Host "[INFO] Radar Viral ya esta corriendo en $Url" -ForegroundColor Yellow
        Start-Process $Url
        exit 0
    }
} catch {}

# 2. Barrido inicial seguro dentro de _tmp
Write-Host "[LIMPIEZA] Barriendo _tmp..." -ForegroundColor Yellow
if (Test-Path -LiteralPath $TmpDir) {
    Get-ChildItem -LiteralPath $TmpDir -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "[OK] _tmp limpio (0 MB)." -ForegroundColor Green

# 3. Verificar Python aislado
if (-not (Test-Path -LiteralPath $PythonBin)) {
    Write-Host "[ERROR] No se encontro $PythonBin" -ForegroundColor Red
    exit 1
}

# 4. Iniciar Uvicorn con WorkingDirectory exacto
Write-Host "[BOOT] Levantando FastAPI en $Url..." -ForegroundColor Green
$Proc = Start-Process -FilePath $PythonBin `
    -ArgumentList "-m", "uvicorn", "app.server:app", "--host", $HostAddr, "--port", "$Port" `
    -WorkingDirectory $BaseDir `
    -NoNewWindow -PassThru

try {
    $listo = $false
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 750
        if ($Proc.HasExited) {
            throw "Uvicorn termino antes de responder (codigo $($Proc.ExitCode))."
        }
        try {
            $res = Invoke-WebRequest -Uri "$Url/api/status" -TimeoutSec 1 -UseBasicParsing -ErrorAction SilentlyContinue
            if ($res -and $res.StatusCode -eq 200) {
                $listo = $true
                break
            }
        } catch {}
    }

    if (-not $listo) {
        throw "El servidor tardo demasiado en responder en $Url/api/status"
    }

    Write-Host "[OK] Radar Viral activo en $Url" -ForegroundColor Green
    Start-Process $Url
    Write-Host "Presiona Ctrl+C para detener el servidor y limpiar _tmp..." -ForegroundColor Cyan

    while (-not $Proc.HasExited) {
        Start-Sleep -Seconds 1
    }
} finally {
    Write-Host "`n[CIERRE] Deteniendo servidor y limpiando _tmp..." -ForegroundColor Yellow
    if ($Proc -and -not $Proc.HasExited) {
        & taskkill /PID $Proc.Id /T /F 2>$null | Out-Null
    }
    if (Test-Path -LiteralPath $TmpDir) {
        Get-ChildItem -LiteralPath $TmpDir -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Host "[OK] Cerrado limpio (_tmp en 0 MB)." -ForegroundColor Green
}