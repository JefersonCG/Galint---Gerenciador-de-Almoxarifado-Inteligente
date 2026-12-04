# Publicação do GALINT no domínio próprio

Decisão de 01/12/2026: o GALINT fica na internet em **`https://galint-almoxarifado.com.br`**, publicado como o Pipocas do Biel e o CentralPublishGit. O DNS fica na Cloudflare, e um Cloudflare Tunnel roda no computador do GALINT. Nenhuma porta é aberta no roteador.

## Como fica

```
Celular / navegador ──HTTPS──> Cloudflare (certificado do domínio)
                                   │  túnel "galint" (serviço CloudflaredGalint)
                                   ▼
                     galint-almoxarifado.com.br e www
                                   ▼ http://127.0.0.1:5010
                     run_publico.py (GALINT publicado)
                                   └── mesmo sistema e mesmo banco do GALINT da rede local (0.0.0.0:5000)
```

O GALINT da rede local continua em `http://10.0.0.245:5000`, como hoje. O processo publicado é o mesmo sistema com o mesmo banco, e roda só para o túnel:

- aceita só o domínio e o `www`; o `www` vai para o domínio;
- leva para `https` quem chega pela Cloudflare com `http`;
- roda com a configuração de produção: sem `DEBUG` e com cookie seguro próprio (`galint_publico`);
- não mostra o traceback na página de erro;
- conta as tentativas de login pelo IP real (`CF-Connecting-IP`);
- permite entrar no Almoxarifado por QR no app ou por matrícula e senha no navegador; o acesso gerencial continua exclusivo do QR;
- não roda os serviços de fundo (agendador, backup diário). Eles continuam uma vez só, no processo da rede local.

Atrás do túnel, todo acesso chega como se viesse do próprio computador. Por isso o processo publicado **bloqueia** o que só vale no computador:
- o webhook do Telegram;
- restaurar backup;
- converter e implantar banco;
- a foto pela matrícula na tela de login.

O botão do GALINT (e o Painel de Sistemas) liga e desliga os dois processos juntos quando o `.env` tem `GALINT_PUBLIC_URL`. Religar pelo botão também atualiza o que está na internet.

## Telegram em espera

Desde 01/12/2026, o Telegram fica parado no código (`services/telegram_standby.py`):
- nada sai para o Telegram;
- não há robô;
- não há saudação a cada religada.

O que ia para o Telegram vira **aviso do GALINT** (o 🔔 do app e do site) da pessoa ligada àquele chat. Para religar o Telegram: `GALINT_TELEGRAM_ATIVO=true` no `.env` e religar o GALINT.

## O que o responsável faz

1. **Domínio.** Pague o registro de `galint-almoxarifado.com.br`.
2. **Cloudflare.**
   1. Na mesma conta do CentralPublishGit e do Pipocas, clique em **Add a site** e informe `galint-almoxarifado.com.br`, no plano **Free**.
   2. No registro do domínio, troque os **nameservers** pelos dois que a Cloudflare mostrar.
   3. Espere a Cloudflare mostrar o domínio como **Active**. Leva de minutos a algumas horas.
3. **Endereço.** No `.env` do GALINT (pasta do D:), sem barra no fim:

   ```
   GALINT_PUBLIC_URL=https://galint-almoxarifado.com.br
   ```

4. **Religar** o GALINT pelo botão. Ele liga o processo publicado em `127.0.0.1:5010`. Os registros ficam em `log\publico-5010.out.log` e `log\publico-5010.err.log`.
5. **Túnel.** Num PowerShell **como Administrador**, na pasta do GALINT, primeiro só confira, depois instale:

   ```powershell
   .\scripts\instalar-tunel.ps1 -Dominio galint-almoxarifado.com.br -Conferir
   .\scripts\instalar-tunel.ps1 -Dominio galint-almoxarifado.com.br
   ```

   Na primeira vez, o navegador abre para autorizar o domínio na Cloudflare: escolha `galint-almoxarifado.com.br`. O script faz cinco coisas:
   - guarda o certificado à parte (`.cloudflared\cert-galint.pem`), sem tocar no do CentralPublishGit nem no do Pipocas;
   - cria o túnel `galint`;
   - aponta o domínio e o `www` para ele;
   - registra o serviço `CloudflaredGalint`, que sobe sozinho no boot;
   - confere `https://galint-almoxarifado.com.br/api/health`.
6. **Contas de teste.** Troque a senha do "Administrador" (matrícula `0000000000000`) e apague o "Admin Test" (`9999999999991`) em Usuários.
   - O GALINT recria o "Administrador" com a senha padrão do código se ele não existir. Por isso, troque a senha em vez de apagar.
   - Mesmo assim, as duas contas já não entram pelo endereço publicado (`GALINT_PUBLICO_MATRICULAS_BLOQUEADAS`).

## Conferência

- `https://galint-almoxarifado.com.br/api/health` responde `"status": "ok"`.
- `https://www.galint-almoxarifado.com.br` leva para `https://galint-almoxarifado.com.br`.
- O login abre e entra pelo QR ou por matrícula e senha, no celular fora da Wi-Fi.
- `https://galint-almoxarifado.com.br/telegram/webhook` responde 404.
- **App (2.7.5 ou mais nova):** em ⚙ Servidor, escreva `galint-almoxarifado.com.br` em **Endereço** (a porta é ignorada), toque **Testar** e depois **Salvar**. Com o endereço publicado, o app funciona dentro e fora da rede.
- **Saída do site:** pelo endereço publicado (https), o compartilhar do WhatsApp manda as fotos junto com o texto.

## Segurança

- O túnel só expõe o processo publicado. O PostgreSQL e o GALINT da rede local continuam fechados à internet.
- 5 senhas erradas em 15 minutos bloqueiam a pessoa e o IP por 15 minutos, no site e no app (`services/login_tentativas.py`).
- No endereço publicado, a opção **Digitável** fica disponível para o Almoxarifado; as contas de teste continuam bloqueadas.
- Desde 01/12/2026, pedem login as rotas que respondiam sem ele:
  - a foto do item por link, que deixava o servidor baixar qualquer endereço;
  - o cálculo de estoque;
  - o código de barras e o lote do item.
- A página de erro do processo publicado não mostra detalhes internos. O detalhe fica no log.
- Senhas fracas continuam sendo o maior risco. Na internet, todo mundo com acesso ao GALINT deve ter senha própria e não óbvia.

## Depois: VPS

Numa mudança para VPS, o túnel `galint` e o processo publicado mudam juntos. O domínio e o app não mudam.
