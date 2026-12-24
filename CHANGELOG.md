# Changelog - GALINT Mobile

Todas as mudanças notáveis do aplicativo GALINT Mobile serão documentadas neste arquivo.

## [2.12.1] - 2026-12-24 (código 64)

### Corrigido
- **Retirada só no botão certo.** Pedido do usuário, com os prints da Retirada e os botões riscados de vermelho: "quero
  que remova os botões marcados com X vermelho. estão retirando errado". O item marcado no Editar item do site
  (Retirada: Só embalagem / Só unidade) mostra só esse botão e já abre nele: SACO LIXO 100 LITROS e PAPEL TOALHA
  INTERFOLHAS só em Pacote, PAPEL HIGIÊNICO XANDY só em Unidade. Erro que originou: o saldo já tinha "34 pacotes + 60
  unidades" e "240 pacotes + 738 unidades", porque todo item com embalagem oferecia os dois botões. Na voz, "6
  unidades" do que sai só em pacote avisa "sai só em pacote" e não pergunta mais "pacotes ou unidades?". O GALINT
  recusa a saída que não fecha pacotes inteiros, mesmo vinda de uma versão antiga do app (`itens.sai_em`).

## [2.12.0] - 2026-12-23 (código 63)

### Novo
- **Devolução pelo nome do colaborador.** Pedido do usuário: "quando digitarmos o nome do colaborador vai aparecer a
  lista de todos os itens que ele retirou, de todos do dia e dos dias anteriores, com a opção de selecionar para entrar
  na lista de devolução, e assim dá uma devolução unica do colaborador". Na Devolução, o nome digitado (3 letras ou
  mais; cada palavra é o começo de uma palavra do nome, `utils/pessoaDigitada.js`) abre as saídas dele separadas por
  dia (HOJE, ONTEM, 21/12/2026...), de 60 em 60 com MAIS ANTIGAS, já com a seleção ligada; "Devolver N itens" leva à
  devolução de vários itens, numa confirmação e numa imagem só. Dois nomes que combinam (duas GLÁUCIAs) aparecem como
  botões. Quem não é administrador/gerente só acha a si mesmo. Rota `/api/mobile/saidas/colaborador/<matrícula>`
  (vale ao religar o GALINT; antes disso a Devolução segue com a lista de hoje).

### Corrigido
- **Quantidade da devolução de vários itens.** O campo vem com o que falta devolver só das saídas MARCADAS
  (`pendente_saida`); antes vinha a soma de todas as saídas daquele item na lista.

## [2.9.9] - 2026-12-09 (código 55)

### Novo
- **Upload NFs** (☰ e menu circular → Fiscal; administrador, "Pode alterar o estoque" ou "Pode enviar NF"). Pedido do
  usuário: "coloca o upload NFs no apk!". 📄 PDF (vários de uma vez, módulo nativo `GalintDocumento.escolherPdfs`) ou
  📷 Digitalizar; sobem um por vez com a tartaruga andando conforme o envio; embaixo, a mesma fila da página Uploads
  NFs do site (lendo, pronta para conferir, erro, já consta). Quem lê NF toca na pronta e abre o Ler NF com ela. O PDF
  compartilhado para o GALINT vai para cá quando a pessoa só pode enviar NF. Rotas `/api/mobile/nf/uploads` (GALINT
  aad3727d, vale ao religar); quem só tem "Pode enviar NF" precisa entrar de novo no app depois da religada.

### Corrigido
- **Fotos dos itens em branco.** Pedido do usuário (print da Retirada: PÁ DE PICO, PICARETA e BLOCO DE ESPUMA em
  quadrado branco, NOBREAK e BALDE com foto): "as fotos dos itens não estão aparecendo, e esses itens tem imagem". No
  servidor as fotos existem e chegam inteiras pela rede e pelo domínio; a causa no celular não ficou provada. A foto de
  item (`components/FotoItem.js`: Retirada, Devolução, painel de contagem, Saldo a conferir, Será que temos!?,
  Pré-cadastrados e Lançar entrada) não desiste mais na primeira falha: tenta de novo
  sem cache, depois pelo outro endereço do GALINT; enquanto carrega ou se nada abrir, mostra 📦 em vez do quadrado
  branco, e a falha vai ao servidor com o motivo (`/api/mobile/foto-falhou`, GALINT 2d8f4793).

## [2.9.8] - 2026-12-08 (código 54)

### Corrigido
- **Devolução repetida: a saída que já voltou fica opaca e não abre mais nada no toque.** Pedido do usuário: "fiz a
  mesma devolução de novo sem ter saído novamente. isso não pode ocorrer. se não saiu, não tem devolução. as
  devoluções, quando eram realizadas via apk, ficavam opacas e inselecionáveis... e não fica mais". A LUMINÁRIA LED
  300W do RAIMUNDO (1 un às 09:14) voltou às 09:32 e de novo às 11:06; o SENSOR DE PRESENÇA dele, o mesmo em 02/12.
  O servidor contava o pendente da vida inteira (as luminárias de outubro, instaladas, seguiam "a devolver"), então a
  linha de "Saíram hoje" não apagava; e o toque simples na linha apagada ainda abria a devolução (só o toque longo era
  barrado). Agora a linha mostra "✓ devolvido 09:32" e fica sem toque; o servidor recusa a repetida com o motivo.

### Novo
- **Saldo a conferir** (☰ e menu circular → Estoque; administrador ou "Pode alterar o estoque"). Pedido do usuário:
  "ele vai mostrar quais itens têm que ter conferência, e ao clicar vai abrir como se fosse a tela de 'toque para
  ler'". Lista do servidor com o motivo (embalagem contada como unidade, devolução repetida, negativo, cópia de 19/08,
  contagem que não fecha); o toque abre o painel de contagem da tela inicial e, gravada a contagem, o item sai.

## [2.9.7] - 2026-12-07 (código 53)

