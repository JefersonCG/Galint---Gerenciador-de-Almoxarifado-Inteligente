<#
  Publica o GALINT no domínio próprio pelo Cloudflare Tunnel, como o Pipocas do Biel e o CentralPublishGit, com túnel
  próprio ("galint"): numa mudança para VPS, só este túnel muda de lugar. Roteiro: docs\implantacao\PUBLICACAO.md (01/12/2026).

  Roda no computador do GALINT (o servidor), num PowerShell como Administrador, depois de:
    - o domínio estar ativo na Cloudflare (nameservers trocados no registro do domínio);
    - GALINT_PUBLIC_URL=https://<domínio> no .env e o processo publicado ligado (o botão do GALINT liga junto),
      escutando em 127.0.0.1:5010.

  Endereços: <domínio> e www.<domínio> vão para o GALINT publicado (o www é levado ao domínio pelo próprio GALINT).

  Uso, na pasta do GALINT:
    .\scripts\instalar-tunel.ps1 -Dominio galint-almoxarifado.com.br -Conferir   (só confere, não muda nada)
    .\scripts\instalar-tunel.ps1 -Dominio galint-almoxarifado.com.br
    .\scripts\instalar-tunel.ps1 -Dominio galint-almoxarifado.com.br -Tarefa   (sem Administrador: tarefa do Windows no logon)

  -Tarefa (01/12/2026): em vez do serviço do Windows (NSSM, pede Administrador), registra a tarefa "GALINT - tunel" no logon
  do usuário, como o túnel de staging da Central (CentralStagingTunnel), que reinicia sozinha se o cloudflared cair.

  Na primeira vez abre o navegador para autorizar o domínio na Cloudflare (escolha o domínio do GALINT).
  O cert.pem do CentralPublishGit e o cert-pipocas.pem ficam intactos: o do GALINT é guardado em cert-galint.pem.
#>
param(
    [Parameter(Mandatory = $true)][string]$Dominio,
    [string]$Cloudflared = "$env:USERPROFILE\GiteaServer\tunnel\cloudflared.exe",
    [string]$Nssm = "$env:USERPROFILE\GiteaServer\tools\nssm-2.24\win64\nssm.exe",
    [int]$Porta = 5010,
    [string]$Tunel = 'galint',
    [string]$Servico = 'CloudflaredGalint',
    [string]$NomeTarefa = 'GALINT - tunel',
    [switch]$Tarefa,
    [switch]$Conferir
)
$ErrorActionPreference = 'Stop'
$projeto = Split-Path -Parent $PSScriptRoot
$cfDir = Join-Path $env:USERPROFILE '.cloudflared'
$cert = Join-Path $cfDir 'cert-galint.pem'
$config = Join-Path $cfDir 'galint.yml'
$logs = Join-Path $projeto 'log'

function Falhar($mensagem) { Write-Output "PARADO: $mensagem"; exit 1 }

function Executar {
    # Comandos nativos: falha pelo código de saída (no PowerShell 5.1, redirecionar o stderr vira erro fatal).
    param([string]$Exe, [string[]]$Argumentos)
    $saida = & $Exe @Argumentos
    if ($LASTEXITCODE -ne 0) { Falhar "$([IO.Path]::GetFileName($Exe)) $($Argumentos -join ' ') terminou com código $LASTEXITCODE." }
    return $saida
}

# 1. Conferências que não mudam nada.
$Dominio = $Dominio.Trim().ToLowerInvariant()
if ($Dominio -notmatch '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$') { Falhar "Domínio inválido: '$Dominio'. Informe só o nome, como galint-almoxarifado.com.br." }
if (-not (Test-Path -LiteralPath $Cloudflared)) { Falhar "cloudflared não encontrado em $Cloudflared. Informe -Cloudflared com o caminho." }
if (-not $Conferir -and -not $Tarefa -and -not (Test-Path -LiteralPath $Nssm)) { Falhar "NSSM não encontrado em $Nssm. Informe -Nssm com o caminho." }

