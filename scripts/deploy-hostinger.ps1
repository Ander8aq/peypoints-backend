param(
    [string]$SshUser = "",
    [string]$SshHost = "",
    [int]$SshPort = 65002,
    [string]$Domain = "atomsdemo.com",
    [string]$Subdomain = "hackathon",
    [string]$SourceDir = "",
    [string]$SshKeyPath = "$env:USERPROFILE\.ssh\id_ed25519_hostinger",
    [switch]$SaveConfig
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DeployEnvPath = Join-Path $ProjectRoot ".deploy.env"

if (-not $SourceDir) {
    $SourceDir = Join-Path $ProjectRoot "app\static"
}

# 1. Cargar valores guardados desde .deploy.env si existe
if (Test-Path $DeployEnvPath) {
    Get-Content $DeployEnvPath | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $k = $parts[0].Trim()
            $v = $parts[1].Trim()
            switch ($k) {
                "HOSTINGER_SSH_USER" { if (-not $SshUser) { $SshUser = $v } }
                "HOSTINGER_SSH_HOST" { if (-not $SshHost) { $SshHost = $v } }
                "HOSTINGER_SSH_PORT" { if ($PSBoundParameters.ContainsKey("SshPort") -eq $false -and $v) { $SshPort = [int]$v } }
                "HOSTINGER_DOMAIN"   { if ($PSBoundParameters.ContainsKey("Domain") -eq $false -and $v) { $Domain = $v } }
                "HOSTINGER_SUBDOMAIN"{ if ($PSBoundParameters.ContainsKey("Subdomain") -eq $false -and $v) { $Subdomain = $v } }
                "HOSTINGER_SSH_KEY"  { if ($PSBoundParameters.ContainsKey("SshKeyPath") -eq $false -and $v) { $SshKeyPath = $v } }
            }
        }
    }
}

# 2. Verificar / generar llave SSH dedicada
$sshDir = Split-Path -Parent $SshKeyPath
if (-not (Test-Path $sshDir)) {
    New-Item -ItemType Directory -Path $sshDir -Force | Out-Null
}
if (-not (Test-Path $SshKeyPath)) {
    Write-Host "[1/5] Generando llave SSH ED25519 en $SshKeyPath ..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath "ssh-keygen.exe" -ArgumentList @("-t", "ed25519", "-N", '""', "-C", "atoms-hostinger-deploy", "-f", "`"$SshKeyPath`"") -NoNewWindow -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "Fallo al generar la llave SSH con ssh-keygen (codigo $($proc.ExitCode))."
    }
}

if (-not $SshUser -or -not $SshHost) {
    $pubKey = Get-Content "$SshKeyPath.pub" -Raw
    Write-Host ""
    Write-Host "Faltan datos de conexion SSH (Usuario e IP de Hostinger)." -ForegroundColor Yellow
    Write-Host "Clave publica lista para pegar en Hostinger hPanel -> Avanzado -> Acceso SSH:" -ForegroundColor Green
    Write-Host $pubKey.Trim()
    Write-Host ""
    Write-Host "Ejecuta:" -ForegroundColor Cyan
    Write-Host "  .\scripts\deploy-hostinger.ps1 -SshUser u123456789 -SshHost 147.79.120.44 -SaveConfig"
    exit 1
}

if ($SaveConfig) {
    @(
        "HOSTINGER_SSH_USER=$SshUser"
        "HOSTINGER_SSH_HOST=$SshHost"
        "HOSTINGER_SSH_PORT=$SshPort"
        "HOSTINGER_DOMAIN=$Domain"
        "HOSTINGER_SUBDOMAIN=$Subdomain"
        "HOSTINGER_SSH_KEY=$SshKeyPath"
    ) | Set-Content -Path $DeployEnvPath -Encoding UTF8
    Write-Host "[Config] Guardado en .deploy.env (ignorado por Git)." -ForegroundColor DarkGray
}

