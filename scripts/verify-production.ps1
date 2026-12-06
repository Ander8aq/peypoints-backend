param(
    [string]$FrontendUrl = "https://hackathon.atomsdemo.com",
    [string]$ApiUrl = "https://api-hackathon.atomsdemo.com",
    [switch]$RunPaymentSmokeTest
)

$ErrorActionPreference = "Stop"
$ApiHost = ([Uri]$ApiUrl).Host

Write-Host "=== 1. Verificando Frontend ($FrontendUrl) ===" -ForegroundColor Cyan
$feResp = Invoke-WebRequest -Uri $FrontendUrl -UseBasicParsing -TimeoutSec 20
Write-Host ("  OK -> HTTP {0} ({1} bytes)" -f $feResp.StatusCode, $feResp.RawContentLength) -ForegroundColor Green

Write-Host ""
Write-Host "=== 2. Verificando DNS de Backend ($ApiHost) ===" -ForegroundColor Cyan
$dnsRecords = Resolve-DnsName -Name $ApiHost -ErrorAction SilentlyContinue
if (-not $dnsRecords) {
    Write-Host "  PENDIENTE -> Aun no existe o no ha propagado el registro CNAME para $ApiHost." -ForegroundColor Yellow
    exit 1
}
foreach ($rec in $dnsRecords) {
    if ($rec.Type -eq "CNAME") {
        Write-Host ("  OK -> CNAME {0} -> {1}" -f $rec.Name, $rec.NameHost) -ForegroundColor Green
    } else {
        Write-Host ("  OK -> {0} {1} -> {2}" -f $rec.Type, $rec.Name, $rec.IPAddress) -ForegroundColor DarkGray
    }
}

Write-Host ""
Write-Host "=== 3. Verificando Healthcheck HTTPS ($ApiUrl/health) ===" -ForegroundColor Cyan
Write-Host "  (Si el contenedor Free de Render estaba en reposo puede tardar ~35s en despertar...)" -ForegroundColor DarkGray
$health = Invoke-RestMethod -Uri "$ApiUrl/health" -Method Get -TimeoutSec 60
Write-Host ("  OK -> status={0}, pey_mode={1}" -f $health.status, $health.pey_mode) -ForegroundColor Green

Write-Host ""
Write-Host "=== 4. Verificando CORS desde $FrontendUrl ===" -ForegroundColor Cyan
$corsHeaders = @{
    "Origin" = $FrontendUrl
    "Access-Control-Request-Method" = "POST"
    "Access-Control-Request-Headers" = "content-type"
}
$corsResp = Invoke-WebRequest -Uri "$ApiUrl/api/ordenes/cobrar" -Method Options -Headers $corsHeaders -UseBasicParsing -TimeoutSec 20
$allowedOrigin = $corsResp.Headers["Access-Control-Allow-Origin"]
if ($allowedOrigin -eq $FrontendUrl -or $allowedOrigin -eq "*") {
    Write-Host ("  OK -> Access-Control-Allow-Origin: {0}" -f $allowedOrigin) -ForegroundColor Green
} else {
    throw "CORS no permitio $FrontendUrl (recibido: '$allowedOrigin')."
}

if ($RunPaymentSmokeTest) {
    Write-Host ""
    Write-Host "=== 5. Prueba End-to-End de Orden CoDi + Webhook Firmado ===" -ForegroundColor Cyan
    $body = @{
        telefono = "7221234567"
        nombre_cliente = "Mauricio Martinez"
        monto_mxn = 0.01
        canal = "QR"
        concepto = "Smoke Test Produccion"
    } | ConvertTo-Json -Compress
    $order = Invoke-RestMethod -Uri "$ApiUrl/api/ordenes/cobrar" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 20
    Write-Host ("  Orden emitida -> num_ref={0}, estado={1}" -f $order.num_ref, $order.estado) -ForegroundColor Green

    $sim = Invoke-RestMethod -Uri "$ApiUrl/api/dev/simular-pago/$($order.num_ref)" -Method Post -TimeoutSec 20
    Write-Host ("  Pago simulado firmado -> ack.status={0}, beneficio={1}" -f $sim.ack.status, $sim.ack.beneficio_otorgado) -ForegroundColor Green
}

Write-Host ""
Write-Host "PRODUCCION VERIFICADA CON EXITO." -ForegroundColor Green
