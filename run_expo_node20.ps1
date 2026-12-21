Param(
    [switch]$Clear = $true
)

$ErrorActionPreference = 'Stop'

$nodeVer = '20.19.6'
$nodeHome = Join-Path $env:USERPROFILE "tools\node-v$nodeVer-win-x64"

if (-not (Test-Path $nodeHome)) {
    throw "Node portátil não encontrado em: $nodeHome. Baixe/extrai o Node 20 antes."
}

# Força o uso do Node 20 (compatível com Expo) nesta sessão
$env:Path = "$nodeHome;$env:Path"

# Evita que alguma configuração global deixe o Metro em "CI mode" (sem reload/watch)
$env:CI = $null

Write-Host "Usando Node: $(node -v)" -ForegroundColor Cyan

# Encerra Metro/Expo antigos para evitar prompts e conflito de porta
Get-Process node -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

$args = @('expo', 'start')
if ($Clear) { $args += '--clear' }

Write-Host "Rodando: npx $($args -join ' ')" -ForegroundColor Cyan
npx @args
