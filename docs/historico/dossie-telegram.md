# Dossiê: o Telegram no GALINT (fevereiro a dezembro de 2026)

Este é o único registro do Telegram que ficou no GALINT. Todo o código, as telas, os scripts, os testes e os
documentos dele foram removidos em 21/12/2026, por ordem do usuário: "remova tudo relacionado a telegram do galint,
paginas, scripts, algoritmos, tudo será removido! usaremos o sistema de notificação que temos no Apk galint".

Quem precisar ver o código como era: o último commit com o Telegram inteiro é o `6d234a10` (18/12/2026). O commit
seguinte é o da remoção.

## 1. Linha do tempo

| Quando | O que aconteceu |
|---|---|
| até 20/02/2026 | O Telegram já existia: robô com menus, avisos de retirada, relatórios e cadastro de pessoas pelo chat. Entra no git no commit `e5fab800` ("estado completo GALINT Flask + Mobile"). |
| 20/03/2026 | `47c4351b`: nasce o roteador de avisos (`notification_router`) e o aviso interno do GALINT (`GalintNotify`, o 🔔). O Telegram passa a ser o canal padrão, e o 🔔 recebe uma cópia. |
| 2026 (vários) | Fila de saída (outbox) com novas tentativas, vigia (watchdog), disjuntor (circuit breaker), avisos agrupados, alerta de custódia, estoque baixo, fim de expediente e saudação ao religar. |
| 01/12/2026 | GALINT na internet (galint-almoxarifado.com.br). O usuário pede o Telegram "em espera": `services/telegram_standby.py` e a variável `GALINT_TELEGRAM_ATIVO`. Nada mais sai para o Telegram, e os 6 cadastros são desativados na mesma noite. |
| 02/12/2026 | O bom dia e o fim de expediente passam para os Avisos do app (`services/avisos_diarios.py`). |
| 05/12/2026 | Último aviso que ainda passou pelo desvio "Telegram em espera → 🔔". |
| 21/12/2026 | Remoção completa do código e, depois de religar, das tabelas do banco (com cópia de segurança). |

## 2. Como funcionava

### 2.1 Peças

- **Robô do Telegram** (um bot da API oficial, `api.telegram.org`). O token ficava no banco, em `telegram_config.bot_token`,
  e era cadastrado pela tela de configuração.
- **`services/telegram_service.py`**: cerca de 12.800 linhas, com o envio, a formatação das mensagens, os menus, os
  relatórios, a fila e o vigia. Usava `requests` direto na Bot API.
- **`views/telegram_bot.py`**: rotas do robô com a biblioteca `pyTelegramBotAPI` (telebot 4.12): menus por permissão,
  relatório de produtos em falta (CSV), saídas do dia (PDF) e a rota `/telegram/webhook`.
- **`views/telegram_config.py`**: telas em Configurações (`/configuracoes/telegram/`): token, liga e desliga, testar a
  conexão, ligar e desligar o webhook, vincular pessoa ao chat, preferências de aviso por pessoa, permissões, mensagem
  de teste, disparar o alerta na mão e histórico de envios. Templates em `templates/telegram/` (config, historico e
  notification_preferences).
- **`services/telegram_conversation.py`**: conversas de várias etapas (relatório de retiradas por período e categoria).
- **`services/telegram_reports.py`**: planilhas e PDFs para o chat (retiradas por período, por mês, do dia).
- **`utils/barcode_photo_processor.py`**: lia o código de barras de uma foto mandada ao robô (Pillow + zxing-cpp).
- **`services/telegram_standby.py`**: o modo "em espera" de 01/12/2026 (seção 5).

### 2.2 Quem recebia

- Cada pessoa do GALINT era ligada a um chat em `telegram_users` (matrícula ↔ `chat_id`, celular, ligado ou não).
- Permissões por pessoa: retirar pelo Telegram (lendo o código de barras), cadastrar item e editar item.
- Cadastro automático: quem falava com o robô sem estar ligado respondia nome, cargo e celular
  (`telegram_conversations`, estados `awaiting_name` e `awaiting_cargo`), e o administrador vinculava.