if (-not (Test-Path $SourceDir)) {
    throw "No existe la carpeta origen a desplegar: $SourceDir"
}

$sshTarget = "$SshUser@$SshHost"
$sshBaseArgs = @(
    "-i", $SshKeyPath,
    "-p", "$SshPort",
    "-o", "StrictHostKeyChecking=accept-new",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=15"
)

Write-Host "[1/4] Conectando a $sshTarget (puerto $SshPort) y localizando carpeta de $Subdomain.$Domain ..." -ForegroundColor Cyan

$remoteDetectCmd = @"
set -e
if [ -d "`$HOME/domains/$Domain/public_html/$Subdomain" ]; then
  TARGET="`$HOME/domains/$Domain/public_html/$Subdomain"
elif [ -d "`$HOME/domains/$Subdomain.$Domain/public_html" ]; then
  TARGET="`$HOME/domains/$Subdomain.$Domain/public_html"
elif [ -d "`$HOME/public_html/$Subdomain" ]; then
  TARGET="`$HOME/public_html/$Subdomain"
elif [ -d "`$HOME/domains/$Domain/public_html" ]; then
  TARGET="`$HOME/domains/$Domain/public_html/$Subdomain"
  mkdir -p "`$TARGET"
else
  TARGET="`$HOME/public_html/$Subdomain"
  mkdir -p "`$TARGET"
fi
rm -f "`$TARGET/default.php"
echo "`$TARGET"
"@ -replace "`r`n", "`n"

$remoteDir = (& ssh @sshBaseArgs $sshTarget $remoteDetectCmd).Trim()
if ($LASTEXITCODE -ne 0 -or -not $remoteDir) {
    throw "No se pudo conectar por SSH o resolver el directorio remoto en Hostinger."
}
Write-Host "      Directorio remoto: $remoteDir" -ForegroundColor Green

Write-Host "[2/4] Empaquetando y subiendo archivos via SCP desde $SourceDir ..." -ForegroundColor Cyan
$zipOut = Join-Path (Split-Path -Parent $ProjectRoot) "hackathon-hostinger.zip"
& (Join-Path $PSScriptRoot "build-hostinger-zip.ps1") -SourceDir $SourceDir -OutputZip $zipOut
& scp.exe -i $SshKeyPath -P $SshPort -o StrictHostKeyChecking=accept-new -o BatchMode=yes $zipOut "${sshTarget}:${remoteDir}/hackathon-hostinger.zip"
if ($LASTEXITCODE -ne 0) {
    throw "Error durante la transferencia SCP hacia Hostinger."
}
$remoteExtractCmd = "cd '$remoteDir' && unzip -o hackathon-hostinger.zip && rm -f hackathon-hostinger.zip schema_mysql.sql && find '$remoteDir' -type d -exec chmod 755 {} + && find '$remoteDir' -type f -exec chmod 644 {} + && ls -la '$remoteDir'"
& ssh @sshBaseArgs $sshTarget $remoteExtractCmd
if ($LASTEXITCODE -ne 0) {
    throw "Error durante la extraccion remota en Hostinger."
}

$publicUrl = "https://$Subdomain.$Domain"
Write-Host "[3/4] Verificando respuesta HTTPS en $publicUrl ..." -ForegroundColor Cyan
try {
    $resp = Invoke-WebRequest -Uri $publicUrl -UseBasicParsing -TimeoutSec 15
    Write-Host "[4/4] Despliegue completado con exito: $publicUrl (HTTP $($resp.StatusCode))" -ForegroundColor Green
} catch {
    Write-Host "[4/4] Archivos subidos correctamente. Nota al verificar $publicUrl : $($_.Exception.Message)" -ForegroundColor Yellow
    Write-Host "      (Si acabas de crear el subdominio en hPanel, el SSL y DNS pueden tardar 1-3 minutos en propagarse)." -ForegroundColor Yellow
}
