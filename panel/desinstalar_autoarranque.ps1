# Quita el arranque automático del panel web (la tarea programada creada por instalar_autoarranque.ps1)
# y cierra el panel si está en marcha. No necesita administrador. Se puede ejecutar aunque no exista.
#
#   powershell -ExecutionPolicy Bypass -File panel\desinstalar_autoarranque.ps1
# Nota: este archivo se guarda en UTF-8 con BOM para que Windows PowerShell 5.1 lea bien los acentos.
param([string]$NombreTarea = 'Panel Sabias Que')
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
if (Get-ScheduledTask -TaskName $NombreTarea -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $NombreTarea -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $NombreTarea -Confirm:$false
    Write-Host "  Tarea '$NombreTarea' eliminada: el panel ya no arranca solo."
} else {
    Write-Host "  No había tarea '$NombreTarea'; nada que quitar."
}
Cerrar-Panel
