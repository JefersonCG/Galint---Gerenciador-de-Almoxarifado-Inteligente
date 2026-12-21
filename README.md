# GALINT

GALINT é o Gerenciador de Almoxarifado Inteligente: uma plataforma de operação, rastreabilidade, auditoria e decisão para estoque, compras, documentos fiscais, custódia de ferramentas, automações e integração mobile.

Hoje o sistema reúne quatro frentes principais no mesmo produto:

- operação diária do almoxarifado com entradas, saídas, devoluções e saldo consolidado
- rastreabilidade de item, lote, validade, embalagem, documento fiscal e histórico financeiro
- governança operacional com relatórios, alertas, auditoria e painéis analíticos
- avisos no sino do site e do app, geração de PDFs/XLSX e aplicativo mobile

> Última atualização documentada: [21/12/2026](#atualização-de-21122026-avisos-só-pelo-sino-do-site-e-do-app): avisos só pelo sino do site e do app. Antes, [02/12/2026](#atualização-de-02122026-lançamentos-e-dashboard-na-cor-do-menu): Lançamentos e Dashboard na cor do menu, relógio, saídas de hoje, ranking, custódia de altura igual e baixa mais rápida. Antes, [01/12/2026](#atualização-de-01122026-páginas-leves-ferramentas-numa-página-e-app-280): Sobre enxuto, Assistente e Rede fora, Backup e ConversionEngine em abas, Ferramentas numa página e app 2.8.0 (compartilhar pelos Avisos, Avisos por dia, cor junto com o site).

## Mapa detalhado do produto

O repositório principal já não representa apenas uma aplicação web simples. Ele concentra um ecossistema com múltiplos módulos, páginas especializadas e dois aplicativos satélites separados.

### Aplicação web principal

A aplicação Flask é o núcleo do GALINT e cobre as áreas abaixo.

#### Dashboard

- consolida KPIs do almoxarifado
- mostra alertas operacionais e leituras rápidas de saúde do estoque
- funciona como centro de navegação da operação
- expõe cards de projeção por consumo, perdas/avarias e degradação de ferramentas
- calcula consumo somente para materiais, excluindo ferramentas que retornam ao estoque

Arquivos principais:

- `galint_flask/templates/dashboard/index.html`
- `galint_flask/views/dashboard.py`
- `galint_flask/services/analytics_service.py`

### Analytics e projeções operacionais

- projeção de zeragem de estoque por tendência linear com base no histórico de saídas
- alerta de perdas e avarias futuras por padrão de quebra/avaria recente
- indicador de degradação de ferramentas com base no uso acumulado em relação ao estoque atual
- regra de negócio aplicada para remover ferramentas do consumo de materiais, já que elas são custodiadas e devolvidas ao almoxarifado

Essa camada analítica fica alinhada com a regra de operação do GALINT: ferramentas não são tratadas como material consumido, mas sim como ativo em custódia com retorno ao estoque.

#### Lançamentos

- entrada de materiais
- saída operacional
- devoluções e cenários correlatos
- validações de quantidade, unidade e integridade da movimentação

Arquivos principais:

- `galint_flask/templates/movements/index.html`
- `galint_flask/templates/movements/entrada.html`
- `galint_flask/templates/movements/saida.html`
- `galint_flask/views/movements.py`

#### Estoque e itens cadastrados

- cadastro e edição completa de itens
- formulário com abas técnicas, financeiras e documentais
- listagem por categoria com cards operacionais
- assistente rápido de imagem direto no card do item
- modal de apoio para foto via URL, upload e pré-visualização
- cálculo e visão de valor de estoque

Arquivos principais:

- `galint_flask/templates/inventory/list.html`
- `galint_flask/templates/inventory/form.html`
- `galint_flask/templates/inventory/form_tabs.html`
- `galint_flask/templates/inventory/stock_value.html`
- `galint_flask/views/inventory.py`

#### Documentos fiscais

- registro e consulta de NFs, cupons e documentos relacionados
- ajuda contextual por campo e por ação
- inclusão assistida de item em NF
- filtro por período, fornecedor e tipo documental
- fechamento operacional de compras por janela temporal

Arquivos principais:

- `galint_flask/templates/nf/index.html`
- `galint_flask/views/nf.py`

#### Laboratório de lojas

- análise comparativa de compras
- apoio à leitura de fornecedores, preços e documentos
- espaço operacional de inspeção e cruzamento de dados de aquisição

Arquivos principais:

- `galint_flask/templates/inventory/suppliers_lab.html`
- `galint_flask/views/inventory.py`

#### Fornecedores e financeiro

- cadastro mestre de fornecedores
- apoio por CNPJ
- vínculo de fornecedor, documento, chave de acesso e datas ao item
- sincronização com histórico financeiro
- visão de compra e reposição no estoque

Arquivos principais:

- `galint_flask/templates/config/fornecedores.html`
- `galint_flask/services/finance_service.py`
- `galint_flask/views/inventory.py`

#### Ferramentas, custódia e reparos

- custódia temporária e permanente
- relatórios por tipo de custódia
- detalhe do responsável e histórico da ferramenta
- baixa em lote por múltipla seleção no dashboard e na ficha do colaborador
- reaproveitamento de foto por matrícula para leitura operacional
- acompanhamento de itens em reparo

Arquivos principais:

- `galint_flask/templates/tool_custody/index.html`
- `galint_flask/templates/tool_custody/detail.html`
- `galint_flask/templates/tool_custody/reports.html`
- `galint_flask/templates/reparo/list.html`
- `galint_flask/templates/reparo/detalhes.html`
- `galint_flask/views/tool_custody.py`
- `galint_flask/views/reparo.py`

#### Inventário de materiais

- área específica para leitura e operação de materiais
- fluxo dedicado para itens avariados

Arquivos principais:

- `galint_flask/templates/inventario_materiais/index.html`
- `galint_flask/templates/inventario_materiais/avariados.html`
- `galint_flask/views/inventario_materiais.py`

#### Relatórios e auditoria

- relatórios gerais e por item
- percentual de movimentos
- PDFs e XLSX para operação, auditoria e prestação de contas

#### XLS Relatório de Escopo e análise para venda

O botão `XLS Relatório de Escopo`, na tela de Itens cadastrados, gera o relatório executivo do estoque e agrega uma visão de apoio para análise de itens que podem ser vendidos sem substituir o controle normal do almoxarifado.

- `Fotografia Contabil`: primeira aba do arquivo, com quadro de corte do almoxarifado na data do download, totais financeiros, itens com saldo, alertas, movimentações e resumo por categoria para apoio a auditoria.
- `Detalhamento`: mantém uma lista enxuta para análise operacional, sem as colunas intermediárias de unidade/fator de preço, preço base, valores de estoque/reposição, menor externo e economia potencial.
- `Unidade medida`: coluna editável da aba `Detalhamento` com lista de opções padronizadas.
- `Situação (Manter/Excesso)`: coluna da aba `Detalhamento` com validação de lista. O padrão é `Manter`; ao trocar para `Excesso`, o item passa a alimentar a análise de venda.
- `Analise P Venda`: aba compatível com Excel para a visão solicitada como "Análise P/Venda"; a coluna `Usa no condomínio? (SIM/NÃO)` fica antes dos valores de mercado e `Nota fiscal/origem do valor` fica no final da tabela.
- Espelhamento de excesso: o XLS usa uma coluna auxiliar oculta para numerar itens marcados como `Excesso` e alimentar a aba `Analise P Venda` com fórmulas simples de `INDEX`/`MATCH`.
- `Marcas e Cobertura`: não é gerada neste XLS para manter o arquivo focado na análise de estoque e venda.
- Preço de pacote/lote: quando o saldo interno está em unidades, metros, litros ou quilos, o relatório só multiplica por preço unitário base. Se o preço bruto vier de pacote/caixa/fardo/saco com fator confiável, o XLS divide pelo fator antes de totalizar; sem fator confiável, o valor fica bloqueado/sinalizado para não inflar a fotografia contábil.
- `Qtd. para vender`: calculada por fórmula como saldo atual menos `Qtd. para manter`, sem aceitar resultado negativo.
- `Valor estimado de venda`: calculado por fórmula como `Qtd. para vender` multiplicada pelo `Valor unitário de mercado`.
- `Usa no condomínio? (SIM/NÃO)`: campo com validação de lista para apoiar a decisão de venda.

Fluxo recomendado: clicar em `XLS Relatório de Escopo`, revisar a aba `Detalhamento`, marcar como `Excesso` apenas o que pode sair do estoque, preencher quantidade mínima a manter e valor de mercado, e então usar a aba `Analise P Venda` como visão filtrada dos itens vendáveis.

Arquivos principais:

- `galint_flask/templates/reports/index.html`
- `galint_flask/templates/reports/by_item.html`
- `galint_flask/templates/reports/percentual_movimentos.html`
- `galint_flask/views/reports.py`

#### Usuários

- cadastro de usuários
- histórico e permissões
- foto do usuário vinculada à matrícula, com reaproveitamento no login
- apoio à rastreabilidade operacional por colaborador

Arquivos principais:

- `galint_flask/templates/users/list.html`
- `galint_flask/templates/users/form.html`
- `galint_flask/templates/users/history.html`
- `galint_flask/views/users.py`

#### Painel web mobile

- governança dos usuários e dispositivos Android
- heartbeat, versões APK, score de operabilidade e auditoria
- bloqueio, desbloqueio e logout forçado de usuários mobile
- administração de recursos e rollout operacional

Arquivos principais:

- `galint_flask/templates/mobile_panel/dashboard.html`
- `galint_flask/templates/mobile_panel/devices.html`
- `galint_flask/templates/mobile_panel/features.html`
- `galint_flask/templates/mobile_panel/versions.html`
- `galint_flask/templates/mobile_panel/audit.html`
- `galint_flask/views/mobile_panel.py`

#### Configurações administrativas

- backup
- rede
- empresa
- branding do login com imagem de fundo e imagem do card
- relatórios administrativos
- notificações
- mecanismo de conversão
- páginas de atualização e apoio técnico

Arquivos principais:

- `galint_flask/templates/config.html`
- `galint_flask/templates/config_backup.html`
- `galint_flask/templates/config_rede.html`
- `galint_flask/templates/config_notifications.html`
- `galint_flask/templates/config_conversionengine.html`
- `galint_flask/templates/config/empresa.html`
- `galint_flask/templates/config/relatorios.html`
- `galint_flask/templates/updates/index.html`
- `galint_flask/views/config.py`
- `galint_flask/views/pages.py`
- `galint_flask/views/updates.py`

### GALINT Mobile

Pasta:

- `galint-mobile`

Papel no ecossistema:

- levar operação do almoxarifado para o campo
- permitir uso em celular para retirada, devolução, consulta e rotinas operacionais conforme permissão
- gerar e compartilhar relatórios mobile
- integrar-se ao backend Flask por API REST

Capacidades centrais já documentadas no projeto:

- login e autenticação contra o backend
- estoque com filtros por categoria
- retirada e devolução em campo
- relatórios diários e mensais em PDF e XLSX
- compartilhamento nativo
- integração com o painel web mobile para governança do parque instalado

Documentos úteis:

- `galint-mobile/README.md`
- `PAINEL_WEB_MOBILE.md`
- `BUILD_APK_v1.3.0_INSTRUCOES.md`
- `GUIA_REPLICACAO_APK.md`

### GALINT Notify

Pasta:

- `galint-notify`

Papel no ecossistema:

- funcionar como app separado de notificações, inbox, consulta e relatórios
- manter um fluxo informacional separado do app operacional principal

Capacidades centrais:

- login em endpoints próprios de notify
- registro de push token
- inbox persistente no backend
- marcação de leitura
- download e compartilhamento de relatórios
- apoio à consulta sem misturar esse app com cadastros e lançamentos operacionais

Documentos úteis:

- `galint-notify/README.md`
- `GALINT_NOTIFICATION_APP_VIABILIDADE.md`

### ConversionEngine

O mecanismo de conversão é um módulo técnico central do projeto atual.

Responsabilidades:

- analisar dumps SQL, ZIPs e bases SQLite
- calcular compatibilidade com o schema-alvo do GALINT
- gerar pacote técnico para homologação e auditoria
- liberar implantação direta apenas em cenários seguros para PostgreSQL

Arquivos e docs principais:

- `galint_flask/templates/config_conversionengine.html`
- `galint_flask/views/pages.py`
- `CONVERSIONENGINE.md`

### Estrutura documental já existente no workspace

Além deste README, o projeto já possui documentação complementar importante:

- `CONVERSIONENGINE.md`
- `PAINEL_WEB_MOBILE.md`
- `GALINT_NOTIFICATION_APP_VIABILIDADE.md`
- `README_PLANO_EVOLUCAO_GALINT.md`
- `PLANO_IMPLANTACAO_BACKUP_GALINT.md`
- `README_BACKUP_COMPLETO_CONVERSIONENGINE.md`
- `SISTEMA_REPAROS_README.md`
- `README_PERCENTUAL_MOVIMENTOS.md`
- `FINANCEIRO_VALOR_DE_ESTOQUE.md`
- `RASTREABILIDADE_IMPLEMENTACAO.md`
- `APLICACAO_EM_OUTRA_MAQUINA.md`

## O que o GALINT é hoje

O núcleo do sistema continua sendo Flask + PostgreSQL, mas o produto deixou de ser apenas um cadastro de estoque. Ele agora cobre o fluxo completo de abastecimento e controle:

- dashboard operacional com KPIs reais do almoxarifado, alertas de estoque, distribuição por categoria e feeds vivos
- cadastro e edição de itens com abas técnicas, laboratoriais, financeiras e rastreabilidade completa
- nova estrutura robusta para entradas por NF, cupom ou documento, preservando compatibilidade com dados legados
- cadastro mestre de fornecedores com consulta por CNPJ, pesquisa rápida e reutilização em múltiplos fluxos
- financeiro vinculado ao item, com fornecedor, documento, chave de acesso, datas de emissão e recebimento
- controle de custódia de ferramentas com distinção entre empréstimo temporário e custódia permanente
- avisos no sino do site e do app (com push no celular) para eventos operacionais e pendências
- relatórios exportáveis em PDF e XLSX para operação, auditoria e acompanhamento gerencial
- app mobile em galint-mobile para extensão do ecossistema GALINT

## Principais capacidades

### Estoque e operação

- cadastro de itens com marca, categoria, unidade, embalagem, foto e observações
- movimentações de entrada, saída e devolução
- cálculo operacional de saldo por embalagem e equivalente interno
- suporte a unidades dinâmicas como rolo, pacote, caixa e lata
- bloqueios e validações para evitar inconsistência em edição de item

### Documentos de entrada

- fluxo estruturado para registrar entradas por NF ou cupom sem corromper o histórico legado
- persistência de empresa, CNPJ, número do documento, chave de acesso, data de emissão e data de recebimento
- autocomplete por número de NF com preenchimento de dados da empresa
- itens da NF digitáveis com autocomplete e reaproveitamento de cadastros existentes

### Fornecedores e financeiro

- página moderna de fornecedores com formulário assistido por CNPJ
- botão Cadastrar fornecedor no menu Estoque
- modal inicial no cadastro de novo item para verificar se o fornecedor já existe
- pesquisa e seleção de fornecedor antes do cadastro do item
- preenchimento automático da aba Financeiro ao escolher fornecedor
- histórico financeiro sincronizado com metadados documentais do item

### Custódia, alertas e auditoria

- custódia permanente e empréstimo temporário de ferramentas
- relatórios separados por tipo de custódia
- feed de saídas recentes no dashboard
- painel de ferramentas em custódia com atualização em tempo real
- seleção múltipla e baixa em lote no feed do dashboard
- seleção múltipla e baixa em lote na tela detalhada do funcionário
- alertas visuais no dashboard para devolução pendente: atenção em amarelo a partir de 16h40 e alerta crítico em vermelho após 17h

### Atualizações recentes do ciclo atual

- tela de Documentos Fiscais ampliada com ajuda contextual por campo, visual mais guiado para operação e suporte a leitura rápida dos botões principais
- controle por período nas compras, com janela filtrável, indicadores por fornecedor e fechamento operacional do ciclo documental
- inclusão assistida de item em NF para reduzir retrabalho durante o vínculo entre documento fiscal e catálogo já existente
- cards de categoria do estoque com assistente rápido de imagem, permitindo buscar, pré-visualizar e aplicar foto do item sem abrir a tela completa de edição
- modal de apoio para foto do item reduzido e adaptado para fluxo operacional mais curto dentro da listagem
- README principal consolidado com regras canônicas de entrada, conversão, saldo, embalagem, custódia, branding e ambiente para evitar regressão semântica
- login dark hero consolidado com branding configurável, imagem do card redonda e troca automática para foto do usuário quando a matrícula possuir imagem vinculada
- tela de usuários ampliada com upload e remoção de foto por matrícula, sem criar uma segunda fonte paralela de avatar
- feed de custódia do dashboard revisado para suportar múltipla seleção, botão Selecionar todas/Limpar seleção, baixa em lote e contenção de textos longos dentro dos cards
- tela detalhada da custódia revisada com múltipla seleção para ferramentas temporárias, confirmação única de baixa em lote e preview dos itens selecionados no modal

## Regras canônicas para entrada, cálculo, conversão e processamento

Esta seção existe para evitar que o sistema volte a errar semântica de entrada, saldo, embalagem, valor financeiro ou projeção física.

Se houver dúvida entre uma leitura antiga, um comportamento legado e o que o sistema deve fazer hoje, esta é a ordem correta de interpretação:

1. o saldo autoritativo nasce no ledger
2. a unidade autoritativa é a unidade canônica do item
3. embalagem é forma operacional de entrada e leitura, não fonte independente de verdade
4. valor financeiro só pode ler saldo reconciliado
5. telas, APIs e relatórios devem consumir projeções do backend, não recalcular saldo no frontend

### Fonte de verdade do estoque

Regra central:

- o único saldo autoritativo deve ser a soma de `StockMovement.quantity_base` na unidade canônica do item

Tudo o que aparece na interface deve derivar dessa base:

- `StockBalance` como cache
- `estoque_embalagens` e `estoque_unidades_soltas` como projeção física operacional
- `saldo_display` como formatação de leitura
- valor financeiro como leitura sobre saldo reconciliado

### Fluxo canônico de uma entrada de item

Toda entrada correta precisa passar mentalmente por esta sequência:

1. o operador informa quantidade e unidade operacional de entrada
2. o sistema resolve a unidade canônica do item
3. o motor de conversão transforma a quantidade operacional em `quantity_base`
4. o movimento é gravado no ledger
5. o cache de saldo é atualizado a partir do ledger
6. a projeção física de embalagem é recalculada a partir do saldo canônico
7. a interface recebe apenas a leitura já reconciliada no backend

Exemplos corretos:

- 1 lata de massa corrida 25 kg entra como 25 kg na base
- 1 rolo de 50 m entra como 50 m na base
- 1 pacote com 1000 unidades entra como 1000 un na base

O erro histórico que o projeto não pode repetir é tratar lata, pacote, caixa, balde, saco, fardo, bombona ou rolo como unidade autoritativa do saldo quando eles são apenas embalagem ou unidade operacional.

### Semântica oficial dos campos de embalagem

Os campos abaixo não podem mais ser reinterpretados de forma livre:

- `unidades_por_embalagem`: quantidade interna contida em uma embalagem fechada
- `estoque_embalagens`: quantidade de embalagens fechadas
- `estoque_unidades_soltas`: resto fracionado de uma embalagem já aberta

Isso significa:

- o saldo base não deve ser promovido diretamente para `estoque_embalagens`
- a decomposição correta sempre parte do saldo canônico em unidade base
- a UI deve explicar embalagem como conteúdo e contagem física, não como fonte paralela de saldo

### Regras especiais para jogos, kits e conjuntos

Itens com descrição e semântica de `JOGO`, `KIT` ou `CONJUNTO` não devem reutilizar a lógica de embalagem como se fossem estoque fracionável comum.

Regra operacional consolidada:

- para jogos, kits e conjuntos de ferramentas, `unidades_por_embalagem` representa composição interna, não unidade de saldo
- esses itens devem convergir para `Unidade` como semântica de estoque
- metadata de embalagem não deve inflar o saldo desses itens durante backfill, dual-write ou leitura

### Como o valor financeiro deve ser calculado

Regra consolidada:

- `valor_estoque_*_total = saldo_fisico_total × preco_*_unitario`

E atenção:

- `preco_*_unitario` é o preço da unidade interna do item
- não é preço por pacote, caixa, lata, saco ou outra embalagem operacional
- se o saldo estiver semanticamente errado, o valor financeiro também ficará errado

### Regras inegociáveis para nunca mais errarmos nisso

Estas regras são obrigatórias em qualquer correção futura:

- nenhum `StockMovement` novo pode ser gravado com unidade base de embalagem
- nenhum cálculo financeiro pode usar saldo não reconciliado
- nenhuma tela deve remontar saldo físico por conta própria no frontend
- nenhum ajuste pode alinhar apenas uma camada deixando ledger, cache e projeção física divergentes
- nenhum item embalado deve aceitar operação sem unidade canônica resolvida
- nenhum fluxo paralelo deve gravar estoque fora do writer central

### Arquivos que concentram essa lógica

- `galint_flask/services/inventory.py`
- `galint_flask/services/inventory_engine.py`
- `galint_flask/services/balance_provider.py`
- `galint_flask/services/embalagem_service.py`
- `galint_flask/services/unit_conversion_engine.py`
- `galint_flask/services/legacy_stock_normalizer.py`
- `galint_flask/models.py`

Para o desenho arquitetural completo do tema, a referência canônica detalhada é [README_ESTOQUE_UNIFICADO.md](README_ESTOQUE_UNIFICADO.md).

## O que foi corrigido para impedir regressão semântica

As correções recentes consolidaram alguns pontos que antes ficavam espalhados entre tela, legado, cache e heurística.

### Embalagem e saldo físico

- itens embalados deixaram de promover saldo base diretamente para contagem de embalagens
- a decomposição do saldo em embalagens fechadas e unidades soltas precisa sempre usar o fator correto de embalagem
- a recomposição operacional deve partir do saldo reconciliado do ledger

### Cutover, dual-write e cache

- o cutover deve gravar `result.ledger_balance` em `StockBalance.quantity_base`
- reutilizar cache antigo sem reconstrução pode preservar saldo físico corrompido
- quando necessário, a reconstrução segura deve partir da soma dos movimentos, não do read-model físico já inflado

### Documentos de entrada, NF e vínculo com item

- o fluxo de entrada documental foi estabilizado para manter fornecedor, número do documento, chave de acesso, datas de emissão e recebimento vinculados ao item e ao histórico financeiro
- a inclusão assistida de item em NF existe para reduzir retrabalho e diminuir divergência entre catálogo, documento e lançamento operacional
- o objetivo da entrada não é apenas somar saldo; é preservar rastreabilidade documental e semântica correta de unidade

## Custódia de ferramentas: estado atual consolidado

O módulo de custódia passou a trabalhar com leitura operacional mais forte e menos dependente de ação unitária isolada.

### O que mudou no dashboard

- o feed por colaborador agora aceita múltipla seleção na custódia diária
- cada clique alterna seleção da ferramenta
- existe atalho de `Selecionar todas` e `Limpar seleção`
- o botão principal executa baixa em lote de forma sequencial
- se parte da operação falhar, apenas as falhas permanecem selecionadas para nova tentativa
- os cards receberam reforço de `min-width` e `overflow-wrap` para impedir vazamento de textos longos

### O que mudou na tela detalhada do colaborador

- a coluna de custódia temporária agora permite selecionar vários cards
- a baixa em lote abre um modal único com preview do conjunto selecionado
- as ações unitárias continuam existindo, mas o fluxo de lote passou a ser o padrão mais rápido para operação diária

### Arquivos principais da custódia recente

- `galint_flask/templates/dashboard/index.html`
- `galint_flask/templates/tool_custody/detail.html`
- `galint_flask/views/tool_custody.py`
- `galint_flask/services/tool_custody_service.py`

## Login, branding e foto de usuário

O login deixou de ser apenas uma tela estática e passou a ter dois níveis de personalização.

### Branding global do login

Hoje o sistema já suporta:

- fundo configurável da página de login
- imagem configurável do card do login
- persistência de branding via configuração administrativa da empresa

### Foto de usuário vinculada à matrícula

Além do branding global, o sistema agora suporta:

- upload de foto no cadastro de usuários
- remoção da foto atual sem criar outro cadastro paralelo de avatar
- reaproveitamento da mesma foto por matrícula no login
- fallback automático para a imagem global do card quando a matrícula não tiver foto
- imagem do card do login em formato redondo para acomodar tanto branding quanto foto de pessoa

Decisão importante de arquitetura:

- a foto do usuário não criou uma nova coluna obrigatória no banco
- o sistema reaproveita o armazenamento por matrícula já usado em contexto operacional
- isso evita duas fontes de verdade para a imagem da mesma pessoa

Arquivos principais:

- `galint_flask/templates/auth/login.html`
- `galint_flask/templates/users/form.html`
- `galint_flask/views/auth.py`
- `galint_flask/views/users.py`
- `galint_flask/services/users.py`
- `galint_flask/services/tool_custody_service.py`

## Ambiente, execução local e armadilhas conhecidas

Estas observações precisam ficar no README principal porque já causaram erro real em runtime.

### Flask sem reloader automático

- `app.py` sobe o servidor com `use_reloader=False`
- mudança em rota Python, blueprint, guard global ou lógica de serviço não entra sozinha no processo já em execução
- se uma rota nova parecer inexistente ou se um comportamento antigo persistir, reinicie manualmente o `python.exe app.py`

### Hierarquia de `.env`

- o projeto carrega `.env` e `.env.local` com prioridade para a raiz do projeto
- use `.env.local` para credenciais específicas por máquina
- isso evita herdar configuração errada de pastas acima no Windows

### Background services em diagnósticos

- para smoke tests e diagnósticos read-only, prefira `GALINT_DISABLE_BACKGROUND_SERVICES=true`
- isso evita scheduler e side effects de startup durante verificação local

### Templates base e JavaScript de páginas filhas

- `galint_flask/templates/base.html` precisa renderizar `{% block scripts %}{% endblock %}` perto do fim do `body`
- sem isso, a página pode abrir, mas perde o JavaScript inline da tela filha e o operador enxerga comportamento aparentemente aleatório em botões, uploads e bindings

### Data e hora

- datas e horas exibidas ao usuário devem usar `TimeService.now_local()` no backend
- evitar `new Date().toISOString().slice(0, 10)` no frontend, porque esse atalho usa UTC e pode adiantar o dia no Windows UTC-3

### Experiência e interface

- identidade visual unificada como Gerenciador de Almoxarifado Inteligente
- páginas críticas com cards modernos, leitura rápida e foco operacional
- menu lateral reorganizado para refletir o fluxo real de uso
- formulários orientados por contexto, com menos retrabalho manual

## Arquitetura resumida

### Backend

- Flask
- SQLAlchemy
- Alembic / Flask-Migrate
- PostgreSQL

### Frontend

- Jinja2
- Bootstrap
- JavaScript vanilla

### Integrações e apoio

- geração de PDF e XLSX
- build mobile em galint-mobile

## Estruturas importantes do domínio

Alguns blocos passaram a ser centrais na arquitetura atual:

- Item
- FinanceLedgerEntry
- FinanceSupplier
- FinanceSupplierPreference
- DocumentoEntradaEstoque
- DocumentoEntradaEstoqueItem

Essas estruturas permitem coexistência entre legado e modelo novo, mantendo o sistema utilizável durante a evolução do banco e dos fluxos.

## Fluxos mais importantes do produto

### 1. Cadastro de novo item

- o usuário inicia o item
- o sistema pergunta primeiro se já existe fornecedor cadastrado
- se existir, a aba Financeiro já nasce parcialmente preenchida
- o item pode guardar documento, chave de acesso e datas relevantes

### 2. Entrada por NF ou cupom

- o usuário informa a NF
- o sistema tenta autocomplete dos dados da empresa
- os itens podem ser vinculados ao catálogo atual
- o documento fica rastreável no item e no histórico financeiro

### 3. Operação diária do estoque

- entradas, saídas e devoluções atualizam saldo
- o dashboard expõe quantidade operacional, alertas e distribuição por categoria
- relatórios podem ser gerados para acompanhamento e auditoria

### 4. Ferramentas em custódia

- a retirada pode ser temporária ou permanente
- empréstimos temporários entram em monitoramento
- alertas e relatórios são disparados conforme regra operacional
- no dashboard, cards de custódia já atrasados pulsam em vermelho; antes disso, a interface sobe o nível de atenção por horário de fechamento operacional

## Arquivos e áreas relevantes

- galint_flask/templates/dashboard/index.html: dashboard principal
- galint_flask/templates/inventory/form.html: cadastro e edição de item
- galint_flask/templates/inventory/list.html: listagem de itens e cards de categoria
- galint_flask/templates/config/fornecedores.html: cadastro mestre de fornecedores
- galint_flask/views/inventory.py: rotas do fluxo de item e integração com financeiro
- galint_flask/services/inventory.py: regras principais do estoque
- galint_flask/services/finance_service.py: histórico e integração financeira
- galint_flask/models.py: modelos persistentes
- migrations/versions: evolução do schema
- galint-mobile: aplicação mobile do ecossistema
- galint_flask/services/nf_leitura_service.py e galint_flask/services/nf_ocr.py: Ler NF (leitura, separação de várias NFs, NF repetida, lançamento)
- galint_flask/services/saida_dobrada.py: saída contada duas vezes no razão (diagnóstico e correção)
- galint_flask/services/itens_zerados.py: modal de itens zerados
- galint_flask/services/unidade_da_linha.py: unidade da linha da NF no "Corrigir"
- galint_flask/services/busca_visual.py e busca_visual/: "Será que temos!?" (DINOv2 + OpenCLIP)
- galint_flask/static/js/rascunho-form.js: rascunho automático das páginas de cadastro

## Banco e migrations

O projeto usa Alembic para evolução do schema. As mudanças recentes reforçaram a persistência documental no item e no histórico financeiro, incluindo:

- chave de acesso
- data de emissão do documento
- data de recebimento do documento

Essa linha evolutiva foi desenhada para ser segura em ambiente com dados legados e múltiplas iterações de banco.

## Execução local

### Pré-requisitos

- Python 3.x
- PostgreSQL configurado
- ambiente virtual criado em .venv

### Subida da aplicação

No workspace atual, o projeto já possui task para iniciar o servidor Flask com as variáveis de ambiente esperadas. Também é possível executar diretamente o app pela venv.

Exemplo:

```powershell
.\.venv\Scripts\python.exe app.py
```

Observação importante:

- o projeto roda com `use_reloader=False`; qualquer mudança em rotas Python, blueprints ou templates carregados por uma instância antiga pode exigir restart manual do Flask para refletir o código atual

## Atualização de 21/12/2026 (avisos só pelo sino do site e do app)

Pedido do usuário: remover do GALINT o canal de mensagens antigo inteiro (páginas, scripts, algoritmos, arquivos) e usar só o sistema de avisos do APK. Ficou apenas o dossiê de como ele funcionava: [docs/historico](docs/historico/).

| Área | O que mudou | Vale |
| --- | --- | --- |
| Avisos | O roteador entrega só no 🔔 (com push). As devoluções pelo app (`/devolver`, `/devolver_material` de ferramenta e `/devolver_multipla_materiais`) e a atribuição em lote, que só avisavam pelo canal antigo, passaram a avisar no 🔔 | religar |
| Agendador | Saíram os alertas, a fila e a **limpeza de histórico das 03:00**, que tentava apagar saídas, entradas e eventos com mais de 180 dias (só não apagou porque falhava toda noite nas chaves estrangeiras) | religar |
| Telas | Saíram o botão Alertar da ficha do colaborador, a aba Sugestões para Compra das Intenções de Retirada e o Notificar agora | religar |
| Banco | Tabelas e colunas antigas são apagadas depois de religar, com cópia de segurança antes | depois |

## Atualização de 09/12/2026 (Equipe em cards por setor)

Pedido do usuário com o print da aba Equipe: "crie cards elaborados para os setores e dentro dos cards os funcionários".

| Área | O que mudou | Vale |
| --- | --- | --- |
| Ferramentas › Equipe | Cada setor é um card: avatar do setor, quantas pessoas e quantas com ferramenta, **valor em posse** em destaque, ferramentas, permanentes, diárias e pendências, e uma barra de quantas pessoas estão com pendência, com diária, só com permanente e sem ferramenta (mesmas cores do anel do avatar, com a legenda em texto). Dentro, um card por pessoa: avatar com o anel da situação, nome, matrícula, função, perfil, permanentes, diárias, pendências, valor, último movimento e as ações. O card do setor abre e fecha (lembrado no navegador); o card da pessoa abre a ficha (Ctrl+clique em outra aba). O título da coluna que ordenava virou **Ordenar** (nome, pendências, ferramentas, valor, movimento), que vale para as pessoas e para os setores | religar |

Busca, setor, situação, perfil, os números do alto, ex-funcionários e o destaque depois do Salvar do cadastro continuam iguais. Arquivo: `templates/ferramentas/_equipe.html`. Testes: `tests/test_equipe_avatares.py` (a pessoa já vem dentro do card do setor dela). Suíte em 09/12: 454 passed, 2 skipped.

## Atualização de 07/12/2026 (colaborador com fotos, pizzas, modal, PDF completo e Excel com abas)

Pedido do usuário com o print da ficha de um colaborador (abas Ferramentas, Movimentos e Cadastro).

| Área | O que mudou | Vale |
| --- | --- | --- |
| Página do colaborador | Foto de cada ferramenta na aba Ferramentas; cartão com duas pizzas (as que mais usou e as que mais perde e quebra); abas novas **Custódia diária** (todas as diárias, em posse primeiro, atrasadas, média e maior prazo, as que mais ficam em atraso) e **Perdas** (perdidas e quebradas com foto, motivo, data e valor) | religar |
| Ferramentas › Custódia Diária | Clicar no colaborador abre um **modal** (Ctrl+clique abre a ficha): bolsa e kit, custódia diária, permanente, perdas e quebras, todos com valor, e as duas pizzas; botões PDF e Abrir ficha (rota `/ferramentas/custodia/colaborador/<matrícula>/resumo`) | religar |
| PDF completo | `/ferramentas/custodia.pdf` individual (`?matricula=`) e coletivo: cartões de KPI, pizzas (no coletivo, também quem mais perde), mais e menos usadas com foto e percentual, movimento por ferramenta, perdidas e quebradas por ferramenta, mais atrasadas na diária, valores por mês e as listas com foto. Sai pelo botão "Completo (fotos e gráficos)" nos modais de período (ficha e página Ferramentas) e pelo PDF da aba | religar |
| Excel com abas | `/ferramentas/custodia.xlsx` (só administrador), coletivo ou individual (`?matricula=`), com o mesmo período. Coletivo: abas **Coletivo**, **Colaboradores** (o nome leva à aba da pessoa), **Em posse**, **Perdas e quebras**, **Meses** (com gráfico retirado × perdido), **Histórico** (com filtro) e **uma aba por colaborador** (ex-funcionário por último, aba vermelha). Individual: a aba da pessoa, Meses e Histórico. Cada painel tem cartões, estimativas, roscas e a tabela de uso com foto em miniatura, % do uso, % acumulado, **classe de uso** (A · Alto uso até 80% das retiradas, B · Uso médio até 95%, C · Baixo uso), retiradas por mês e previsão de 12 meses, perdas e perdas previstas em R$. Percentuais, totais e estimativas são fórmulas; os limites da classe e os dias do mês ficam em azul sobre amarelo e podem ser mudados. Botão **Excel** nos modais de período, na barra da aba Custódia e no modal do colaborador | religar |

Excel em `services/custodia_xlsx.py` (openpyxl): `totais` e `estatisticas` são os mesmos da aba e do PDF; os dados das roscas ficam nas colunas X:Y ocultas, puxados das tabelas por fórmula (oculto para não sair na impressão; a área de impressão do openpyxl o Excel 2010 ignora). Conferido no Excel 2010: 438 fórmulas no coletivo e 184 no individual, 0 erros.

Cálculo em `services/custodia_ferramentas.py`: `estatisticas` (retirada conta pela data dela; devolução, perda e quebra pela data do desfecho; atraso = diária com mais de 30 dias), `fatias` (5 maiores com cor fixa, o resto em "Outras") e `resumo_diaria`; `carregar(matricula=)` lê só a pessoa. Pizza em SVG feita no servidor: `templates/ferramentas/_graficos.html`.

**Perda por retirada (decidido em 07/12/2026):** cada perda ou quebra fecha só a retirada dela. Exemplo do usuário: pega o ponteiro no dia 7, devolve no dia 14, pega de novo, perde, recebe outro do estoque e perde de novo: são duas perdas, com datas e locais diferentes. Antes, um registro de perda fechava todas as retiradas abertas da mesma ferramenta da pessoa (com duas iguais abertas, a perda contava duas vezes e a outra sumia da ficha). Regra em `tool_custody_service` (`dono_da_perda`, `evento_que_fecha`, `retirada_devolvida_depois`): a perda vale para a retirada gravada nela (`saida:<id>` ou `retirada_ferramenta:<id>`; cópia de saída vale pela saída) ou, no registro antigo sem vínculo, para a última saída antes dela; a retirada do módulo fechada pelo registro da perda não conta como devolução das outras; devolução e reparo fecham como antes. Usada pela ficha, custódia, PDF, Excel, kit (`central_kits_service`), registro de devolução e de perda, e a quantidade em posse do estoque (`inventory`). Perda registrada numa retirada do módulo agora aparece como PERDIDA (antes saía DEVOLVIDA).

Testes: `tests/test_colaborador_graficos.py` (12), `tests/test_custodia_xlsx.py` (6) e `tests/test_perda_por_retirada.py` (5). Suíte em 07/12: 399 passed, 2 skipped. `test_pdf_with_several_nfs_becomes_one_reading_per_nf` falhou em rodadas anteriores também sem estas mudanças e passou nesta: parece instável, sem relação com a custódia.

## Atualização de 02/12/2026 (Lançamentos e Dashboard na cor do menu)

Pedido do usuário com prints da página de Lançamentos e do Dashboard.

| Área | O que mudou | Vale |
| --- | --- | --- |
| Lançamentos | Formulário só aparece pronto (sem o menu de dentro piscando); sem molduras nem fundo nas laterais (`js/lancamentos-embutido.js` marca a página embutida no `<head>`); cartões na cor do menu lateral e campos num tom dela (`css/lancamentos.css`, nas 4 abas); aba escolhida na cor de destaque | religar |
| Dashboard | Sem o título abaixo do topo; relógio num cartão transparente com o calendário do mês (ícone, assunto e cor de cada mês, lista única em `views/dashboard.py`); saem Registros de entradas e Alertas de estoque; entram Saídas de hoje (ao vivo, com ontem) e Quem mais retira material (ranking do mês sem ferramentas, passando 1º, 2º…; `services/dashboard_destaques.py`, rota `/painel/destaques`) | religar |
| Dashboard | Cartões, Distribuição por categoria, Ferramentas em Custódia e o modal de baixa na cor do menu (`css/dashboard.css`); Distribuição por categoria atualiza sozinha a cada minuto (`dashboard/_categorias_palco.html`, rota `/painel/categorias`) | religar |
| Ferramentas em Custódia | Cartões todos da mesma altura (galeria fixa com setas e pontinhos até 8, textos numa linha) | religar |
| Baixa de ferramenta | Mais rápida: o push para os celulares sai em segundo plano (`GalintNotifyService._send_push_sem_esperar`); o modal fecha assim que a baixa dá certo | religar |

**Pedidos anotados e ainda não feitos:**
- menu lateral sem "Setor Almoxarifado"; botão ☰ que recolhe o menu para o topo; foto do usuário no topo com o menu do usuário;
- Usuários no padrão novo (responsivo, pensando no app);
- Estoque: avaliar e remover a Central de Operações; Projeção de compras, Editor de Etiquetas, Categorias e Grupos de itens no padrão da Documentos Fiscais; ícones e contador de Itens cadastrados; conferir contagem de embalagem × unidade;
- Central Analítica e Financeiro no padrão novo, e **auditoria dos valores** (investido = atual + consumido; ex.: Material Elétrico com consumido de R$ 786.999,98 contra investido de R$ 142.140,94), alinhando XLS e PDF. Precisa do banco real (backup da outra máquina).

Testes: `tests/test_dashboard_destaques.py`. Suíte em 02/12: 253 passed, 1 skipped; `test_pdf_with_several_nfs_becomes_one_reading_per_nf` continua falhando de vez em quando (igual ao código anterior).

## Atualização de 01/12/2026 (páginas leves, Ferramentas numa página e app 2.8.0)

Pedido do usuário: Sobre "o máximo lúcida e direta", Assistente fora do sistema, Rede fora das configurações, Backup e ConversionEngine numa página com abas, Ferramentas (kits, auditoria e reparo) numa página só, tudo no design da página de Documentos Fiscais, leve e seguindo a Aparência; nos Avisos do app, compartilhar de novo a saída, retirada ou devolução e procurar pelo dia; e o app mudar de cor junto com o site.

### Resumo

| Área | O que mudou | Vale |
| --- | --- | --- |
| Assistente | Saiu do menu e do `base.html` (o aviso que ele ligava nem existia mais) | religar |
| Configurações | Rede fora: rotas 404 e links somem (`modulos_em_espera.py`) | religar |
| Backup e ConversionEngine | Uma entrada no menu, duas abas (`config/_abas_dados.html`), padrão claro (`galint-dados.css`); os `id` dos scripts são os mesmos | religar |
| Sobre | De 1.170 linhas escuras para cinco abas curtas: O GALINT, Categorias, Projeção, Documentos, Documentação | religar |
| Ferramentas | Uma página, `/ferramentas/`, com abas Colaboradores (Central de Kits + Auditar Ferramentas pela matrícula), Em reparo e Perdas e quebras (`services/ferramentas_painel.py`). Os endereços antigos levam para lá com os filtros; detalhes de kit, custódia e reparo continuam onde estavam | religar |
| Documentação | `/documentacao/central-kits`, `/documentacao/percentual-movimentos` e a ajuda do ConversionEngine davam 404 desde 08/05 (arquivos foram para `docs/operacao/`) | religar |
| Avisos (servidor) | `GET /api/mobile/notifications/inbox?data=AAAA-MM-DD` e `GET /api/mobile/notifications/inbox/<id>/compartilhar` (mensagem dos registros, com a hora do movimento) | religar |
| App 2.8.0 (código 43) | Botão Compartilhar nos avisos de saída, retirada e devolução; Avisos por dia e busca; a cor acompanha a Aparência sem fechar o app | APK |

**Peças novas de `galint-form.css`:** `gf-stats` (faixa de números), `gf-chip`, `gf-note`, `gf-panel-head`, `gf-toolbar`, `gf-details`.

**Páginas que ainda ficaram escuras** (varredura com o Edge em 01/12, % da área de conteúdo com fundo escuro):
- **Quase inteiras:** Documentação, Central de Operações, Painel Espelho, Central Analítica e relatórios, Usuários, Fornecedores, Guia de unidades dinâmicas, Resumo Mensal (início), Registro de Saída, Devolução e Saída fracionada (`/movimentos/*/page`), Categorias.
- **Em parte:** Editor de Etiquetas, Financeiro e Consumo, Retirada de Ferramentas, Relatórios de Ferramentas, Laboratório de Lojas, `/backups/`.
- **Detalhes com código (não varridos pela tela):** a custódia do colaborador (`tool_custody/detail.html`) é escura; kit e reparo têm pouco escuro.

Testes: `tests/test_paginas_01122026.py` e `tests/test_avisos_compartilhar.py`. Suíte em 01/12: 251 passed, 1 skipped. O `test_pdf_with_several_nfs_becomes_one_reading_per_nf` falha de vez em quando também no código anterior (2 em 6 rodadas).

## Atualização de 27/11/2026

Tudo o que mudou neste dia no servidor e no app (galint-mobile 2.6.0 → 2.7.0). Cada linha traz o pedido ou o erro que originou a mudança. O detalhe do app está em `galint-mobile/CHANGELOG.md`. Valem as mesmas regras de 26/11: Python, rotas e banco só depois de religar; templates na hora.

### Resumo

| Área | O que mudou | Commit | Vale |
| --- | --- | --- | --- |
| Ler NF | Lê a NFC-e (cupom eletrônico da Obramax/BMB) e casa as linhas com o que já entrou com a mesma NF | 9ab5a2a0 | religar |
| Estoque | CORRIGIR da saída em dobro: origem cabia em 20 caracteres e o modal mostrava "0 → 432" | 204d33af | religar |
| App 2.6.0 | Retirada e pesquisa de material por voz (🎤): código ditado, "20 amperes", "fio de 2 e meio", abreviações | app 9fae526 | APK |
| App 2.6.1 | Comandos de voz: "retirada lâmpada bolbo 9w kian 6 unidades" abre a Retirada com o item e a quantidade; toque no item dá Retirada, Devolução ou Alteração | app c81fef9 | APK |
| App 2.6.2 | Quem retira e o local ditos no comando ("retirada por Gláucia de 5 papel toalhas para local das áreas comuns"); "5 pacotes ou 5 unidades?" | app 132b65d | APK |
| Custódia | Comando "custódia" no app e rota `GET /api/mobile/custodia` (com quem está cada ferramenta, mesma conta da página Custódia) | 024e0d56, app 132b65d | religar + APK |
| Devolução no app | Tela Devolução sem o painel da custódia do dia; "Concluir" volta para onde a devolução começou (abria a Devolução por cima da tela inicial) | app 132b65d | APK |
| Devolução no app | Recusa diz o motivo: "Já devolvida: a última retirada (1 unidade, ISAQUE GABRIEL, 07/08/2026) voltou em 04/09/2026."; devolução por outra pessoa abate a retirada de quem retirou | 024e0d56 | religar |
| Plantão | Usuários: "Plantão __ às __" (07:00–19:00 já ligado para quem tem "App só de retirada"); login do app só dentro do plantão; token vence no fim; todo pedido depois do fim é recusado | 5c4344ae | religar |
| Login do app | Pelo nome, sem acento ("isaias" = ISAÍAS); nome → senha → digital para quem tem plantão; app sai sozinho às 19h | 5c4344ae, app 994b829 | religar + APK |
| App 2.7.1 e 2.7.2 | 🎤 na câmera ("Mais um item" → Falar). A escuta própria da 2.7.1 (modal "Ouvindo…") foi rejeitada pelo usuário e a 2.7.2 voltou à janela do Google | app 5f8a479, b101e99 | APK |

### Plantão e login pelo nome (5c4344ae, app 2.7.0)

Pedido do usuário, para os celulares da supervisão e da zeladoria: "o login dele seja pelo primeiro nome… todos eles são plantonista 12 por 36, pegam de 07h às 19h; sempre que encerrar essa carga horária o sistema deslogará o usuário, para ninguém usar o usuário dele".

**Onde fica cada parte:**
- **Regra:** `galint_flask/services/plantao.py`.
  - Há 30 min de folga antes do início.
  - Plantão que vira a noite ("19:00" às "07:00") também vale.
  - Campo vazio = sem plantão.
- **Colunas:** `usuarios.plantao_inicio` / `plantao_fim`, criadas pelo `schema_compat` ao religar. Na criação, recebem 07:00–19:00 uma vez para RAPHAEL, ISAÍAS, FELIPE e ANDERSON.

**O que acontece no login e no uso:**
- **Login:** fora do plantão, `POST /api/mobile/login` responde "Fora do seu plantão (07h às 19h).".
- **Dentro do plantão:**
  - o token (JWT) e a sessão vencem no fim do plantão;
  - o app recebe `plantao.ate` e sai sozinho nessa hora.
- **Depois do fim:** `token_required` e `mobile_login_required` respondem "Plantão encerrado.", mesmo com o app aberto ou desatualizado.
- **Nome no login:** primeiro o nome inteiro, depois o primeiro nome, depois o trecho, sem diferença de acento. Dois iguais (JÚLIO) pedem o nome completo.
- **Digital (app 2.7.0), para quem tem plantão:**
  - confirma a senha;
  - sem leitor, entra direto;
  - o cofre "Entrar com digital" é apagado, porque o celular é dividido.

Testes: `tests/test_mobile_plantao_login.py`, `tests/test_mobile_custodia.py` e `tests/test_mobile_return_fraction.py`. Suíte em 27/11: 181 passed, 1 skipped.

## Atualização de 26/11/2026

Tudo o que mudou neste dia no site, no servidor e no app (galint-mobile 2.4.1 → 2.5.2). Cada parte traz:
- o pedido ou o erro que originou a mudança;
- como funciona e onde está o código;
- quando passa a valer.

**Quando cada tipo de mudança vale:**
- **Python, rotas e banco:** só depois de religar o GALINT (o servidor roda sem reloader).
- **Templates, CSS e JavaScript:** valem na hora. O Jinja relê o template, e o Mako usa `filesystem_checks=True`.

### Resumo

| Área | O que mudou | Commit | Vale |
| --- | --- | --- | --- |
| Ler NF | "Já no estoque": a linha da NF documenta a entrada antiga em vez de somar de novo | 26ff7c64 | religar |
| Ler NF | O nome da NF fica na NF; o item segue com o nome do GALINT | aa905642 | religar |
| Ler NF | NF repetida não entra de novo: aviso "Já consta no sistema" | f5db5a98, b605cfc3 | religar |
| Ler NF | PDF com várias NFs é lido inteiro e separado em NFs individuais | d2c0c2b9 | religar |
| Documentos Fiscais | Unidade da linha escolhida no "Corrigir" (FARDO = 24 UN) | 0289cabd | religar |
| Documentos Fiscais | "+ ADICIONAR" no Registro: vários itens na mesma NF | f0b1ab6a | religar |
| Cadastro de itens | Rascunho automático no Registro, no Conferir e na página do item | dc14a08b | na hora |
| Estoque | Entrada e devolução não são mais barradas por saldo negativo | 0289cabd | religar |
| Estoque | Saída contada duas vezes: diagnóstico e correção manual, item a item | 0289cabd | religar |
| Itens | Botão "ITENS ZERADOS"; zerados fora da busca e das categorias | 0289cabd | religar |
| Saída (site) | Total de cada colaborador em vermelho; nome e matrícula em verde | 90da731b | na hora |
| Usuários | Marca "App só de retirada" | f46d7a1d | religar |
| Busca visual | "Será que temos!?" (DINOv2 + OpenCLIP) | 19d2c1f6, f46d7a1d | religar |
| App | 2.4.1, 2.5.0, 2.5.1 e 2.5.2 (ver abaixo) | galint-mobile | publicado em `instance/apks` |

O GALINT foi religado às 16h32. Tudo acima já vale, menos a separação de PDF com várias NFs (d2c0c2b9), que vale no próximo religar.

### Ler NF

**"Já no estoque" (26ff7c64)**
- **Origem:** muitas NFs só chegaram em PDF agora, e os produtos delas tinham entrado antes sem NF.
- **Na conferência:** cada linha mostra o saldo do item e as entradas sem NF (entrada antiga, NOTA INTERNA ou ajuste). Vem escolhida sozinha a de mesma quantidade.
- **Ao lançar:** a linha da NF fica ligada àquela entrada e não soma de novo.
- **Código:** `entradas_anteriores` e `lancar_leitura` em `services/nf_leitura_service.py`.

**Nome na NF × nome no GALINT (aa905642)**
- **Onde o nome da NF fica:** em `entrada_documento_itens.descricao_nf` e `codigo_nf`.
- **Onde aparece:** Documentos Fiscais e "Última compra" mostram "na NF: …".
- **Limpeza do nome:** `services/nome_na_nf.py` tira o "- EAN … - Cód. Forn …" que o PDF junta ao nome.

**NF repetida (f5db5a98, b605cfc3)**
- **Origem:** um PDF enviado de novo, para testar, virou uma 2ª "arquivada" da NF 28498.
- **Mesmo arquivo** (mesmo tamanho e SHA-256 de uma leitura não descartada): é recusado no envio, com aviso em vermelho.
- **Outro arquivo da mesma NF:** depois da leitura vira status `duplicada` ("Já consta no sistema"). Isso acontece quando o documento já tem arquivo guardado, ou quando outra leitura tem o mesmo número e o mesmo fornecedor (CNPJ; sem CNPJ, nome; sem nome, total).
- **NF que existe no GALINT sem arquivo:** continua virando a NF física, uma vez.
- **Cópias guardadas pela regra antiga:** ao abrir a lista, a 2ª NF física do mesmo documento vira `duplicada`. A leitura lançada nunca muda.

**Várias NFs num PDF (d2c0c2b9)**
- **Origem:** o arquivo "19.11 - MERCADO LIVRE R$ 955,12.pdf" junta 8 NFs da AC Milan (28494 a 28501, 1 fardo de bambu cada), e só a 28498 tinha entrado.
- **No envio (PDF com texto):** `nf_ocr.split_pdf_by_access_key` acha a chave de acesso de cada página. Cada NF vira uma leitura com o seu pedaço do PDF, com o nome "<arquivo> · NF <número>.pdf".
  - A NF cujo documento já tem arquivo fica de fora, com o aviso.
  - Reenviar o mesmo PDF traz só as NFs que faltam.
- **Na leitura (PDF escaneado):** `nf_ocr.read_and_parse_nfs` lê todas as páginas e agrupa pelas chaves. A leitura fica com a 1ª NF, e cada outra vira uma leitura nova, já lida (sem OCR de novo).
- **Limite de páginas:** `MAX_PAGES` subiu de 12 para 60.

### Documentos Fiscais

**Unidade da linha no "Corrigir" (0289cabd)**
- **Origem:** a NF 28498 estava em Erro, e o "Corrigir" não deixava trocar a unidade da linha.
- **Como fica:** cada linha mostra as unidades do item ("FARDO (24 UN)", "UNIDADE"), com a conta ao vivo.
- **Ao trocar:** `services/unidade_da_linha.py` refaz a quantidade base e o preço. O total da NF fica, e o unitário sai dele.
- **Linha já processada:** não troca de unidade.

**"+ ADICIONAR" no Registro (f0b1ab6a)**
- **Ao clicar:** registra o item da tela e volta ao Registro com a mesma NF preenchida: modo, número, emissão, recebimento, CNPJ e chave.
- **Lista "NESTA NF":** mostra os itens já lançados e o total.
- **Como funciona:** o cabeçalho volta pela sessão (`nf_registro_continuar`).
- **Registrar:** continua encerrando a NF.

### Rascunho automático das páginas de cadastro (dc14a08b)

- **Pedido do usuário:** "quando estiver cadastrando itens, a página se auto recuperar de onde parou" (navegador fechado ou PC desligado).
- **Código:** `static/js/rascunho-form.js` (`GalintRascunho.ligar(form, { chave, ignorar, coletarExtra, antesDeRestaurar })`).
- **Como guarda:**
  - em `localStorage` (`galint.rascunho.v1:<página>`), a cada mudança e quando a aba fecha;
  - só depois da primeira mexida;
  - arquivo, senha, botões e campos ocultos ficam de fora.
- **Ao reabrir:** devolve tudo (com `input`/`change`, para a página refazer as contas) e mostra "RASCUNHO RESTAURADO · DESCARTAR". Uma lista que carrega depois (como "Já no estoque") recebe o valor quando a opção aparece.
- **Depois do envio:**
  - com aviso vermelho na página seguinte (erro), o rascunho volta;
  - sem ele, some;
  - envio segurado pela confirmação da prova real não conta.
- **Validade:** 3 dias.
- **Ligado em:**
  - Registro (`nf-registro`): o item volta por `GalintNfSelecionarItem`, que carrega os dados do item antes dos outros campos;
  - Conferir do Ler NF (`nf-conferir-<leitura>`);
  - página do item (`item-<código>`).
- **Testado** no Chrome sem janela, em 14 casos.

### Estoque: entrada com saldo negativo e saída contada duas vezes

**Entrada com saldo negativo (0289cabd)**
- **Antes:** `inventory_engine._register_movement` recusava qualquer operação que terminasse negativa, inclusive a entrada, que só melhora o saldo.
- **Origem:** a NF 28498 (1 fardo de bambu) ficou em "Erro: Saldo insuficiente" com o saldo em −432.
- **Agora:** só o que tira do estoque esbarra no saldo.

**Saída contada duas vezes (`services/saida_dobrada.py`)**
- **Causa:** a reconstrução do razão a partir da tabela antiga `saidas` gravou de novo saídas que já estavam no razão. Elas têm `metadata_json.source = "ledger_backfill"`, `reference_type = "saida"` e hora local; a original é do motor, em UTC, 3 h depois.
- **Par:** mesma quantidade e mesmo número de saída, ou mesmo horário com 3 h de fuso.
- **Compensada:** existe um ajuste de conferência depois do par; ela fica de fora.
- **Medição de 26/11, só leitura:**
  - 1.821 pares em 431 itens;
  - ainda abertos em 35 itens negativos, 22 zerados e 246 com saldo positivo (3.722 un).
- **Correção:**
  - um ajuste de +quantidade com `reference_type = "correcao_saida_dobrada"` e `reference_id` igual ao movimento duplicado;
  - não apaga nada e não corrige duas vezes;
  - só administrador, item a item, pelo modal "ITENS ZERADOS", aba "SAÍDA EM DOBRO".
- **Cuidado:** não corrigir em massa os itens com saldo positivo. Uma contagem que confirmou o saldo não deixa movimento, então só quem conhece o estoque decide.

### Itens zerados (0289cabd)

- **Pedido do usuário:** os zerados ficam fora das listas da busca e se concentram num botão "Itens zerados". O "Editor de Etiquetas" ficou só no menu lateral.
- **Zerado:** saldo físico ≤ 0, fora o pré-cadastro (227 itens em 26/11).
- **Busca rápida e lista de cada categoria:** escondem os zerados. A busca mostra "N ZERADOS", que abre o modal já filtrado.
- **Modal (`GET /itens/api/zerados`, `services/itens_zerados.py`):** NF e data das últimas entradas, "+ PROJEÇÃO" (carrinho da Projeção de Compras) e a aba "SAÍDA EM DOBRO" com "saldo → saldo corrigido" e o botão CORRIGIR.
- **Antes de religar:** a lista sai da própria página, sem as NFs.

### Saída do site: total por colaborador (90da731b)

- **Onde:** `templates_mako/movements/saida.mako` e `static/css/movements-saida.css`.
- **Cabeçalho de cada grupo (colaborador + local):** nome e matrícula com o degradê do botão "Registrar Saída" e o valor total em vermelho.
- **Total:** soma o valor de cada linha. Linha sem preço aparece como "N sem valor".

### Será que temos!? (busca visual DINOv2 + OpenCLIP)

**Fase 0 (19d2c1f6, `busca_visual/fase0_*.py`)**
- **Teste:** 985 fotos do cadastro e 200 fotos de celular simuladas, em 2 núcleos.
- **Acerto juntando os dois modelos:** 87% no 1º lugar e 97% entre os 3 primeiros. O DINOv2 sozinho acerta 79,5%; o CLIP sozinho, 70,5%.
- **Custo:** cerca de 0,6 s e 1,2 GB por foto.
- **Limiar fixo não serve:** por isso a tela mostra sempre 3 opções.
- **Busca por texto em português no CLIP:** fraca (12%) e fora.
- **Fotos repetidas:** 89 itens usam a mesma foto de outro (lista em `C:\ia-visual\fase0\parecidos.csv`).

**Serviço (`busca_visual/servico.py` + `motor.py`)**
- **Onde roda:** separado, no ambiente `C:\ia-visual\venv`, só em `127.0.0.1:5077`, sem pgvector (busca exata em memória).
- **Ligar e desligar:** o GALINT liga o serviço na primeira busca (`services/busca_visual.py`, Popen em prioridade abaixo do normal, 2 núcleos). Ele desliga sozinho depois de 20 min sem uso, para devolver a memória.
- **Índice:** `instance/busca_visual/indice.json` e `.npz` (984 fotos em 26/11), refeito só para foto nova ou mudada, a partir do `catalogo.json` que o GALINT escreve.
- **Nota de cada item:** média DINOv2/CLIP da melhor foto. Volta os 3 primeiros, e o 4º e o 5º só quando empatam com o 3º (itens com a mesma foto).
- **Foto confirmada no app:** vira referência do item (tabela `busca_visual_referencias`, arquivos em `instance/busca_visual/referencias`).
- **Rotas do app:**
  - `POST /api/mobile/sera-que-temos` (foto);
  - `GET /api/mobile/sera-que-temos/<consulta>` (pergunta de novo enquanto o serviço liga);
  - `POST /api/mobile/sera-que-temos/<consulta>/confirmar`.
- **Instalar em outra máquina:**
  1. Criar o ambiente e instalar as dependências:
     ```powershell
     py -3.10 -m venv C:\ia-visual\venv
     # torch só para processador (sem placa de vídeo):
     C:\ia-visual\venv\Scripts\python.exe -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu
     C:\ia-visual\venv\Scripts\python.exe -m pip install -r busca_visual\requirements.txt
     ```
     Ou apontar `GALINT_BUSCA_VISUAL_PYTHON` para o Python que tem torch, transformers e open_clip.
  2. Montar o índice uma vez (cerca de 16 min para mil fotos):
     ```powershell
     C:\ia-visual\venv\Scripts\python.exe busca_visual\servico.py --dados "<instance>\busca_visual" --indexar
     ```
- **Memória:** com o serviço ligado, um PC de 8 GB fica no limite. O recomendado é 16 GB.

### Usuários: "App só de retirada" (f46d7a1d)

- **Coluna:** `usuarios.app_so_retirada`, com a caixa em Usuários e a etiqueta "App só retirada" na lista.
- **Como nasceu:** o `schema_compat` cria a coluna e, uma vez, a liga para RAPHAEL, ISAÍAS (supervisores), FELIPE e ANDERSON (zeladores). Eles usam o celular da supervisão e da zeladoria.
- **No app:** a marca vai no login (`app_so_retirada`). Quem já estava logado precisa entrar de novo.
- **Não decidir pelo setor:** o setor SUPERVISOR também tem outras pessoas.

### App (galint-mobile)

- **2.4.1 (código 26):** a devolução reconhece ferramenta, fracionado ou unitário (`GET /api/mobile/devolucao/tipo/<codigo>`). Lata pela metade usa os botões ¼ ½ ¾ 1.
- **2.5.0 (código 27):**
  - **Retirada única para todos:** a tela da Fila. "Dar saída" com um item sai direto; "Mais um item" guarda e lê o próximo. O campo busca por código ou nome, sem os zerados.
  - **Devolução em botão próprio:** leitura de código mais baixa de várias ferramentas da custódia do dia.
  - **Será que temos!?:** no ☰ de todos, com contorno na cor do sistema.
  - **App só de retirada:** três botões na tela inicial (Retirada, Devolução, Será que temos!?) e menu sem Painel, Configurações e "Atualizar a base agora".
  - **Menu ☰:** sem textos explicativos.
  - **Avisos:** ficam lidos ao abrir a tela.
  - **Base do celular:** lista inteira a cada 10 min (a pergunta "o que mudou?" continua a cada 15 s).
  - **WhatsApp:** saída de vários itens numa mensagem só, com a foto de cada item (`GalintShare.shareManyToWhatsApp`, `ACTION_SEND_MULTIPLE`).
- **2.5.1 (código 28):** no "Será que temos!?", ao tirar a foto há vibração, flash e ampulheta. Depois a imagem congela e uma tartaruga anda na trilha enquanto procura.
- **2.5.2 (código 29):** formulários limpos depois de registrar saída e devolução.
  - A Retirada não guarda mais o local e a pessoa.
  - O "Concluir" da devolução volta para a tela Devolução.
  - A seleção da custódia é limpa.
- **Onde fica o APK:**
  - `D:\Jeferson dos Santos\Projetos\GALINT 08.04.2026\instance\apks\`: os celulares se atualizam por aqui;
  - `galint-mobile\build-output\`: cópia no workspace.
  - Detalhes no `galint-mobile/CHANGELOG.md`.

### Rotas e banco novos

| Tipo | Nome | Para quê |
| --- | --- | --- |
| Rota | `GET /itens/api/zerados` | Modal de itens zerados e saídas em dobro |
| Rota | `POST /itens/api/<codigo>/corrigir-saida-dobrada` | Corrigir a saída contada duas vezes (administrador) |
| Rota | `GET /nf/leitura/estoque/<codigo>` | Saldo e entradas sem NF na conferência |
| Rota | `GET /api/mobile/devolucao/tipo/<codigo>` | Como o item volta na devolução do app |
| Rota | `POST/GET /api/mobile/sera-que-temos…` | Busca visual do app |
| Coluna | `usuarios.app_so_retirada` | App só de retirada |
| Coluna | `entrada_documento_itens.descricao_nf`, `codigo_nf` | Nome do produto na NF |
| Tabela | `busca_visual_referencias` | Fotos confirmadas no "Será que temos!?" |
| Valor | `nf_leituras.status = 'duplicada'` | NF que já consta no sistema |
| Valor | `stock_movements.reference_type = 'correcao_saida_dobrada'` | Ajuste que desfaz a saída em dobro |

As colunas entram pelo `schema_compat` e a tabela pelo `create_all`, os dois ao religar.

### Testes

**Arquivos novos ou ampliados:**
- `tests/test_saida_dobrada_e_unidade.py`
- `tests/test_sera_que_temos.py`
- `tests/test_nf_leitura_ja_no_estoque.py`
- `tests/test_mobile_return_fraction.py`
- `tests/test_nf_nome_na_nf.py`
- `tests/test_nf_leitura_flow.py`: NF repetida, PDF com várias NFs, PDF escaneado.

**Apoio:** `tests/danfe_sample.py` gera DANFE com outro número (`build_danfe_pdf(numero)`).

**Resultado:** 162 testes passam e 1 é pulado. Os testes não tocam o banco de produção nem disparam a saudação de religar.

### Pendências deixadas para o usuário

- **Religar o GALINT:** para valer a separação de PDF com várias NFs (d2c0c2b9).
- **Bambu (NFs 28494 a 28501):**
  1. reenviar o PDF no Ler NF e conferir e lançar as 7 NFs que faltam;
  2. em "ITENS ZERADOS", aba "SAÍDA EM DOBRO", clicar em CORRIGIR no bambu: o saldo vai de −408 para 24, e com as 7 NFs fica em 192.
- **Saídas em dobro abertas em itens com saldo positivo:** decidir item a item.
- **Será que temos!?:**
  - medir o acerto com fotos reais em `C:\ia-visual\fotos_teste` (o nome do arquivo começa pelo código do item);
  - avaliar 16 GB de RAM.
- **WhatsApp com várias fotos:** ainda não foi testado num celular.
- **Gitea:** feito. Tudo foi enviado em 26/11/2026 ao GitHub (`origin`) e ao Gitea (`http://127.0.0.1:3000/JEFERSON-CG/galint.git`): GALINT no ramo `master` e app no ramo `sync/mobile-docs-20260415`.

## Implantações recentes

O ciclo mais recente concentrou mudanças visuais, operacionais e de governança em áreas críticas do sistema.

- novo módulo ConversionEngine em Configurações, com visual dark, staging isolado por job, upload de SQL/ZIP/SQLite, score de compatibilidade, telemetria em tempo real, barra de progresso, pacote técnico e opção de download ou implantação direta da nova base quando a origem estiver apta ao pipeline PostgreSQL
- tela fiscal expandida com ajuda contextual, filtro e fechamento por período, além de inclusão assistida de item em NF
- estoque por categoria expandido com assistente rápido de imagem diretamente nos cards dos itens
- pipeline oficial de restauração blindado para o ConversionEngine, com bloqueio temporário de acessos durante restore, drenagem de conexões PostgreSQL, timeouts desativados no subprocesso de restore e reparo idempotente de colunas críticas após a implantação
- dashboard com cards operacionais refinados para leitura rápida de financeiro e fornecedores
- reforço no bloqueio de campos financeiros na edição de item depois do primeiro salvamento
- páginas de auditoria de ferramentas, reparos, detalhes do funcionário e detalhes do reparo com visual dark padronizado
- suporte a foto do funcionário em custódia e reaproveitamento de foto do item na tela de reparo
- sidebar Mako legada reescrita para não perder menus em páginas antigas do fluxo de lançamentos
- páginas administrativas Backup, Rede, Empresa, Relatórios e Atualizações migradas para o padrão visual dark em abas
- fluxos de Materiais Comuns, Ferramentas e Fracionados revisados por dentro, com containers dark e leitura operacional melhorada
- Painel Mobile elevado a centro de controle, com KPIs, diagnóstico de operabilidade, leitura de Android e APK, bloqueio de usuário, logout forçado e edição de nome, cargo, setor e senha

## Como replicar este pacote

Existe uma observação prática importante neste workspace:

- a pasta `galint-mobile` está tratada como repositório Git separado
- o vínculo dela com o repositório principal ainda não está completamente normalizado por `.gitmodules`
- para replicação fiel em outra máquina, consultar também o documento [APLICACAO_EM_OUTRA_MAQUINA.md](APLICACAO_EM_OUTRA_MAQUINA.md)

### 1. Preparar ambiente

- garantir Python e PostgreSQL ativos no ambiente local
- criar ou reutilizar a venv em .venv
- instalar dependências do projeto

### 2. Subir o servidor

- usar a task existente Run GALINT server no workspace
- ou executar manualmente:

```powershell
.\.venv\Scripts\python.exe app.py
```

### 3. Garantir disponibilidade do Painel Mobile

- o painel usa o blueprint /mobile-panel
- o acesso depende da configuração FEATURE_MOBILE_PANEL_ENABLED, que neste repositório passou a assumir True por padrão em galint_flask/config.py
- como o projeto roda com use_reloader=False, qualquer mudança em rotas Python exige restart manual do Flask

### 4. Validar os fluxos alterados

- revisar o dashboard principal
- abrir Auditoria de Ferramentas e Em Reparo
- abrir detalhes do funcionário e testar upload de foto
- acessar Backup, Rede, Empresa, Relatórios e Atualizações
- abrir Materiais Comuns, Ferramentas e Fracionados e conferir contraste dos containers dark
- acessar /mobile-panel/ com usuário administrador para validar KPIs, dispositivos e usuários mobile

### 5. Replicar o ConversionEngine

- abrir Configurações e acessar ConversionEngine pelo card ou pelo menu lateral
- garantir login com usuário administrador, porque os endpoints de job e implantação usam autenticação leve por sessão administrativa
- enviar um `.sql`, `.zip` com `.sql` ou SQLite, ou uma base `.sqlite`/`.db`; para deploy direto, preferir exportação `pg_dump` em formato plain
- acompanhar a análise pela barra de progresso, pelos KPIs e pela telemetria do job
- ao concluir:
	- usar Baixar nova base convertida para acionar o diálogo de download do Windows no navegador quando o dump estiver apto
	- usar Baixar pacote técnico para auditoria, homologação e ajustes manuais
	- usar Implantar nova base agora apenas quando o módulo liberar o deploy direto
- lembrar que origens ZIP e SQLite entram em staging e diagnóstico; o GALINT não passa a operar nativamente em MySQL ou SQLite com essa etapa
- depois de uma implantação direta, validar a aplicação e reiniciar manualmente o Flask se houver mudança recente de rotas Python, já que o projeto segue com use_reloader=False

### 6. Estrutura técnica do módulo

- serviço principal em galint_flask/services/conversion_engine.py
- rotas e downloads em galint_flask/views/pages.py
- interface dark em galint_flask/templates/config_conversionengine.html
- documentação detalhada do mecanismo em CONVERSIONENGINE.md

### 7. Como a página do ConversionEngine foi construída

- a entrada visual fica em Configurações e usa uma rota administrativa dedicada em galint_flask/views/pages.py para montar dashboard inicial, documentação em Markdown e permissões de uso
- a interface em galint_flask/templates/config_conversionengine.html foi desenhada em visual dark para combinar com o restante do painel administrativo e priorizar leitura contínua de progresso, KPIs e mensagens operacionais
- o conteúdo técnico exibido na mesma tela vem de CONVERSIONENGINE.md, convertido para HTML no servidor, para manter uma única fonte de documentação do módulo
- a análise roda em job assíncrono, preservando a interface responsiva enquanto o backend varre dumps SQL, ZIPs ou bases SQLite em staging isolado por job
- os botões de baixar SQL, baixar pacote técnico e implantar nova base apontam para endpoints separados, o que permite liberar ou bloquear cada ação conforme a compatibilidade real detectada
- a etapa de implantação direta foi ligada ao pipeline oficial de backup/restore do GALINT para evitar um restaurador paralelo com comportamento divergente
- a tela também passou a exibir aviso de manutenção durante a implantação, deixando explícito para o operador quando o sistema está temporariamente protegido para concluir o restore

## Erros corrigidos durante a implantação

- divergência entre local e remoto resolvida com cherry-pick e atualização controlada dos commits necessários
- BuildError em rotas novas corrigido após restart manual do Flask, porque o servidor não usa reloader
- rota de upload de foto de funcionário estabilizada em tool_custody após recarga do processo ativo
- menus faltando no sidebar de páginas antigas corrigidos ao reescrever o arquivo legado galint_flask/templates_mako/sidebar_layout.mako
- helper functions inseridas no lugar errado em api_mobile.py foram reposicionadas antes da validação final
- Painel Mobile deixando /mobile-panel/ em 404 corrigido ao habilitar a feature flag por padrão em galint_flask/config.py
- contraste fraco introduzido no fluxo de saídas dark foi corrigido nos estados informativos e vazios de Materiais Comuns e Fracionados
- para o ConversionEngine, a implantação foi fechada com validação de sintaxe em rotas, templates e serviço, além de teste funcional local cobrindo cenário com pacote técnico e cenário com deploy liberado
- erro de timeout de lock no PostgreSQL durante restore foi tratado com drenagem das outras sessões antes do psql e com PGOPTIONS específicos para zerar lock_timeout e statement_timeout no subprocesso de restauração
- falhas pós-restore por colunas ausentes, como entrada_documentos.chave_acesso e itens.preco_compra_chave_acesso, passaram a ser cobertas por correções idempotentes de schema aplicadas logo após a restauração
- consultas indevidas durante a restauração passaram a receber bloqueio controlado, com resposta 503 e mensagem de manutenção, para evitar novas disputas de conexão com a base em implantação
- a conexão com banco de manutenção usada para encerrar sessões foi corrigida para preservar a senha real da URI, evitando falha silenciosa por mascaramento de credencial
- a página do ConversionEngine recebeu banner explícito de manutenção para deixar claro quando a implantação já iniciou e por que parte do sistema fica temporariamente indisponível

## Observações operacionais

- o projeto mistura templates Jinja e Mako; ajustes visuais em lançamentos podem estar em galint_flask/templates_mako e não apenas em galint_flask/templates
- o Painel Mobile usa endpoints administrativos em galint_flask/views/admin_mobile.py e regras de autenticação em galint_flask/views/api_mobile.py
- se uma rota recém-criada parecer inexistente, valide primeiro se o processo Flask ativo foi reiniciado após a alteração
- o ConversionEngine agora aceita `.sql`, `.zip` com `.sql`/SQLite e `.sqlite`/`.db` para análise; a implantação direta continua restrita a artefatos PostgreSQL estruturalmente compatíveis com o GALINT
- como o servidor roda com use_reloader=False, qualquer ajuste em rotas Python, guard de manutenção ou fluxo de restore só entra em vigor depois de reiniciar manualmente o processo Flask ativo

## Documentação complementar

- [README_ESTOQUE_UNIFICADO.md](README_ESTOQUE_UNIFICADO.md): referência canônica de saldo, ledger, unidade base, embalagem, cache e cutover
- [README_PERSONALIZACAO_SAIDAS_DEVOLUCOES.md](README_PERSONALIZACAO_SAIDAS_DEVOLUCOES.md): direção de UX visual para saídas, devoluções, foto do item e futura tela espelho
- [README_CENTRAL_KITS_FERRAMENTAS.md](README_CENTRAL_KITS_FERRAMENTAS.md): desenho do módulo de kits, bolsa-chave e patrimônio de ferramentas
- [README_MENSAGERIA_CONDOMINIAL.md](README_MENSAGERIA_CONDOMINIAL.md): proposta do novo módulo condominial com modelagem relacional, enums, service transacional, migration inicial e blueprint base
- [README_PERCENTUAL_MOVIMENTOS.md](README_PERCENTUAL_MOVIMENTOS.md): detalhamento do relatório Percentual Movimentos
- [BUILD_APK_v1.3.0_INSTRUCOES.md](BUILD_APK_v1.3.0_INSTRUCOES.md): instruções de build do app
- [DB_MIGRATION.md](DB_MIGRATION.md): notas de migração de banco

## Direção atual do produto

GALINT hoje é uma plataforma operacional de almoxarifado com rastreabilidade real de entrada, fornecedor, documento e custódia. O foco deixou de ser apenas cadastrar saldo e passou a ser manter contexto, prova operacional e continuidade entre estoque, financeiro, auditoria e mobile.

