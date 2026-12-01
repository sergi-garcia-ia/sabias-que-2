# Instalador del proyecto para Windows. Uso, desde la raíz del proyecto (PowerShell):
#     powershell -ExecutionPolicy Bypass -File instalar.ps1
# Crea el entorno virtual .venv, instala requirements.txt, crea .env a partir de
# .env.example (sin sobrescribir nunca uno existente) y comprueba el entorno.
# Se puede ejecutar todas las veces que quieras: no rompe nada de lo ya hecho.
# Nota: este archivo se guarda en UTF-8 con BOM para que Windows PowerShell 5.1 lea bien los acentos.

# Opciones: -Autoarranque (deja el panel web siempre en marcha al iniciar sesión, sin preguntar)
#           -SinAutoarranque (no lo pregunta ni lo instala)
param([switch]$Autoarranque, [switch]$SinAutoarranque)

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot
$Raiz = $PSScriptRoot
$Venv = Join-Path $Raiz '.venv'
$VPy  = Join-Path $Venv 'Scripts\python.exe'

function Paso([string]$Texto)  { Write-Host "`n==> $Texto" -ForegroundColor Cyan }
function Aviso([string]$Texto) { Write-Host "  [AVISO] $Texto" -ForegroundColor Yellow }
function Fallo([string]$Texto) {
    Write-Host "`n  [ERROR] $Texto" -ForegroundColor Red
    exit 1
}

# Devuelve $true si el comando (ejecutable + argumentos) es Python 3.10 o superior.
function Test-Python([string[]]$Comando) {
    try {
        $exe = $Comando[0]
        $extra = @()
        if ($Comando.Count -gt 1) { $extra = $Comando[1..($Comando.Count - 1)] }
        & $exe @extra -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

# 1) Python 3.10 o superior (lanzador "py" o "python" del PATH)
Paso 'Buscando Python 3.10 o superior'
$Candidatos = @(
    @('py', '-3.13'), @('py', '-3.12'), @('py', '-3.11'), @('py', '-3.10'), @('py', '-3'),
    @('python'), @('python3')
)
$Py = $null
foreach ($c in $Candidatos) {
    if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
        if (Test-Python $c) { $Py = $c; break }
    }
}
if (-not $Py) {
    Fallo ("No se encontró Python 3.10 o superior.`n" +
           "  Instálalo con:  winget install Python.Python.3.12`n" +
           "  o descárgalo de https://www.python.org/downloads/ (marca 'Add python.exe to PATH').`n" +
           "  Después CIERRA y vuelve a abrir PowerShell y ejecuta de nuevo:`n" +
           "  powershell -ExecutionPolicy Bypass -File instalar.ps1")
}
$PyExe = $Py[0]
$PyArgs = @()
if ($Py.Count -gt 1) { $PyArgs = $Py[1..($Py.Count - 1)] }
$version = & $PyExe @PyArgs --version
Write-Host "  Usando $version ($($Py -join ' '))"

# 2) Entorno virtual .venv (se recrea solo si está roto, p. ej. copiado de otro ordenador)
Paso 'Entorno virtual .venv'
if ((Test-Path $VPy) -and (Test-Python @($VPy))) {
    Write-Host '  Ya existe y funciona; se reutiliza.'
} else {
    if (Test-Path $Venv) {
        Write-Host '  .venv existe pero no funciona en este ordenador; se vuelve a crear.'
        Remove-Item -Recurse -Force $Venv
    }
    & $PyExe @PyArgs -m venv $Venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VPy)) { Fallo 'No se pudo crear el entorno virtual .venv.' }
    Write-Host "  Creado en $Venv"
}

# 3) pip y dependencias
Paso 'Actualizando pip'
& $VPy -m pip install --upgrade pip --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fallo 'No se pudo actualizar pip. ¿Hay conexión a Internet?' }
Paso 'Instalando dependencias de requirements.txt'
& $VPy -m pip install -r (Join-Path $Raiz 'requirements.txt') --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fallo 'No se pudieron instalar las dependencias. ¿Hay conexión a Internet?' }
Write-Host '  Dependencias instaladas.'

# 4) .env (nunca se sobrescribe)
Paso 'Archivo de claves .env'
$ArchivoEnv = Join-Path $Raiz '.env'
if (Test-Path $ArchivoEnv) {
    Write-Host '  .env ya existe; no se toca.'
} else {
    Copy-Item (Join-Path $Raiz '.env.example') $ArchivoEnv
    Write-Host '  Creado .env a partir de .env.example. Rellena tus claves en él.'
}

# 5) Herramientas del sistema (solo avisa, no detiene la instalación)
Paso 'Herramientas del sistema'
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
    Write-Host '  ffmpeg encontrado.'
} else {
    Aviso ("ffmpeg no está instalado (hará falta para montaje, audio y subtítulos).`n" +
           "          Instálalo con: winget install Gyan.FFmpeg   (luego cierra y abre PowerShell)")
}
if (Get-Command git -ErrorAction SilentlyContinue) {
    Write-Host '  git encontrado.'
} else {
    Aviso ("git no está instalado (hace falta para bajar/subir el proyecto a GitHub).`n" +
           "          Instálalo con: winget install Git.Git   (luego cierra y abre PowerShell)")
}

# 6) Comprobación final
Paso 'Comprobación del entorno'
& $VPy (Join-Path $Raiz 'pipeline\comprobar_entorno.py')
if ($LASTEXITCODE -ne 0) { Fallo 'La comprobación encontró algo imprescindible que falta (mira la lista de arriba).' }

Write-Host "`nListo. Para usar el entorno en esta terminal: .\.venv\Scripts\Activate.ps1"
Write-Host '(si PowerShell no deja activarlo, usa directamente .\.venv\Scripts\python.exe)'
Write-Host 'Panel web local: .\.venv\Scripts\python -m panel   (http://127.0.0.1:8765)'

# 7) Panel web siempre en marcha (opcional): tarea programada de tu usuario, sin administrador
if (-not $SinAutoarranque) {
    $Respuesta = 'n'
    if ($Autoarranque) { $Respuesta = 's' }
    else { $Respuesta = Read-Host "`n¿Quieres que el panel web (http://127.0.0.1:8765) arranque solo al iniciar sesión? (s/N)" }
    if ($Respuesta -match '^(s|si|sí|y|yes)$') {
        Paso 'Panel web siempre en marcha'
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Raiz 'panel\instalar_autoarranque.ps1')
        if ($LASTEXITCODE -ne 0) { Aviso 'No se pudo crear el arranque automático del panel (mira el mensaje de arriba).' }
    } else {
        Write-Host '  (Para dejarlo siempre en marcha más tarde: powershell -ExecutionPolicy Bypass -File panel\instalar_autoarranque.ps1)'
    }
}