- Preferências por pessoa e por tipo de aviso (`telegram_notification_preferences`): retirada e devolução de ferramenta,
  de material de limpeza etc.

### 2.3 Receber mensagens: polling ou webhook

- **Polling (o padrão):** uma linha de execução em segundo plano perguntava ao Telegram por mensagens novas
  (`start_polling_background`, ligada por `GALINT_TELEGRAM_POLLING`). O vigia (`watchdog_check`, a cada 2 min) religava
  o polling quando ele caía.
- **Webhook:** o Telegram chamava `/telegram/webhook` ou `/configuracoes/telegram/webhook`. Isso exigia um endereço
  HTTPS público. Os documentos da época mandavam usar o **ngrok** (`ngrok http 5000`), e a cada religada do ngrok o
  endereço mudava e o webhook tinha de ser refeito. Quando o GALINT foi para a internet, essas rotas passaram a
  responder 404 de fora (`publico.py`).

### 2.4 Enviar mensagens: fila de saída (outbox)

- Toda mensagem entrava na tabela `telegram_outbox` com uma chave de idempotência (a mesma chave não saía duas vezes).
- O trabalhador da fila (a cada 30 s) mandava as pendentes, com novas tentativas e espera crescente
  (`GALINT_TELEGRAM_OUTBOX_*`). O que mandava ficava registrado em `telegram_notifications` (histórico da tela).
- Antes da fila existia o reenvio a cada 5 min das que falharam (`retry_failed_notifications`), que ficou só para quando a
  fila estivesse desligada.
- **Disjuntor** no roteador (`notification_router_config`): depois de N falhas ou de demora acima do limite, o Telegram
  ficava "doente" por um tempo e os avisos iam só para o 🔔.

### 2.5 O roteador de avisos

`services/notification_router.py` recebia cada acontecimento (retirada, retirada em lote, devolução e outros movimentos,
custódia permanente, item criado ou atualizado, entrada) e tentava os canais na ordem do `default_channel` (no banco,
"telegram"):

1. Telegram, se ligado e saudável. Se deu certo, mandava também uma cópia para o 🔔 (o "espelho").
2. Aviso interno (`GalintNotifyService`), que é o 🔔 do app e do site, com o envio por push para o celular.

Os destinatários incluíam quem fez o movimento, os administradores e todos os cadastros ativos do Telegram.

## 3. O que o robô fazia

- **Comandos:** `/start`, `/ajuda` (`/help`), `/meuid`, `/scanear`, `/estoque`, `/cadastrar_item` e `/cancelar`.
- **Menus por perfil** (teclado do Telegram): administrador, setor (zeladores, supervisores e encarregados) e usuário
  comum. Submenus "📊 Relatórios & Retiradas" e "📦 Itens & Estoque".
- **Relatórios no chat:** retiradas por período (1 a 6 meses) e por categoria (XLSX e PDF), saídas do dia (PDF),
  estoque baixo (XLSX e PDF) e produtos em falta (CSV).
- **Código de barras:** foto ou texto com o código mostrava o item (descrição, saldo e foto). Quem tinha permissão
  retirava ou cadastrava o item pelo chat.

## 4. Avisos que o Telegram mandava

