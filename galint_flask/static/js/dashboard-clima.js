/* Tempo da Zona Oeste no cartão do relógio (17/12/2026, pedido do usuário: o espaço entre o relógio e o
   calendário estava vazio). Quem consulta o serviço é o GALINT, não o navegador: aqui só se pergunta a ele.
   Sem resposta, o bloco continua escondido e o painel fica exatamente como era. */
(function () {
    const bloco = document.getElementById('dashboard-clima');
    if (!bloco || !bloco.dataset.endereco) return;

    const campos = {
        icone: document.getElementById('clima-icone'),
        temperatura: document.getElementById('clima-temp'),
        local: document.getElementById('clima-local'),
        condicao: document.getElementById('clima-condicao'),
        maxima: document.getElementById('clima-maxima'),
        minima: document.getElementById('clima-minima'),
        chuva: document.getElementById('clima-chuva'),
        vento: document.getElementById('clima-vento'),
    };
    const faixaDosBairros = document.getElementById('clima-locais');
    const MINUTOS = 20 * 60 * 1000;

    let locais = [];
    let escolhido = '';
    let ultimaLeitura = 0;

    function numero(valor, sufixo) {
        return (valor === null || valor === undefined) ? '—' : String(valor) + sufixo;
    }

    function mostrar(local) {
        if (!local) return;
        escolhido = local.nome;
        if (campos.icone) campos.icone.textContent = local.icone || '';
        if (campos.temperatura) campos.temperatura.textContent = numero(local.temperatura, '°');
        if (campos.local) campos.local.textContent = local.nome || '';
        if (campos.condicao) campos.condicao.textContent = local.condicao || '';
        if (campos.maxima) campos.maxima.textContent = numero(local.maxima, '°');
        if (campos.minima) campos.minima.textContent = numero(local.minima, '°');
        if (campos.chuva) campos.chuva.textContent = numero(local.chuva, '%');
        if (campos.vento) campos.vento.textContent = numero(local.vento, ' KM/H');

        faixaDosBairros?.querySelectorAll('.gd-clima-bairro').forEach(function (botao) {
            botao.setAttribute('aria-selected', String(botao.dataset.nome === escolhido));
        });
    }

    function desenharBairros() {
        if (!faixaDosBairros) return;
        faixaDosBairros.textContent = '';
        locais.forEach(function (local) {
            const botao = document.createElement('button');
            botao.type = 'button';
            botao.className = 'gd-clima-bairro';
            botao.dataset.nome = local.nome;
            botao.setAttribute('role', 'tab');
            botao.setAttribute('aria-selected', String(local.nome === escolhido));
            botao.textContent = (local.icone || '') + ' ' + local.nome + ' ' + numero(local.temperatura, '°');
            botao.addEventListener('click', function () { mostrar(local); });
            faixaDosBairros.appendChild(botao);
        });
    }

    async function buscar() {
        try {
            const resposta = await fetch(bloco.dataset.endereco, {
                credentials: 'same-origin',
                headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
            });
            if (!resposta.ok) return;
            const dados = await resposta.json();
            const lista = Array.isArray(dados.locais) ? dados.locais : [];
            if (!lista.length) return;

            locais = lista;
            ultimaLeitura = Date.now();
            const anterior = locais.find(function (local) { return local.nome === escolhido; });
            mostrar(anterior || locais[0]);
            desenharBairros();
            bloco.hidden = false;
        } catch (erro) {
            /* sem internet: o cartão fica como era, sem aviso técnico na tela */
        }
    }

    buscar();
    setInterval(buscar, MINUTOS);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible' && Date.now() - ultimaLeitura > MINUTOS) buscar();
    });
}());
