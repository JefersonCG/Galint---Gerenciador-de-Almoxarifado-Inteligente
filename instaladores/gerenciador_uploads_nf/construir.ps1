# Compila o Gerenciador de Uploads NF (09/12/2026). Usa o compilador C# que já vem no Windows (sem baixar nada).
# Embute: logo.png (a cara), o instalador do GalintRemote do ALMOXARIFADO e o .msh dele.
# Uso:
#   .\construir.ps1                 -> compila com o GalintRemote embutido e copia o .exe para a instance do D:
#   .\construir.ps1 -SemRemoto      -> compila só o Gerenciador (para testar a cara rápido)
#   .\construir.ps1 -Previas <dir>  -> além de compilar, gera os 3 PNGs das telas em <dir>
param(
    [switch]$SemRemoto,
    [string]$Previas,
    [string]$DestinoInstance = "D:\Jeferson dos Santos\Projetos\GALINT 08.04.2026\instance\downloads"
)
$ErrorActionPreference = 'Stop'
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$fw = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319"
$remoto = "C:\GalintRemote\instalador\GalintRemote64-ALMOXARIFADO.exe"
$remotoMsh = "C:\GalintRemote\instalador\GalintRemote64-ALMOXARIFADO.msh"
$saida = Join-Path $aqui "GerenciadorUploadsNF.exe"

if (-not (Test-Path $csc)) { throw "csc.exe nao encontrado em $csc" }

$recursos = @("/resource:$aqui\logo.png,logo.png")
if (-not $SemRemoto) {
    if (-not (Test-Path $remoto)) { throw "GalintRemote nao encontrado em $remoto (use -SemRemoto para testar a cara)" }
    $recursos += "/resource:$remoto,GalintRemote64-ALMOXARIFADO.exe"
    if (Test-Path $remotoMsh) { $recursos += "/resource:$remotoMsh,GalintRemote64-ALMOXARIFADO.msh" }
}
$refs = @("System.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.ServiceProcess.dll") | ForEach-Object { "/r:$fw\$_" }

if (Test-Path $saida) { Remove-Item $saida -Force }
& $csc /nologo /target:winexe /platform:x64 /optimize+ "/out:$saida" "/win32icon:$aqui\icone.ico" @refs @recursos "$aqui\Programa.cs"
if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar (csc saiu com $LASTEXITCODE)" }
$tam = [Math]::Round((Get-Item $saida).Length / 1MB, 2)
Write-Host "OK: $saida ($tam MB)$(if ($SemRemoto) { ' - SEM o GalintRemote' } else { ' - com o GalintRemote embutido' })"

if ($Previas) {
    New-Item -ItemType Directory -Force -Path $Previas | Out-Null
    foreach ($passo in @("inicio", "instalando", "pronto")) {
        & $saida /previa (Join-Path $Previas "prev_$passo.png") $passo
    }
    Write-Host "Previas em $Previas"
}

if (-not $SemRemoto -and -not $Previas) {
    New-Item -ItemType Directory -Force -Path $DestinoInstance | Out-Null
    Copy-Item $saida (Join-Path $DestinoInstance "GerenciadorUploadsNF.exe") -Force
    Write-Host "Copiado para $DestinoInstance"
}
