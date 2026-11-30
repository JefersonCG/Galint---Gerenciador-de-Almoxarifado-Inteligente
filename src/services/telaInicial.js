// Tela inicial limpa na volta (2.7.3, 30/11/2026).
//
// Pedido do usuário: "sempre que finalizo um registro, ele volta para essa tela, que não deveria! Ao finalizar um
// registro de entrada de material, essa tela não deve aparecer mais." Erro que originou: depois de "Concluir" no
// registro de entrada, a tela inicial abria o item (código novo: o item recém-cadastrado, com "pendente de cadastro";
// item que já existia: o card dele continuava aberto). Agora o registro feito pede, e a tela inicial abre limpa.
let pedido = false;

export function pedirTelaInicialLimpa() {
    pedido = true;
}

// Lê e apaga o pedido (vale uma vez).
export function tirarPedidoTelaInicialLimpa() {
    const havia = pedido;
    pedido = false;
    return havia;
}
