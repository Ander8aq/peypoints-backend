param(
    [string]$SourceDir = "",
    [string]$OutputZip = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ParentDir = Split-Path -Parent $ProjectRoot

if (-not $SourceDir) {
    $SourceDir = Join-Path $ProjectRoot "app\static"
}
$HtaccessPath = Join-Path $ProjectRoot "deploy\hostinger\.htaccess"
if (-not $OutputZip) {
    $OutputZip = Join-Path $ParentDir "hackathon-hostinger.zip"
}

if (-not (Test-Path $SourceDir)) {
    throw "No existe la carpeta origen: $SourceDir"
}

$ResolvedSource = (Resolve-Path $SourceDir).Path.TrimEnd('\', '/')

if (Test-Path $OutputZip) {
    Remove-Item -Path $OutputZip -Force
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$zip = [System.IO.Compression.ZipFile]::Open($OutputZip, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $files = Get-ChildItem -Path $ResolvedSource -Recurse -File -Force | Where-Object {
        $_.Name -notin @(".DS_Store", "Thumbs.db", "dev_console.html") -and
        $_.Name -notlike "._*" -and
        $_.FullName -notmatch "__MACOSX"
    }

    if (-not $files) {
        throw "No se encontraron archivos para empaquetar en: $ResolvedSource"
    }

    if ((Test-Path $HtaccessPath) -and ($ResolvedSource -like "*app\static")) {
        [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip, $HtaccessPath, ".htaccess", [System.IO.Compression.CompressionLevel]::Optimal
        )
    }

    foreach ($file in $files) {
        $relPath = $file.FullName.Substring($ResolvedSource.Length).TrimStart('\', '/') -replace '\\', '/'
        [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip,
            $file.FullName,
            $relPath,
            [System.IO.Compression.CompressionLevel]::Optimal
        )
    }
} finally {
    $zip.Dispose()
}

$verifyZip = [System.IO.Compression.ZipFile]::OpenRead($OutputZip)
try {
    Write-Host "Paquete generado con exito: $OutputZip" -ForegroundColor Green
    Write-Host "Entradas en la raiz del .zip:" -ForegroundColor Cyan
    foreach ($entry in $verifyZip.Entries) {
        Write-Host ("  - {0} ({1} bytes)" -f $entry.FullName, $entry.Length)
    }
} finally {
    $verifyZip.Dispose()
}