| Aviso | Função | Quando |
|---|---|---|
| Retirada (avulsa e em lote, "Modelo 3: Ficha Técnica") | `notify_withdrawal`, `notify_multiple_withdrawal`, `flush_pending_withdrawals` | a cada saída; as do mesmo pedido eram juntadas ao fim da requisição |
| Custódia permanente (avulsa e em lote) | `notify_permanent_custody`, `notify_multiple_permanent_custody` | atribuição de ferramenta |
| Devolução e outros movimentos de inventário | `notify_inventory_event` | devoluções pelo app e pelo site |
| Entrada (nota fiscal) e relatório da entrada | `notify_new_entry`, `notify_multiple_entry`, `entrada_report_service` | lançamento de NF |
| Item criado, item atualizado e "Notificar agora" | `notify_item_created`, `notify_item_updated`, `notify_item_now` | cadastro e edição; botão na lista de itens |
| Quebra, perda e reparo de ferramenta | `notify_tool_damage`, `notify_tool_repair` | custódia |
| Ajuste administrativo de saldo | `notify_operation_log` | ajuste (extinto em 19/11/2026) |
| Alerta de devolução da custódia diária | `send_scheduled_alerts` | 08h, 12h e 16h |
| Estoque baixo | `send_low_stock_notifications` | N vezes por dia e N dias por semana, conforme a configuração |
| Fim de expediente | `send_end_of_workday_message` | 17h |
| Saudação ao religar o GALINT | `send_startup_broadcast` | a cada partida (`GALINT_TELEGRAM_STARTUP_GREETING`) |
| Retirada, atribuição e devolução de ferramenta pelo módulo Ferramentas | `services/ferramentas.py` (direto na fila) | a cada operação |
| Custódia: avisos aos cadastros do Telegram | `tool_custody_service` | alertas de custódia |

## 5. Telegram em espera (01/12 a 21/12/2026)

- Com `GALINT_TELEGRAM_ATIVO` diferente de `true`, nada saía para a internet: sem polling, webhook, vigia, saudação,
  fila nem novas tentativas.
- O roteador pulava o canal Telegram e mandava só para o 🔔.
- O que ainda chamava o Telegram direto virava aviso no 🔔 da pessoa ligada ao chat (`aviso_no_lugar_do_telegram`).
  Como os 6 cadastros foram desativados em 01/12, esse desvio quase não produziu nada. Foram 24 alertas de custódia
  e 6 fins de expediente em 01/12, mais 4 avisos até 05/12. Depois disso, nenhum.
- As telas do Telegram ficaram escondidas (`modulos_em_espera.py`).

## 6. Onde o Telegram estava ligado ao resto do sistema

- **Partida do app** (`galint_flask/__init__.py`): polling, saudação, agendador (alertas, vigia, fila, reenvio e fim de
  expediente) e o registro das telas (`views/__init__.py`).
- **Agendador** (`services/scheduler_service.py`): `telegram_alert_4h`, estoque baixo diário e semanal, vigia, fila,
  reenvio, fim de expediente e limpeza do histórico de envios com mais de 180 dias.
- **App (API mobile)** (`views/api_mobile.py`): juntar retiradas ao fim de cada POST; aviso pelo Telegram nas
  devoluções de ferramenta avulsa, de material e de vários materiais. Essas três passaram a avisar pelo 🔔 na remoção.
  O resumo do ERP do app mostrava o estado do canal.
- **Site:** lista de itens (enviar o item a um chat e "Notificar agora"), atribuição de custódia permanente em lote,
  login (estado do robô), custódia (`views/tool_custody.py`), movimentos (juntar retiradas) e NF (apagar a fila da
  entrada excluída).
- **Serviços:** `inventory.py` (apagar a fila ao desfazer saídas e entradas; aviso do ajuste administrativo),
  `ferramentas.py`, `tool_custody_service.py`, `entrada_report_service.py`, `operation_log_service.py`, `users.py` e
  `colaborador_exclusao.py` (desligar o cadastro do Telegram de quem sai), e `registros_de_teste.py`.
- **Compatibilidade de banco** (`schema_compat.py`): colunas de estoque baixo em `telegram_config`.
- **Painel de Sistemas e scripts de partida** (`toggle/`, `start_production.ps1`, `run_app.ps1`, `run_publico.py`):
  variáveis do Telegram ao ligar o GALINT.
- **Migrações antigas** (`migrations/versions`): permissões de retirada e cadastro pelo Telegram, preferências e
  roteador. As revisões continuam na cadeia, mas sem mexer em Telegram.

## 7. Banco de dados

Situação em 21/12/2026, antes da remoção:

| Tabela | Linhas | Conteúdo |
|---|---|---|
| `telegram_config` | 1 | token do robô, ligado, horários do alerta (16:20; sábado 11:00), estoque baixo |
| `telegram_users` | 6 | pessoa ↔ chat, todos desativados desde 01/12 |
| `telegram_notification_preferences` | 6 | preferências por tipo de aviso |
| `telegram_conversations` | 2 | cadastros pela conversa |
| `telegram_groups` | 0 | grupos (nunca usado) |
| `telegram_notifications` | 41.417 | histórico de envios |
| `telegram_outbox` | 40.605 | fila de saída (40.598 enviadas, 7 falhas) |
| `notification_router_config` | 1 | colunas `telegram_*`, canal padrão e disjuntor |

As tabelas `telegram_*` tinham chaves estrangeiras para `saidas`, `entradas`, `inventario_eventos` e `usuarios`.
Depois que o GALINT sem o Telegram foi religado, elas e as colunas do Telegram no roteador foram apagadas, com cópia
de segurança antes (seção 10).

## 8. Variáveis de ambiente que existiam

`GALINT_TELEGRAM_ATIVO`, `GALINT_TELEGRAM_POLLING`, `GALINT_TELEGRAM_KEEP_WEBHOOK`, `GALINT_TELEGRAM_STARTUP_GREETING`,
`GALINT_TELEGRAM_STARTUP_BROADCAST_MODE`, `GALINT_TELEGRAM_OUTBOX_ENABLED`, `GALINT_TELEGRAM_OUTBOX_MAX_ATTEMPTS`,
`GALINT_TELEGRAM_OUTBOX_BASE_DELAY_SECONDS`, `GALINT_TELEGRAM_OUTBOX_MAX_DELAY_SECONDS`,
`GALINT_TELEGRAM_OUTBOX_DEDUPE_WINDOW_SECONDS`, `GALINT_TELEGRAM_OUTBOX_ACCELERATE_ON_RECOVERY`,
`GALINT_TELEGRAM_RETRY_FAILED`, `GALINT_TELEGRAM_RETRY_MAX_ATTEMPTS`, `GALINT_TELEGRAM_RETRY_WITHIN_HOURS`,
`GALINT_TELEGRAM_NOTIFY_INVENTORY_ADJUSTMENTS`, `TELEGRAM_BOT_TOKEN` e `TELEGRAM_SCANNER_BARCODE`. O `.env` de produção
não tinha nenhuma delas: o token ficava no banco.

## 9. Problemas que o Telegram deu

- **Saudação a cada religada:** até 24/11/2026, testes que criavam o app mandaram a saudação 14 vezes a 6 pessoas.
- **Avisos repetidos:** em 01/12/2026, duas religadas na mesma janela de 4 h geraram 12 alertas de custódia iguais.
- **Webhook dependente de endereço público:** precisava do ngrok, com endereço que mudava a cada religada.
- **Ninguém olhava o Telegram:** os avisos passaram a ser feitos no app (faixa na tela, sino com número e push).
- **Tamanho:** um arquivo de 12.800 linhas, o maior do sistema (auditoria de 24/09/2026), com caracteres de BOM e cópias
  `.bak` esquecidas.
- **Dependência da internet:** fila, disjuntor e vigia existiam só para contornar quedas do Telegram.

## 10. A remoção (21/12/2026)

- **Código:** os módulos `telegram_*`, `barcode_photo_processor`, `visual_item_identifier` (identificação de item pela
  foto mandada no chat), `notification_template_service` (modelos HTML das mensagens) e `action_logger` (registro em
  `log/actions.log`, usado só pela saudação e pela fila), as telas, os modelos do banco, as chamadas espalhadas pelo
  sistema, as rotas, o agendador, as variáveis de partida, as dependências `pyTelegramBotAPI` e `zxing-cpp`, 62 scripts de
  `scripts/` e da raiz, os testes e os documentos (incluindo os da pasta `docs/comunicacao`).
- **Telas:** saíram o botão Alertar (e o alerta agrupado) da ficha do colaborador, a aba **Sugestões para Compra** do
  modal Intenções de Retirada (as sugestões nasciam só da foto mandada ao robô; havia 2 no banco, as duas aguardando
  confirmação do próprio usuário) e a rota "Notificar agora" do item.