### Mudado
- **Retirada: ‹ › no card do item passam pelos itens da mesma busca.** Pedido do usuário (print da Retirada com a seta
  no canto do card): "quero que coloque uma seta de navegação do itens selecionados, ali eu passo todos os itens
  relacionados do que pedi na pesquisa, assim facilita e agiliza a escolha do item que sairá". Entram os itens com
  saldo da busca (até 50), na ordem da lista; "3/10" mostra onde se está. Leitor de código e voz não trazem as setas.

## [2.9.6] - 2026-12-07 (código 52)

### Mudado
- **Devolução de tinta, massa e outros fracionados: "Fração da embalagem" ou "Quantidade em L/Kg".** Na segunda,
  digita-se o que sobrou (ex.: 2,5 L) e o app manda a quantidade base; na primeira seguem os botões ¼ ½ ¾ 1. Vale na
  devolução de um item e na de vários ("Saíram hoje").
- **Devolução de ferramenta de outra pessoa:** a conclusão mostra "Retirado por: X | Devolvido por: Y". Quando quem
  devolve é o mesmo que retirou, não aparece nada a mais. O servidor (6693c2d6) fecha primeiro a retirada de quem
  devolve.
- Tela limpa: saiu o texto "Informe quanto sobrou e será devolvido ao estoque." (regra do usuário: sem textos
  explicativos no app).

Origem: commits 49753fb e 82ba4bd, feitos no workspace em 06/12 e integrados aqui junto com o servidor.

## [2.9.4] - 2026-12-03 (código 50)

### Mudado
- **Ícones de traço no menu circular, como os do AnyDesk.** Pedido do usuário: "faz igual ao anydesk ... TEM UM ZIP NA
  área de trabalho chamado ícones galint e dentro tem os ícones, verifica quais são os melhores e façamos uma prévia".
  - 16 ícones escolhidos do zip (Streamline Core, CC BY 4.0, créditos em assets/menu/CREDITOS.txt) no lugar dos emojis:
    Movimento (Database-Refresh), Retirada (Inbox-Tray-2), Devolução (Inbox-Tray-1), Custódia (Clipboard-Task-Person-
    In-Charge), Notas (Convert-Pdf-1), Digitalizar NF (Scanner-Bar-Code), Ler NF (Clipboard-Content-Paste-Search),
    Pré-cadastrados (Clipboard-Task-Note-Edit), Estoque (Database-Check), Início (Bar-Code), Será que temos!?
    (Database-Search), Avisos (Email-All-Stacked), Mais (Cog-1), Entrar no computador (Desktop-Lock), Relatórios
    (Database-Download), Painel (Application-Drawer).
  - Cor do ícone pelo contraste com a fatia (corDoIcone): escuro em fatia clara, branco em fatia escura; o tema muda a
    fatia e o ícone acompanha.

## [2.9.3] - 2026-12-02 (código 49)

### Mudado
- **Menu circular com submenu, em fatias, como o do AnyDesk.** Pedido do usuário (print do AnyDesk): "tem submenu, olha o
  print. o que vc acha? ... tenta".
  - Anel de dentro, em fatias, com os grupos: 🔄 Movimento (Retirada, Devolução, Custódia), 🧾 Notas (Digitalizar NF,
    Ler NF, Pré-cadastrados), 📦 Estoque (Início, Será que temos!?), 🔔 Avisos (direto) e ⚙️ Mais (Entrar no computador,
    Relatórios, Painel).
  - O grupo com mais de uma opção abre o anel de fora (submenu) centrado nele, com a fatia do grupo realçada; tocar de
    novo fecha o submenu; grupo de uma opção só vai direto. Nomes por fora do anel (tocar no nome também vale).
  - "Digitalizar NF" abre o Ler NF já com o scanner.
  - Fatias desenhadas com react-native-svg (15.12.1, a versão do Expo 54); o toque é medido pelo ângulo e pela distância
    do centro do botão. Cores do tema (anel de dentro = cor principal forte, submenu = cor principal, fatia aberta =
    âmbar, ✕ = vermelho).
  - Volta a caber tudo (o limite de 7 atalhos da 2.9.2 saiu): os grupos organizam as opções.

## [2.9.2] - 2026-12-02 (código 48)

### Novo
- **Menu circular, no molde do menu do AnyDesk.** Pedido do usuário (print do AnyDesk): "quero saber se tem como criar um
  menu no apk igual ao do anydesk app? se tiver faça, e faça melhor, e que as cores mudem com o tema".
  - Botão redondo ◆ preso na beirada; o toque abre um semicírculo com os atalhos e o ✕ vermelho no lugar do botão; o
    toque fora fecha.
  - A mais que o do AnyDesk: vale em todas as telas (some no login, nas telas de câmera e com o teclado aberto); arrasta
    para cima/baixo e para a outra beirada (o lugar fica guardado); cada atalho com o nome ao lado; contadores da fila
    de saída e dos avisos (e um ponto no botão quando há algum); só os atalhos que a pessoa pode usar (mesmas regras do
    ☰), sem o da tela aberta; abre com mola e vibra de leve.
  - Atalhos (até 7, na ordem): Início, Retirada, Devolução, Será que temos!?, Ler NF, Pré-cadastrados, Avisos, Entrar no
    computador e Relatórios; com mais de 7 o semicírculo aperta, e os últimos ficam só no ☰.
  - Cores do tema da Aparência (o disco usa a cor principal; o fundo dos ícones, a cor de fundo do app).

## [2.9.1] - 2026-12-02 (código 47)

### Mudado
- **WhatsApp com o cartão em imagem, sem texto.** Pedido do usuário (print de um cartão de devolução do canal de mensagens antigo): "o
  sistema geraria uma imagem igual a essa? tanto para retirada e devolução? ... é gerar uma imagem e não texto"; "coloca
  até 4 imagem; acima de 4 imagem deixa só o cartão, fica até mais leve".
  - Saída, retirada (de vários colaboradores também), devolução (uma ou várias) e o compartilhar de novo dos Avisos
    mandam só a imagem do cartão: título colorido (saída, ferramenta, devolução), colaborador e local, cada item com
    quantidade, código, marca e saldo atual, data e quem registrou. Até 4 itens com a foto de cada um; 5 ou mais, a lista
    sem fotos.
  - O GALINT desenha o cartão (/api/mobile/cartao, servidor 2.9.1); sem a rota ou sem rede, vai o texto com as fotos.