$envFile = Join-Path $projeto '.env'
$atual = $null
if (Test-Path -LiteralPath $envFile) {
    $linha = Select-String -LiteralPath $envFile -Pattern '^GALINT_PUBLIC_URL=(.*)$' | Select-Object -First 1
    if ($linha) { $atual = $linha.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'").TrimEnd('/') }
}
if ($atual -ne "https://$Dominio") {
    $aviso = "GALINT_PUBLIC_URL no .env é '$atual'; o esperado é 'https://$Dominio'. Ajuste o .env e religue o GALINT pelo botão."
    if ($Conferir) { Write-Output "AVISO: $aviso" } else { Falhar $aviso }
}
if (-not (Get-NetTCPConnection -LocalPort $Porta -State Listen -ErrorAction SilentlyContinue)) {
    Write-Output "AVISO: nada escutando em 127.0.0.1:$Porta. Religue o GALINT pelo botão (ele liga o processo publicado quando o .env tem GALINT_PUBLIC_URL)."
}
else {
    try {
        $saude = Invoke-RestMethod -Uri "http://127.0.0.1:$Porta/api/health" -TimeoutSec 10
        Write-Output "Processo publicado (127.0.0.1:$Porta/api/health): $($saude | ConvertTo-Json -Compress)"
    } catch {
        Write-Output "AVISO: 127.0.0.1:$Porta não respondeu ao /api/health: $($_.Exception.Message)"
    }
}

Write-Output "Domínio:        $Dominio e www.$Dominio -> GALINT publicado (http://127.0.0.1:$Porta)"
Write-Output "Túnel:          $Tunel ($(if ($Tarefa) { "tarefa do Windows '$NomeTarefa' no logon" } else { "serviço do Windows $Servico" }))"
Write-Output "Configuração:   $config"
Write-Output "Certificado:    $cert $(if (Test-Path -LiteralPath $cert) { '(já existe)' } else { '(será criado no login)' })"
if ($Conferir) { Write-Output 'Conferência feita; nada foi alterado.'; exit 0 }

$identidade = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $Tarefa -and -not $identidade.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Falhar 'Rode num PowerShell aberto como Administrador (ou use -Tarefa).' }
New-Item -ItemType Directory -Force -Path $cfDir, $logs | Out-Null

# 2. Login na Cloudflare só para o domínio do GALINT, sem mexer no cert.pem do CentralPublishGit.
if (-not (Test-Path -LiteralPath $cert)) {
    $padrao = Join-Path $cfDir 'cert.pem'
    $guardado = Join-Path $cfDir 'cert.pem.centralpublish'
    if (Test-Path -LiteralPath $padrao) { Move-Item -LiteralPath $padrao -Destination $guardado -Force }
    try {
        Write-Output 'Abrindo o navegador: entre na Cloudflare e AUTORIZE O DOMÍNIO DO GALINT.'
        Executar $Cloudflared @('tunnel', 'login') | Out-Null
        if (-not (Test-Path -LiteralPath $padrao)) { Falhar 'O login não gerou o certificado.' }
        Move-Item -LiteralPath $padrao -Destination $cert -Force
    } finally {
        if (Test-Path -LiteralPath $guardado) { Move-Item -LiteralPath $guardado -Destination $padrao -Force }
    }
}

# 3. Túnel próprio (cria só se ainda não existe).
function TunelAtivo($t) {
    # A Cloudflare devolve deleted_at = 0001-01-01T00:00:00Z (data zero) nos túneis que NÃO foram apagados.
    $apagado = $t.deleted_at
    if (-not $apagado) { return $true }
    if ($apagado -is [datetime]) { return $apagado.Year -le 1 }
    return "$apagado" -match '^0001-01-01'
}
$lista = (Executar $Cloudflared @('tunnel', '--origincert', $cert, 'list', '--output', 'json', '--name', $Tunel)) -join "`n"
$existente = @($lista | ConvertFrom-Json) | Where-Object { $_.name -eq $Tunel -and (TunelAtivo $_) } | Select-Object -First 1
if (-not $existente) {
    Write-Output "Criando o túnel $Tunel..."
    Executar $Cloudflared @('tunnel', '--origincert', $cert, 'create', $Tunel) | Out-Null
    $lista = (Executar $Cloudflared @('tunnel', '--origincert', $cert, 'list', '--output', 'json', '--name', $Tunel)) -join "`n"
    $existente = @($lista | ConvertFrom-Json) | Where-Object { $_.name -eq $Tunel -and (TunelAtivo $_) } | Select-Object -First 1
}
if (-not $existente) { Falhar "O túnel $Tunel não apareceu na Cloudflare." }
$credenciais = Join-Path $cfDir "$($existente.id).json"
if (-not (Test-Path -LiteralPath $credenciais)) { Falhar "Credenciais do túnel não estão neste computador ($credenciais). O túnel foi criado em outra máquina: copie o arquivo ou apague o túnel na Cloudflare." }

# 4. Configuração: o domínio e o www para o GALINT publicado; o resto recebe 404.
$yml = @"
tunnel: $($existente.id)
credentials-file: $credenciais
# 01/12/2026: HTTP/2 (TCP 443). Pelo QUIC (UDP), as conexões caíram por "no recent network activity" e o
# domínio deu erro 1033/530, enquanto o túnel do Pipocas seguia no ar.
protocol: http2

ingress:
  - hostname: $Dominio
    service: http://127.0.0.1:$Porta
  - hostname: www.$Dominio
    service: http://127.0.0.1:$Porta
  - service: http_status:404
