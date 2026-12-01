# Deja el panel web siempre en marcha en Windows (sin abrirlo tú): crea una tarea programada de TU usuario que
# lo arranca al iniciar sesión, oculto (pythonw.exe, sin ventana), y lo vuelve a lanzar si se cierra.
# No necesita permisos de administrador. Se puede ejecutar las veces que quieras (reemplaza la tarea).
#
#   powershell -ExecutionPolicy Bypass -File panel\instalar_autoarranque.ps1 [-Puerto 8765]
#
# Para quitarlo: powershell -ExecutionPolicy Bypass -File panel\desinstalar_autoarranque.ps1
# Registro del panel: salida\panel.log.  Dirección para favoritos: http://127.0.0.1:8765
# Nota: este archivo se guarda en UTF-8 con BOM para que Windows PowerShell 5.1 lea bien los acentos.
param(
    [int]$Puerto = 8765,
    [string]$NombreTarea = 'Panel Sabias Que'
)
$ErrorActionPreference = 'Stop'
$Raiz = Split-Path -Parent $PSScriptRoot
function Cerrar-Panel {
    # Cierra el panel de este proyecto si sigue abierto (PID guardado en salida\panel.pid por el propio panel)
    $Pid_ = Join-Path $Raiz 'salida\panel.pid'
    if (Test-Path $Pid_) {
        $Id = [int](Get-Content $Pid_ -Raw)
        $Proc = Get-Process -Id $Id -ErrorAction SilentlyContinue
        if ($Proc -and $Proc.ProcessName -like 'python*') {
            Stop-Process -Id $Id -Force -ErrorAction SilentlyContinue
            Write-Host "  Panel anterior cerrado (proceso $Id)."
        }
        Remove-Item $Pid_ -ErrorAction SilentlyContinue
    }
}
$PyW  = Join-Path $Raiz '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $PyW)) {
    Write-Host "  [ERROR] No encuentro $PyW. Ejecuta antes instalar.ps1 en la raíz del proyecto." -ForegroundColor Red
    exit 1
}
$Usuario = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$Accion = New-ScheduledTaskAction -Execute $PyW -Argument "-m panel --no-abrir --puerto $Puerto" -WorkingDirectory $Raiz
# Al iniciar sesión y, además, cada minuto: si el panel se ha caído vuelve a arrancar; si está en marcha, la nueva
# copia no se lanza (IgnoreNew) o sale sola sin error al ver el puerto ocupado por el panel.
$AlEntrar = New-ScheduledTaskTrigger -AtLogOn -User $Usuario
$CadaMinuto = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$AlEntrar.Repetition = $CadaMinuto.Repetition
$Ajustes = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$Principal = New-ScheduledTaskPrincipal -UserId $Usuario -LogonType Interactive -RunLevel Limited

if (Get-ScheduledTask -TaskName $NombreTarea -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $NombreTarea -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $NombreTarea -Confirm:$false
}
Cerrar-Panel  # si había uno en marcha (versión anterior), se cierra para que arranque el nuevo
Register-ScheduledTask -TaskName $NombreTarea -Action $Accion -Trigger $AlEntrar -Settings $Ajustes `
    -Principal $Principal -Description 'Panel web local de producción de vídeos (http://127.0.0.1). Solo este ordenador.' | Out-Null
Start-ScheduledTask -TaskName $NombreTarea

$Url = "http://127.0.0.1:$Puerto/"
$Listo = $false
for ($i = 0; $i -lt 15 -and -not $Listo; $i++) {
    Start-Sleep -Seconds 1
    try { Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 | Out-Null; $Listo = $true } catch { }
}
if ($Listo) {
    Write-Host "  Panel siempre en marcha: $Url (guárdalo en favoritos)." -ForegroundColor Green
} else {
    Write-Host "  [AVISO] Tarea creada, pero el panel aún no responde en $Url. Mira salida\panel.log." -ForegroundColor Yellow
}
Write-Host "  Tarea programada: '$NombreTarea' (al iniciar sesión, oculta, se relanza si se cierra)."