## [2.9.0] - 2026-12-02 (código 46)

### Novo
- **Ler NF pelo app.** Pedido do usuário: "que a conferência do apk possa ler, identificar e cadastrar NF via chave de
  acesso ... pegar o pdf no android e enviar para LER NF e o LER NF já rode e confira e retorne os itens contidos na NF
  e pelo APK mesmo após o cadastro dos itens ... em pré-cadastrados colocar a foto ... usarmos o mesmo mecanismo dos app
  que transformam imagens em pdf e digitaliza-os". Para administrador e quem tem "Pode alterar o estoque".
  - **Chave na conferência:** o círculo lê o código de barras do DANFE ou o QR da NFC-e; a chave é conferida pelo dígito
    verificador (utils/chaveNF.js, a mesma conta do servidor) e abre o **Ler NF** com fornecedor (pelo CNPJ), número,
    série e mês, avisando se a NF **já consta** ou se o Ler NF já tem a leitura dela (abre direto).
  - **PDF ou foto da NF:** 📷 **Digitalizar a NF** (scanner de documentos do Google / ML Kit, o mesmo do "Digitalizar"
    do Drive: bordas, corte, várias páginas, PDF) ou 📄 **Escolher PDF ou foto**; também **Compartilhar → GALINT** do
    WhatsApp, e-mail ou Arquivos (e "Abrir com" para PDF). Módulo nativo GalintDocumento.
  - O arquivo vai para o Ler NF do servidor, que lê e devolve os itens: na tela, cada item com ✓, quantidade × valor e o
    destino (item do GALINT sugerido ou ＋ Novo no pré-cadastro); **Cadastrar** faz o mesmo lançamento do site.
  - **Pré-cadastrados** (menu ☰ e "Fotos dos novos" depois do cadastro): toque no item → Câmera ou Galeria; a foto vai
    direto para o item, sem link.
  - Menu ☰: **🧾 Ler NF** e **🖼️ Pré-cadastrados**.

## [2.8.2] - 2026-12-02 (código 45)

### Novo
- **Devolução de vários itens de uma vez.** Pedido do usuário (print da Devolução com as saídas do NILTON): "PRECISO QUE
  DÊ PARA SELECIONAR MAIS DE 1 ITEM POR VEZ PARA DEVOLUÇÃO".
  - Em "Saíram hoje": **☑ Vários** (ou o toque longo numa saída) liga a marcação; cada toque marca ou desmarca; o que já
    voltou não marca. Embaixo, **Devolver N itens**.
  - A tela **Devolver N itens** (DevolverVariosScreen) mostra cada item com quem devolve (quem retirou; quem não é
    administrador ou gerente devolve em nome próprio, como na devolução de um item), a quantidade já preenchida com o
    que falta devolver (`pendente_quantidade` de /api/mobile/saidas/hoje; lata e material sem essa informação ficam
    vazios), − e +, "de N" (volta para tudo) e ✕ (tira da lista). Duas saídas do mesmo item pela mesma pessoa viram
    uma linha só.
  - Confirma com a lista das quantidades e grava item por item pelas mesmas rotas da devolução de um item; o que falhar
    continua na tela com o motivo. No fim, uma janela com todas as fotos e o compartilhar no WhatsApp (uma mensagem
    com um bloco por colaborador).

## [2.8.1] - 2026-12-02 (código 44)

### Mudado
- **Retirada para vários colaboradores, com fila de quem ainda não recebeu a saída.** Pedido do usuário: "quero que
  no apk eu possa colocar a retirada de materiais para mais de 1 colaborador, igual ao webflask. criar uma fila de
  colaboradores que retiraram e ainda não dei saída."
  - Item aberto: **➕ Mais um** (guarda e abre o leitor), **⏳ Na fila** (guarda e volta para escolher outra pessoa ou
    outro item) e **Dar saída** (só do colaborador de agora; os outros continuam na fila).
  - Na fila, cada colaborador tem o próprio **Dar saída**; embaixo, **Dar saída em tudo**. O título mostra quantos
    colaboradores e itens esperam.
  - Erro corrigido: o "Dar saída" do item aberto mandava a fila inteira, e qualquer saída trocava a fila só pelo que
    sobrou do envio (quem não tinha sido enviado sumia da fila). Agora só sai quem foi escolhido.
  - Depois da saída, a tela continua aberta se ainda houver colaborador na fila.

## [2.8.0] - 2026-12-01 (código 43, b2e767e)

### Novo
- **Compartilhar de novo pelos Avisos.** Pedido do usuário: "o card da saída, da retirada, da devolução tem que ter um ícone de compartilhar, porque caso alguém não consiga ver ou fique muito tempo sem verificar, eu vou lá, coloco a data, pesquiso o dia e a hora da saída de tal material e recompartilho".
  - Todo aviso de saída, retirada (inclusive custódia permanente) e devolução tem o botão verde **Compartilhar**: abre o WhatsApp com a foto do item e a mensagem no formato da 2.7.4.
  - A mensagem é montada no servidor a partir dos registros (`/api/mobile/notifications/inbox/<id>/compartilhar`): saída de vários itens vai com todos eles, não só os 4 da galeria do aviso.
  - A data e a hora da mensagem são as do movimento, não a de agora. A linha "Registrado por" não vai, porque a saída não guarda quem registrou.
- **Avisos por dia.** No topo dos Avisos: 📅 escolhe o dia (◀ ▶ dia anterior e seguinte, × volta aos mais recentes); o servidor traz os avisos daquele dia (`?data=AAAA-MM-DD`, até 100). A busca acha o material ou o colaborador na lista (sem acento, várias palavras).