"@
[IO.File]::WriteAllText($config, $yml, (New-Object Text.UTF8Encoding($false)))
Executar $Cloudflared @('tunnel', '--config', $config, 'ingress', 'validate') | Out-Null

# 5. DNS: os dois endereços apontam para o túnel (substitui registros antigos com o mesmo nome, se houver).
# Sem --config, o cloudflared lê o config.yml padrão (o túnel do CentralPublishGit) e aponta o DNS para ELE,
# ignorando o túnel do comando. Por isso, a configuração do GALINT e o id do túnel, não o nome.
foreach ($nome in @($Dominio, "www.$Dominio")) {
    Executar $Cloudflared @('tunnel', '--config', $config, '--origincert', $cert, 'route', 'dns', '--overwrite-dns', $existente.id, $nome) | Out-Null
}

# 6a. Sem Administrador (-Tarefa): tarefa do Windows no logon, escondida, que reinicia se o cloudflared cair.
if ($Tarefa) {
    $logTunel = Join-Path $logs 'tunel.log'
    # 01/12/2026: pelo toggle\GalintTunel.vbs, sem janela nenhuma. Pelo PowerShell -WindowStyle Hidden ficava uma janela,
    # e o usuário a fechou sem querer ("fechei o túnel sem querer! tem como ele ficar aberto junto com os outros e oculto?").
    $lancador = Join-Path $projeto 'toggle\GalintTunel.vbs'
    $acao = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('"' + $lancador + '"')
    $gatilho = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $NomeTarefa -Action $acao -Trigger $gatilho -Settings $ajustes `
        -Description "Publica o GALINT em https://$Dominio (porta $Porta). scripts\instalar-tunel.ps1 -Tarefa" -Force | Out-Null
    Start-ScheduledTask -TaskName $NomeTarefa
    Start-Sleep -Seconds 8
    Write-Output "Tarefa '$NomeTarefa': $((Get-ScheduledTask -TaskName $NomeTarefa).State). Registro: $logTunel"
    try {
        $saude = Invoke-RestMethod -Uri "https://$Dominio/api/health" -TimeoutSec 20
        Write-Output "https://$Dominio/api/health respondeu: $($saude | ConvertTo-Json -Compress)"
    } catch {
        Write-Output "AVISO: https://$Dominio ainda não respondeu. Aguarde o DNS e confira $logTunel e o processo publicado (porta $Porta)."
    }
    exit 0
}

# 6. Serviço do Windows: sobe sozinho no boot e reinicia se cair.
if (Get-Service -Name $Servico -ErrorAction SilentlyContinue) {
    & $Nssm stop $Servico confirm | Out-Null
    & $Nssm remove $Servico confirm | Out-Null
    Start-Sleep -Seconds 2
}
Executar $Nssm @('install', $Servico, $Cloudflared, "tunnel --config `"$config`" run $Tunel") | Out-Null
Executar $Nssm @('set', $Servico, 'AppDirectory', $cfDir) | Out-Null
Executar $Nssm @('set', $Servico, 'DisplayName', 'GALINT (Cloudflare Tunnel)') | Out-Null
Executar $Nssm @('set', $Servico, 'Description', "Publica o GALINT em https://$Dominio (porta $Porta).") | Out-Null
Executar $Nssm @('set', $Servico, 'Start', 'SERVICE_AUTO_START') | Out-Null
Executar $Nssm @('set', $Servico, 'AppStdout', (Join-Path $logs 'tunel-stdout.log')) | Out-Null
Executar $Nssm @('set', $Servico, 'AppStderr', (Join-Path $logs 'tunel-stderr.log')) | Out-Null
Executar $Nssm @('set', $Servico, 'AppRotateFiles', '1') | Out-Null
Executar $Nssm @('set', $Servico, 'AppRotateBytes', '10485760') | Out-Null
Executar $Nssm @('set', $Servico, 'AppExit', 'Default', 'Restart') | Out-Null
Executar $Nssm @('set', $Servico, 'AppRestartDelay', '5000') | Out-Null
Executar $Nssm @('start', $Servico) | Out-Null

# 7. Conferência pela internet (o DNS novo pode levar alguns minutos).
Start-Sleep -Seconds 8
Write-Output "Serviço $Servico`: $((Get-Service -Name $Servico).Status)"
try {
    $saude = Invoke-RestMethod -Uri "https://$Dominio/api/health" -TimeoutSec 20
    Write-Output "https://$Dominio/api/health respondeu: $($saude | ConvertTo-Json -Compress)"
} catch {
    Write-Output "AVISO: https://$Dominio ainda não respondeu. Aguarde o DNS e confira $logs\tunel-stderr.log e o processo publicado (porta $Porta)."
}
