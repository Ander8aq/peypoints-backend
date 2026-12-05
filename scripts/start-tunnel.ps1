param(
    [int]$Port = 8000,
    [switch]$InstallIfMissing
)

$ErrorActionPreference = "Stop"

$CloudflaredCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if (-not $CloudflaredCmd) {
    if ($InstallIfMissing) {
        Write-Host "Instalando Cloudflare Tunnel (cloudflared) con winget..." -ForegroundColor Cyan
        winget install --id Cloudflare.cloudflared -e --accept-package-agreements --accept-source-agreements
        $CloudflaredCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    }
    if (-not $CloudflaredCmd) {
        Write-Host "No se encontro 'cloudflared' instalado en este equipo." -ForegroundColor Yellow
        Write-Host "Instalalo ejecutando en PowerShell:" -ForegroundColor White
        Write-Host "  winget install --id Cloudflare.cloudflared -e" -ForegroundColor Green
        Write-Host "O vuelve a correr: .\scripts\start-tunnel.ps1 -InstallIfMissing" -ForegroundColor Green
        exit 1
    }
}

Write-Host ""
Write-Host "=== Iniciando Tunel HTTPS hacia http://localhost:$Port ===" -ForegroundColor Cyan
Write-Host "1. Asegurate de tener corriendo .\scripts\start-local.ps1 en otra ventana." -ForegroundColor Gray
Write-Host "2. Copia la URL https://xxxx.trycloudflare.com que aparecera abajo:" -ForegroundColor Gray
Write-Host "   - Webhook Pey : https://xxxx.trycloudflare.com/webhooks/pey" -ForegroundColor Green
Write-Host "   - API Frontend: https://xxxx.trycloudflare.com" -ForegroundColor Green
Write-Host "   - WS Tablero  : wss://xxxx.trycloudflare.com/ws/tablero" -ForegroundColor Green
Write-Host ""

& $CloudflaredCmd.Source tunnel --url "http://localhost:$Port"