### Mudado
- **A cor do app acompanha a Aparência do site sem fechar o app.** Pergunta do usuário: "mudei a aparência do GALINT direto no sistema; o app mudar também junto, a cor, tem como?". Até a 2.7.9 a cor nova só valia na abertura seguinte (ou na outra).
  - O app confere `/api/mobile/tema` quando volta para a frente e a cada minuto.
  - Se a cor mudou, guarda o tema e se recarrega sozinho (`src/theme/temaAoVivo.js`).
  - Só recarrega no início, na entrada ou no menu. No meio de uma retirada ou devolução, espera a pessoa voltar ao início, para não perder o que estava preenchido.

## [2.7.9] - 2026-12-01 (código 42, 8d8fc40)

### Removido
- **Tela Configurações do aparelho** (Painel → ⚙️ Configurações). Pedido do usuário, com o print dela: "se essa página não é mais necessária, pode remover".
  - O "Buscar atualização" era a atualização OTA da Expo, que não é usada: o app se atualiza sozinho pelo APK publicado no GALINT.
  - O "Sair do aplicativo" já existe no ☰ (Sair).
  - Saíram `screens/ConfigScreen.js`, a rota `Config` e o item do Painel.

## [2.7.8] - 2026-12-01 (código 41, 019eab7)

### Mudado
- **Busca por frase livre, sem IA.** Pedido do usuário: "queria usar o comando de voz para procurar qualquer coisa, sem precisar necessariamente de comandos exatos". Sobre usar IA (Llama 4), ele respondeu: "façamos sem IA, por enquanto". Vale para a voz e para o que se digita, em todas as buscas (`utils/buscaFalada.js`).
  - **Palavras soltas não contam:** "eu queria", "tem aí", "me vê", "por favor", "aquela", "no estoque"…
  - **Sinônimos da manutenção:**
    - "cano" acha TUBO;
    - "fio" acha CABO;
    - "fita de isolar" acha FITA ISOLANTE;
    - "enforca gato" acha ABRAÇADEIRA;
    - "água sanitária" acha o HIPOCLORITO;
    - também trincha/pincel, registro/válvula, interruptor/tecla, joelho/cotovelo, silicone/selante e outros.
  - **Quando nenhum item tem todas as palavras,** aparecem os que têm a maior parte delas, sem abrir direto: a pessoa escolhe.
  - **O comando pode vir depois de palavras soltas:** "eu queria fazer uma retirada de massa corrida".
  - **Testes:** feitos com o catálogo real (1070 itens). Os comandos da 2.6.x e da 2.7.4 continuam iguais.

## [2.7.7] - 2026-12-01 (código 40, fc6859b)

