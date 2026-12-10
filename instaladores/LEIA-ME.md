# Instaladores

## gerenciador_uploads_nf — Gerenciador de Uploads NF (09/12/2026)

Instalador amigável do atalho do **Upload NF** no computador, com o **GalintRemote** embutido (acesso remoto do
almoxarifado). A pessoa baixa pela própria aba Uploads NFs (rota `nf_leitura.gerenciador`, só quem pode enviar).

- **Compilar:** `powershell -ExecutionPolicy Bypass -File construir.ps1` (usa o compilador C# do Windows, sem baixar
  nada). Embute `logo.png` e o `GalintRemote64-ALMOXARIFADO.exe/.msh` de `C:\GalintRemote\instalador`. Copia o
  `GerenciadorUploadsNF.exe` para `instance/downloads` do D: (onde o servidor serve).
- **Testar a cara:** `construir.ps1 -SemRemoto -Previas <pasta>` gera PNGs das 3 telas.
- **O que o instalador faz:** começa sozinho (menos cliques), copia-se para `%LOCALAPPDATA%\Programs\Gerenciador de
  Uploads NF`, cria os atalhos e a entrada em "Aplicativos instalados" (sem administrador). O GalintRemote entra junto
  e pede **uma vez** a permissão do Windows (UAC) — o Windows sempre exige isso para instalar serviço. No fim abre o
  Upload NF (rede quando responde, senão internet) e se fecha. `/desinstalar` remove tudo (o GalintRemote fica).
- O `.exe` **não vai no git** (tem o agente embutido); é gerado por `construir.ps1`.