- **Migrações:** as revisões que mexiam nas tabelas do Telegram ficaram vazias, com o mesmo número, para não quebrar a
  cadeia; a `f8b1d9c2a6e4` cria `notification_router_config` só com as colunas do 🔔.
- **Avisos:** ficou só o 🔔 do app e do site (`GalintNotifyService`, com push). O roteador manda tudo para ele, para quem
  fez o movimento e para os administradores (os "cadastros ativos do Telegram" deixaram de existir como destinatários).
  As devoluções que só avisavam pelo Telegram (`/devolver`, `/devolver_material` no ramo da ferramenta e
  `/devolver_multipla_materiais`, esta com um aviso só para a leva) e a atribuição de ferramenta em lote pela lista de
  itens passaram a avisar pelo 🔔.
- **Limpeza de histórico das 03:00 (achado da remoção):** o agendador tinha um job que, toda madrugada, apagava saídas,
  entradas, eventos de inventário, mensagens do chat e outras tabelas com mais de 180 dias, tudo numa transação só. Ele
  nunca apagou nada porque falhava toda noite: a primeira trava eram as chaves de `telegram_notifications` e
  `telegram_outbox`, que apontavam para as saídas e os eventos antigos. Sem o Telegram, as saídas passariam e a transação
  ainda cairia nas entradas antigas ligadas a documento fiscal e ao financeiro (101 das 355). Ou seja: bastaria essas
  entradas perderem o vínculo para sumirem, de uma vez, cerca de 2.547 saídas, 355 entradas e 953 eventos (o histórico
  existe desde 11/12/2025). O job saiu junto, com o script `scripts/run_cleanup_now.py`, e um teste segura que ele não
  volte.
- **O que existia só no Telegram e não foi levado para o app:** o alerta de devolução da custódia diária (8h, 12h e
  16h), os avisos de estoque baixo, os menus e relatórios do robô, a retirada e o cadastro pelo chat, o aviso de quebra e
  de reparo, o relatório da entrada mandado ao chat e o botão "Notificar agora". O bom dia e o fim de expediente já
  estavam no app desde 02/12.
- **ngrok:** nenhum ngrok rodava ou estava instalado no PC. O túnel ativo é o `cloudflared` (tarefa "GALINT - tunel",
  galint-almoxarifado.com.br), que não tem relação com o Telegram e continua. Do ngrok saíram:
  - o arquivo `ngrok_SENHAS.txt`, com códigos de recuperação da conta, que estava versionado desde 20/02/2026. Ele
    continua no histórico do git, então esses códigos devem ser gerados de novo no site do ngrok;
  - o `@expo/ngrok` do app, usado só pelo modo "tunnel" do Expo em desenvolvimento.
- **App (galint-mobile):** só comentários e documentos, a dependência `@expo/ngrok` e o modo túnel do
  `run_expo_node20.ps1`. Nada mudou no APK.
- **Painel de Sistemas:** a cópia instalada em `%LOCALAPPDATA%` ainda define `GALINT_TELEGRAM_POLLING` e
  `GALINT_TELEGRAM_KEEP_WEBHOOK` ao ligar o GALINT. Não tem efeito (o código não lê mais), e some na próxima instalação do
  painel a partir de `toggle/`.
- **Banco:** as tabelas e colunas só podem ser apagadas depois de religar o GALINT com o código novo (o processo antigo
  ainda as lê). Antes de apagar, cópia de segurança em `instance/backups/telegram_removido_2026-12-21.sql` no D:, com
  uma segunda cópia no C:. Saem as tabelas `telegram_config`, `telegram_users`, `telegram_notification_preferences`,
  `telegram_conversations`, `telegram_groups`, `telegram_notifications` e `telegram_outbox`, e as colunas
  `default_channel`, `telegram_*` e `circuit_*` de `notification_router_config`. Os arquivos
  `instance/telegram_polling_offset.txt`, `instance/telegram_retry_attempts.json`, `instance/telegram_runtime_status.json`
  e `log/actions.log` do D: vão para a mesma pasta de cópia.