### Mudado
- **Teclado completo em todo campo.** Pedido do usuário: "preciso que todos os APK forcem o Android a chamar o teclado completo quando abrir alguma coisa para digitar". Os campos que abriam o teclado só de números (quantidade, código, porta…) abrem o teclado completo. A mudança fica num lugar só: `components/UpperTextInput`, que todas as telas usam.
- **Engrenagem com letras em MAIÚSCULAS.** Pedido do usuário: "que a engrenagem aceite digitar as letras em maiúsculo". O campo Endereço de ⚙ Servidor deixou de ser o teclado de link e virou um campo comum, em MAIÚSCULAS. O app converte o endereço para minúsculas ao usar.
- **Troca automática e silenciosa entre a rede local e a internet.** Pedido do usuário: "quando o APK perder rede (internet móvel), ele vai acessar o servidor via Wi-Fi, que está na mesma rede: um mecanismo de troca automática assim que o serviço perder contato com o servidor (silenciosamente), em 10.0.0.245:5000".
  - O mesmo GALINT tem dois endereços: o da rede local (10.0.0.245:5000, mais o que o servidor informar) e o publicado (https://galint-almoxarifado.com.br).
  - Um pedido sem resposta faz o app procurar o outro endereço, trocar sem aviso e repetir o pedido. Gravação que estourou o tempo não se repete sozinha, porque pode ter entrado no servidor; a próxima já vai para o endereço novo.
  - A troca também acontece quando o Wi-Fi está sem internet e quando a rede do celular muda. No Wi-Fi, a rede local tem preferência, porque é mais rápida.
  - A troca fica salva para a próxima abertura (`ApiService.trocarServidorEmSilencio`, `services/descobrirServidor.js`).
- **O app reencontra o servidor sozinho.** Pedido do usuário: "quando a porta do servidor mudar por algum motivo, já altere automático no APK".
  - Ao abrir o app, ou ao entrar sem resposta do servidor, o app pergunta ao endereço publicado (https://galint-almoxarifado.com.br, sem porta) onde está o GALINT da rede agora (`/api/mobile/servidor`).
  - Ele testa esse endereço, troca sozinho e salva. Se a rede não responder, fica no publicado (`services/descobrirServidor.js`).
  - A troca não tira ninguém do login nem apaga a base do celular.
  - A digital passou a valer para o GALINT em qualquer endereço. O que estava guardado continua valendo.
- **Microfone como era.** Pedido do usuário: "retorna o microfone para o que era, como original". Sai a janela do Google que reabria quando a retirada chegava sem o local (2.7.4). Fica só a janela do Google, uma vez, e os comandos de voz continuam iguais.

## [2.7.6] - 2026-12-01 (código 39, ed2ad14)

### Adicionado
- **Entrar no computador pelo QR, como o Pipocas.** Pedido do usuário: "quero que o GALINT faça login via web igual ao Pipocas, por QR Code".
  - A tela de login do site mostra um QR e um número. No app, ☰ → "💻 Entrar no computador" lê o QR.
  - A pessoa toca no mesmo número da tela, entre três, e confirma com a digital (ou a senha do celular). O navegador que mostrou o QR entra com o usuário do app.
  - O QR vale 2 minutos e uma vez. Número errado cancela o QR, e outro celular não consegue usar um QR já lido.
  - Escolha do usuário: pelo endereço publicado (galint-almoxarifado.com.br), o site só entra pelo QR. Na rede local, entra pelo QR ou com matrícula e senha.
  - Tela nova `screens/EntrarComputadorScreen.js`. Rotas `/api/mobile/qr/ler` e `/qr/confirmar` do GALINT de 01/12/2026, que valem ao religar.

## [2.7.5] - 2026-12-01 (código 38, 77992ab)

### Adicionado
- **Devolução com as saídas de hoje.** Pedido do usuário: "quando dermos um comando de devolução de qualquer material, quero que apareça a lista de todos os materiais que saíram no dia corrente; então eu escolho e dou a devolução".
  - A tela Devolução mostra "Saíram hoje" embaixo da busca. Cada linha tem foto, material, quantidade, quem retirou, local e hora; o que já voltou aparece apagado, com "✓ devolvido".
  - O toque abre a devolução com o item e quem retirou já preenchidos.
  - Comando de voz "Devolução …", na tela inicial, nesta tela ou na câmera: abre essa lista com o material dito (e a pessoa) marcado no topo, em vez de abrir a devolução direto. Material que não saiu hoje vai para a busca do estoque, para escolher.
  - Texto digitado na busca também filtra a lista (material ou pessoa).
  - Quem tem "App só de retirada" vê só as próprias saídas, porque devolve em nome próprio.
  - Depende da rota `/api/mobile/saidas/hoje` do GALINT de 01/12/2026, que vale ao religar. Sem ela, a lista avisa.
- **Servidor pelo endereço publicado.** Preparação para o GALINT na internet, como o Pipocas. Em ⚙ Servidor, o campo "Endereço" aceita o IP da rede (`10.0.0.245`, com a porta, em http) ou o endereço publicado (`galint.dominio.com.br` ou `https://…`, em https, sem porta). Ver `enderecoDoServidor` em `services/api.js`.

## [2.7.4] - 2026-12-01 (código 37, a78d057)

### Mudado
- **Mensagem do WhatsApp mais organizada.** Pedido do usuário: "quero que a formatação das informações das saídas seja mais organizada; as informações mais importantes, como Colaborador, Local e Material/Ferramenta, fiquem em negrito; ao ler no WhatsApp, não pode ser cansativo, e sim agradável de se ler".
  - Formato escolhido por ele, "com rótulos": título, 👤 Colaborador e 📍 Local em negrito, um 📦 material (ou 🔧 ferramenta) por linha em negrito com a quantidade embaixo, e no fim 🗓️ a data e ✍️ quem registrou.
  - A Fila de saída manda uma mensagem só, com um bloco por colaborador e a data uma vez no fim (antes, a mensagem repetia título e data por colaborador).
  - Vale para saída, retirada de ferramenta e devolução (`utils/shareWhatsApp.js`, `saidaMessage`). O site usa o mesmo texto.
- **Comando de voz na ordem material → pessoa → local.** Pedido do usuário: "o comando de retirada e devoluções podem seguir esse padrão: Retirada PU40 Branco Lorran bloco 3 1003".
  - Sem "por", "para" ou "local". O nome de alguém do cadastro depois do material separa o material do local.
  - "bloco 3 1003", "bloco três apartamento 1003" e "bloco 3-1003" viram "BLOCO 3 - 1003", o formato dos locais já gravados.
  - O nome sem preposição vale só pelo 1º nome da pessoa e ignora o que está entre parênteses no cadastro. Assim, "cloro piscina" não vira EDSON (PISCINA) e "disjuntor 30 kva" não vira a pessoa KVA.
  - Também vale na tela de Retirada e na de Devolução sem dizer a palavra "retirada" ou "devolução".
  - Os comandos da 2.6.2 ("retirada por Gláucia … para local …") continuam iguais.
- **A janela do Google reabre quando a retirada chega pela metade.** Pedido do usuário: "o tempo do microfone do Google é muito curto, fico 2 segundos sem falar e ele já transcreve o texto; tem como aumentar para 3 ou 4 segundos sem mudar como daquela última vez?".
  - A janela do Google não deixa o app escolher a pausa: o pedido de 3,5 s da 2.7.2 é ignorado.
  - Escolha do usuário: se a retirada chega com o material e sem o local ("Retirada PU40 Branco"), a mesma janela do Google abre de novo com "Continue" e o app junta as partes. Isso acontece até 2 vezes; tocar fora da janela segue com o que já foi dito.
  - Não reabre na câmera, nem na Retirada com o local já preenchido (`utils/ouvirVoz.js`).

## [2.7.3] - 2026-11-30 (código 36, b4183c6)

### Mudado
- **A tela inicial abre limpa depois de um registro de entrada.** Pedido do usuário: "sempre que finalizo um registro, ele volta para essa tela, que não deveria; ao finalizar um registro de entrada de material, essa tela não deve aparecer mais".
  - Antes: depois de "Concluir", a tela inicial abria o item recém-cadastrado ("pendente de cadastro"), ou mantinha aberto o card do item que já existia.
  - Agora: o registro feito pede tela limpa (`services/telaInicial.js`). Se a pessoa desiste do registro, volta ao que estava.
- **Avisos só como número no 🔔.** Pedido do usuário: "essas mensagens de notificações não apareçam mais aí em cima; podem ficar só mostrando a quantidade no sininho".
  - Saem a faixa "N avisos novos" da tela inicial e o alerta do celular quando chega um aviso.
  - A lista continua no 🔔 e no menu ☰ → Avisos.
- **Supervisores e zeladores ("App só de retirada") só com Retirada, Devolução e Será que temos!?.** Pedido do usuário: "nas contas dos supervisores só apareça o ícone de retirada, devolução e Será que temos!?"; vale para todos os supervisores e zeladores.
  - Sai o 🎤 grande de baixo dos três botões. O 🎤 continua dentro da Retirada e da Devolução.
  - A devolução pelo app para quem tem a marca, mesmo sem ser administrador, depende do servidor do GALINT de 30/11/2026, que vale ao religar.
  - Antes, FELIPE recebia "Acesso negado" ao devolver.

## [2.7.2] - 2026-11-27 (código 35, b101e99)

### Mudado
- **A voz volta a ser a janela do Google.** A escuta própria da 2.7.1 foi desfeita. Pedido do usuário: "esse modal do microfone está horrível: muito grande, exagerado, não está ouvindo com facilidade, tem atraso no ouvir, está um modal muito baixo; deixe o que era pelo Google".
  - O 🎤 das telas e o "Falar" da câmera usam a janela do Google (`utils/ouvirVoz.js`).
  - O botão "Falar" na câmera continua.
  - A janela pede para esperar 3,5 s na pausa. O Google costuma ignorar esse pedido; se ignorar, ela fecha como antes.
  - Saem `components/EscutaVoz.js` e a escuta contínua do módulo nativo. O app não pede mais a permissão do microfone, porque quem grava é o Google.

## [2.7.1] - 2026-11-27 (código 34, 5f8a479)

### Adicionado
- **🎤 na câmera.** Pedido do usuário: "quando clico em + um item no apk ele deveria dar a opção do microfone na câmera".
  - O leitor aberto pela Retirada ("Mais um item", "Ler código") ou pelo "Ler código" da Devolução ganha o botão "Falar".
  - A fala volta para a tela que abriu o leitor e segue a mesma busca do 🎤 dela: material, quantidade, quem e local.

### Mudado
- **A escuta não fecha numa pausa de 2 s.** Pedido do usuário: "tem como aumentar o tempo de intervalo quando se fala, pois 2 segundos sem falar ele já fecha".
  - Antes: a janela de voz do Google, que encerra sozinha na pausa e ignora o pedido de esperar mais.
  - Agora: escuta própria do app (`components/EscutaVoz.js` e `GalintVoz.comecar` no módulo nativo), sem a janela do Google.
    - Quando o reconhecedor do Android fecha um trecho na pausa, ela recomeça na hora e junta o texto.
    - Termina com 4 s sem fala (8 s antes da primeira palavra) ou no botão "Pronto"; ✕ cancela.
    - O texto aparece enquanto a pessoa fala.
  - Na primeira vez, o app pede a permissão do microfone.
  - Sem a permissão, ou sem o reconhecedor do Android, volta para a janela do Google.

## [2.7.0] - 2026-11-27 (código 33, 994b829)

### Adicionado
- **Login pelo nome, depois a senha, depois a digital.** Pedido do usuário para os celulares da supervisão e da zeladoria: "só terá um campo de digite seu nome; eles digitam, aparece outro campo digite sua senha; após a senha, se houver leitor de biometria vai pedir a biometria, se não ele já acessa o GALINT".
  - Um campo "Digite seu nome". O campo "Digite sua senha" aparece quando o nome é digitado.
  - O nome pode ser só o primeiro, sem acento ("isaias" acha ISAÍAS). Dois primeiros nomes iguais pedem o nome completo e mostram a lista.
  - Quem tem plantão confirma com a digital depois da senha. Sem leitor, ou sem digital cadastrada no celular, entra direto.
  - Celular dividido pela equipe:
    - não há entrada só pela digital;
    - o cofre da digital é apagado no login;
    - o nome não fica guardado para o próximo.
  - Quem não tem plantão entra como antes, com a opção "Entrar com digital".
- **Fim do plantão.** Pedido do usuário: "todos eles são plantonista 12 por 36, pegam de 07h às 19h; sempre que encerrar essa carga horária o sistema deslogará o usuário, para ninguém usar o usuário dele".
  - O plantão é marcado em Usuários no site, com os campos "Plantão __ às __". Já vem 07:00–19:00 para quem tem "App só de retirada".
  - O login só passa dentro do plantão, a partir de 30 min antes do início. Fora dele: "Fora do seu plantão (07h às 19h)."
  - No fim do plantão, o app sai sozinho e mostra "Plantão encerrado.".
  - O servidor também recusa todo pedido depois do fim, mesmo com o app aberto ou desatualizado.
  - Servidor: GALINT 5c4344ae. Vale depois de religar o GALINT.

### Mudado
- Avisos de login sem "(HTTP 403)"; só erro do servidor mostra o código.
- Sai o texto "Depois de entrar com a senha, você pode ligar a entrada pela digital" (tela limpa).

## [2.6.2] - 2026-11-27 (código 32, 132b65d)

### Adicionado
- **Quem retira ou devolve e o local, ditos no comando.** Pedido do usuário: "Retirada por/para Gláucia de 5 papel toalhas interfolhas para local das áreas comuns e banheiros".
  - O nome e o local vão para a tela seguinte, também quando o material aparece numa lista e a pessoa escolhe o item.
  - "por/para <nome>" logo depois da ação vai até a quantidade. Também vale no fim da frase ("… para Gláucia"), mas só com nome do cadastro.
  - "local …" vai até o fim da frase.
  - Nomes falados: "Rafael" acha RAPHAEL, "Luiz" acha LUÍZ, "Isaias" acha ISAÍAS. Duas pessoas parecidas (dois JÚLIOs) abrem a lista já com o nome dito.
  - Quem não escolhe quem retira (fora administrador e gerente) recebe o aviso "A retirada fica no seu nome".
  - A Devolução não tem campo de local; o local dito é ignorado lá.
- **Quantidade antes do material:** "de 5 papel toalhas". "20 amperes" e "50 x 25" continuam sendo do material.
- **"5 pacotes ou 5 unidades?"** quando a unidade não é dita e o item tem embalagem (papel toalha: pacote com 1.000). Vale na Retirada e na Devolução.
- **Comando "custódia":** "custódia furadeira", "com quem está a trena", "custódia da Gláucia", ou "custódia" sozinha para ver todas.
  - Abre a tela Custódia: ferramenta, com quem está, desde quando, dias, local, PERMANENTE e ATRASADA.
  - O item da lista que é ferramenta ganha a opção 🧰 Custódia.
  - Rota nova do servidor `/api/mobile/custodia` (GALINT 024e0d56), com a mesma conta da página Custódia do site. Vale depois de religar o GALINT; antes disso, a tela avisa "Custódia indisponível agora".

### Corrigido
- **Devolução limpa.** Pedido do usuário: "remove essas informações de custódia daqui, deixe limpo".
  - A tela tem só "Ler código" e "Código, nome ou 🎤", a mesma busca da Retirada.
  - A baixa de várias ferramentas da custódia do dia continua no site.
- **"Concluir" da devolução volta para onde a devolução começou.** Antes ia sempre para a tela Devolução, que abria por cima da tela inicial com a custódia do dia. Relato do usuário: "após uma devolução, o apk abriu essa página".
- **Devolução recusada diz o motivo** (servidor 024e0d56).
  - Antes: "não há retirada pendente para este material". Exemplo: a LUVA CORRER SOLDA 25MM, cuja única retirada já tinha voltado.
  - Agora: "Já devolvida: a última retirada (1 unidade, ISAQUE GABRIEL, 07/08/2026) voltou em 04/09/2026."
  - Devolução feita por outra pessoa abate a retirada de quem retirou, como o site.

## [2.6.1] - 2026-11-27 (código 31, c81fef9)

### Adicionado
- **Comandos de voz.** Pedido do usuário: "eu falo 'Retirada lâmpada bolbo 9w kian 6 unidades' e ele abre em retirada com o material que pedi e a quantidade".
  - **A 1ª palavra diz a ação:**
    - Retirada: "retirada", "retirar", "tirar", "dar saída";
    - Devolução: "devolução", "devolver";
    - Alteração (a conferência do item): "alteração", "alterar", "conferir", "contagem", "ajustar".
  - **A quantidade vem no fim**, com a unidade: "6 unidades", "3 peças", "2 caixas", "2 rolos", "meia lata", "uma lata e meia". Também vale "quantidade 4". O "9w" do meio é do material.
  - **Só a ação** ("retirada", "devolução") abre a tela.
  - **Abre direto** quando um item está claramente à frente. Exemplos: a lâmpada da Kian com 6 unidades; "dar saída bucha de redução 50 x 25 3 peças".
  - **Com mais de um item parecido**, a lista aparece com a faixa do comando (ex.: "📤 Retirada · 6 unidades", ✕ cancela) e o toque no item faz o comando.
  - **Sem palavra de comando**, a fala é só busca, como na 2.6.0. Assim "cano 6 metros" não vira quantidade.
- **Toque no item da lista da tela inicial** pergunta: Retirada, Devolução ou Alteração.
  - Zerado: a Retirada aparece apagada e avisa "Estoque zerado".
  - Quem só tem uma opção (gerência: Alteração) vai direto, como antes.
- **App só de retirada** (supervisão e zeladoria): 🎤 grande embaixo dos três botões, com os mesmos comandos (sem Alteração).
- **Retirada:** o 🎤 da própria tela também entende a quantidade ("luva 25 6 unidades").
  - Um item claramente à frente abre direto.
  - Senão, a quantidade vai para o item tocado na lista. Digitar no campo descarta a quantidade falada.
- **Como a quantidade entra:**
  - Retirada (`quantidadeDaFala` em `utils/filaSaidaConta.js`):
    - item com embalagem sai na unidade dita;
    - "2 litros" de tinta que só sai em lata inteira avisa e fica 1;
    - "2 e meio" avisa "dê esta saída no site", porque a Retirada do app só tira inteiro.
  - Devolução (`quantidadeFaladaDevolucao` em `utils/devolucaoConta.js`):
    - lata de 18 L volta em latas;
    - "2 caixas" de item com 100 por caixa = 200;
    - unidade que não dá para converter deixa o campo como era.

## [2.6.0] - 2026-11-27 (código 30, 9fae526)

### Adicionado
- **Retirada e pesquisa de material por voz (🎤)**, na busca da tela inicial e no "Código ou nome" da Retirada.
  - **Escuta:** a do próprio Android em pt-BR (módulo nativo `GalintVoz`, sem biblioteca nova).
  - **Busca (`utils/buscaFalada.js`):**
    - código ditado: "0265" e "0 2 6 5";
    - números por extenso: "dois e meio" = 2,5;
    - unidades faladas: "20 amperes" = "20A", "2 milímetros" = "2MM";
    - abreviação e plural: "adaptador" acha "ADAP.", "redução" acha "RED";
    - erro pequeno do reconhecimento: "wasco" acha "WESCO".
  - **Zerados:** aparecem marcados "ZERADO". Na Retirada não entram na saída.
  - **Mesma busca para texto digitado.**

## [2.5.2] - 2026-11-26 (código 29, b464567)

### Corrigido
- **Formulários limpos depois de registrar saída e devolução** (pedido do usuário).
  - Retirada: local, quem retira, código, item, quantidade, embalagem e custódia voltam vazios. O celular não guarda mais o local e a pessoa da saída anterior; só a fila do que falhou.
  - Devolução: "Concluir" volta para a tela Devolução (rota `Devolucao`). Antes abria a tela antiga "Movimento" por cima, e o formulário preenchido ficava embaixo.
  - Custódia do dia: a seleção é limpa a cada baixa (`resetKey` no `DailyCustodyPanel`).
  - Será que temos!?: voltando de "Retirar", a câmera abre limpa.

## [2.5.1] - 2026-11-26 (código 28, d79cac0)

### Adicionado
- **"Será que temos!?" mostra que a foto foi tirada.** Origem: "a pessoa não sabe se tirou ou não".
  - No toque: vibração, flash branco e ampulheta girando.
  - Foto tirada: a imagem congela e uma tartaruga anda na trilha, com "Procurando…" ou "Preparando a busca…".
  - Só `Animated` nativo, sem biblioteca nova.

## [2.5.0] - 2026-11-26 (código 27, 9dcb676)

### Adicionado
- **Retirada única para todos:** a tela da Fila de saída virou a Retirada.
  - "Dar saída" com um item sai direto, sem pergunta; "Mais um item" guarda e abre o leitor.
  - O campo busca por código ou nome na base do celular, sem os zerados.
  - O leitor com modo de retirada abre esta tela.
- **Devolução em botão próprio:** `MovimentoScreen` fixa na aba Devolução, com leitura de código e baixa de várias ferramentas da custódia.
- **"Será que temos!?" (SeraQueTemosScreen):**
  - foto → itens parecidos (DINOv2 + OpenCLIP no servidor), com foto e saldo;
  - tocar confirma, e a foto vira referência do item; com saldo, aparece "Retirar";
  - no ☰ com contorno na cor do sistema.
- **App só de retirada** (marca `app_so_retirada` do usuário, vinda no login): três botões na tela inicial e menu sem Conferência, Painel, Configurações, Relatórios e "Atualizar a base agora".
- **WhatsApp:** saída de vários itens numa mensagem só, com a foto de cada item (`GalintShare.shareManyToWhatsApp`, `ACTION_SEND_MULTIPLE` com `ClipData`).

### Alterado
- **Menu ☰:** sem as dicas embaixo de cada item.
- **Avisos:** abrir a tela marca todos como lidos; saiu o "Marcar todos".
- **Base do celular:** lista inteira a cada 10 min (antes 30). A pergunta "o que mudou?" continua a cada 15 s.

## [2.4.1] - 2026-11-26 (código 26, f5268a0)

### Adicionado
- **Devolução reconhece ferramenta, fracionado ou unitário** (`GET /api/mobile/devolucao/tipo/<codigo>`).
  - Lata pela metade: botões ¼ ½ ¾ 1, com a conta ao vivo ("½ lata = 9 L").
  - Contas em `utils/devolucaoConta.js`.

### Publicação
- **Pasta:** o APK vai para `D:\Jeferson dos Santos\Projetos\GALINT 08.04.2026\instance\apks\` como `GALINT-<versão>-codigo<código>-<rótulo>.apk`. Um `.txt` com o mesmo nome, sem BOM, vira a nota.
- **Atualização:** os celulares com 2.2.4 ou mais se atualizam sozinhos ao abrir o app.
- **Compilação:** em `C:\gm-src`, ver `README.md` do GALINT.

## [1.3.0] - 2026-01-31

### ✨ Adicionado
- **Sistema de Rastreabilidade Completo**
  - Campo "Data de Entrada" com DatePicker
  - Campo "Data de Fabricação" com DatePicker
  - Campo "Data de Validade" com contador de dias regressivo
  - Alerta visual quando produto está próximo do vencimento (≤30 dias)
  - Lote gerado automaticamente pelo backend (formato LOTE-YYYYMMDD-XXXX)
  - Barcode gerado automaticamente como PNG Code128

- **Unidades Dinâmicas de Conversão**
  - Seletor de tipo de embalagem (Lata, Rolo, Pacote, Caixa)
  - Campo "Grandeza de Referência" com labels dinâmicos
  - Campo "Densidade" para conversão Kg↔Lt (apenas para Latas)
  - Preview em tempo real de conversões:
    - Lata: Unidades → Kg → Litros
    - Rolo: Unidades → Metros → Centímetros
    - Pacote/Caixa: Embalagens → Unidades totais

- **Design Soft Depth (UI/UX)**
  - Página única contínua sem cards pesados
  - Sombras suaves e profundidade visual
  - Campos condicionais com destaque dinâmico
  - Animações de entrada suave (slideDown, fadeIn)
  - Responsividade mobile-first
  - Cores e espaçamentos consistentes

### 🔧 Corrigido
- Problema de permissão para administradores cadastrarem itens
- Validação de `is_admin` agora normalizada (boolean, int, string)
- Sincronização de token JWT mais robusta
- Debug logs detalhados para troubleshooting de autenticação

### 📝 Melhorado
- Formulário de cadastro reorganizado em 4 seções lógicas:
  1. Identificação
  2. Classificação
  3. Rastreabilidade (NOVO)
  4. Unidades Dinâmicas (NOVO)
- Feedback visual aprimorado (conversões, validade, estados)
- Validações client-side mais inteligentes

### 🔄 Mudanças no Backend (Requeridas)
- Endpoint `/api/mobile/estoque` agora aceita:
  - `data_entrada` (string ISO date)
  - `data_fabricacao` (string ISO date)
  - `data_validade` (string ISO date)
  - `tipo_embalagem` (string: Lata, Rolo, Pacote, Caixa)
  - `grandeza_referencia` (float)
  - `densidade` (float)
- Geração automática de `lote` e `barcode_image_path` no backend

## [1.2.2] - 2026-01-XX

### 🔧 Corrigido
- Estabilidade geral
- Sincronização offline

## [1.2.0] - 2025-12-XX

### ✨ Adicionado
- Modo offline com fila de sincronização
- Cadastro múltiplo de itens
- Scanner de código de barras otimizado

### 🔧 Corrigido
- Crashes durante entrada de dados
- Timeouts de rede

## [1.1.0] - 2025-11-XX

### ✨ Adicionado
- Painel de relatórios
- Devolução de ferramentas e materiais
- Notificações push

### 🔧 Corrigido
- Layout responsivo
- Performance em listas grandes

## [1.0.0] - 2025-10-XX

### ✨ Lançamento Inicial
- Login/Autenticação JWT
- Listagem de estoque
- Cadastro de itens
- Retirada de materiais
- Configurações

---

## Legendas

- ✨ Adicionado - Novas funcionalidades
- 🔧 Corrigido - Bugs resolvidos
- 📝 Melhorado - Melhorias existentes
- 🔄 Mudanças - Alterações não retrocompatíveis
- 🗑️ Removido - Funcionalidades descontinuadas
- 🔒 Segurança - Vulnerabilidades corrigidas

---

**Formato:** Baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/)
**Versionamento:** [Semantic Versioning](https://semver.org/)
