"""Retirada assistida (22/12/2026): o que se digita na Retirada do app aparece ao vivo no site, num painel escuro por
cima da página, com o colaborador, o local, a foto e o valor de cada material.

Pedidos do usuário: "quando eu for digitando no apk as informações irem entrando aqui em saida de material? em tempo
real? no caso seria algo como uma retirada assistida"; "quando começarmos a realizar a retirada ou devolução a tela do
web escurecer abrir um modal quase que sem bordas mostrando o que estou retirando o nome do colaborador e tudo, como é
via web, os valores dos materiais". Decisões dele: só a retirada começada no APP vira assistida ("retirada na web não
vira assistida no apk"); o site pode mexer nela e registrar ("Sim, pelos dois").

Como funciona: uma linha por login (models.RetiradaAssistida). O app grava a lista dele a cada mudança; o site pergunta
a cada segundo se a versão mudou (resposta de poucos bytes quando não mudou). Quem registra primeiro trava o outro lado
(TRAVA) e, ao terminar, grava o que sobrou com motivo "registrada"; o outro lado limpa a tela. A gravação leva a versão
em que o aparelho estava (`base`): se o outro lado mexeu no meio, volta 409 com o estado atual, e o aparelho fica com
ele — nada é sobrescrito sem ser visto. Banco e não memória: o app pode estar no endereço da rede (5000) e o site no
publicado (5010), que são processos separados.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from ..extensions import db
from ..models import RetiradaAssistida
from ..utils.time_service import TimeService

ORIGENS = ("app", "site")
VALIDADE = timedelta(hours=24)  # igual à fila do app (services/filaSaida.js) e ao rascunho do site
TRAVA = timedelta(seconds=60)
LIMITE_BYTES = 256 * 1024


class Recusada(Exception):
    def __init__(self, mensagem: str, status: int, registro: dict[str, Any] | None = None) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status
        self.registro = registro or {"versao": 0, "ativa": False}


def _agora():
    return TimeService.now_db()


def _registro(matricula: str) -> RetiradaAssistida | None:
    return RetiradaAssistida.query.filter_by(matricula=str(matricula or "").strip()).first()


def _viva(registro: RetiradaAssistida | None, agora) -> bool:
    return bool(registro is not None and registro.ativa and registro.atualizado_em
                and agora - registro.atualizado_em <= VALIDADE)


def _trava(registro: RetiradaAssistida | None, agora) -> str | None:
    if registro is None or not registro.trava_ate or registro.trava_ate <= agora:
        return None
    return registro.trava_origem


def _mensagem_trava(origem: str | None) -> str:
    return "A SAÍDA ESTÁ SENDO REGISTRADA NO COMPUTADOR." if origem == "site" else "A SAÍDA ESTÁ SENDO REGISTRADA NO APP."


def _estado_salvo(registro: RetiradaAssistida | None) -> dict[str, Any]:
    try:
        estado = json.loads(registro.estado or "{}") if registro is not None else {}
    except ValueError:
        estado = {}
    return estado if isinstance(estado, dict) else {}


def limpar_estado(bruto: Any) -> dict[str, Any]:
    """Só as chaves conhecidas, cada uma no tipo certo."""
    bruto = bruto if isinstance(bruto, dict) else {}
    grupos = [grupo for grupo in bruto.get("grupos") or [] if isinstance(grupo, dict)] if isinstance(bruto.get("grupos"), list) else []
    for grupo in grupos:
        grupo["itens"] = [item for item in grupo.get("itens") or [] if isinstance(item, dict)] if isinstance(grupo.get("itens"), list) else []
    return {
        "tipo": bruto.get("tipo") if bruto.get("tipo") in ("retirada", "devolucao") else "retirada",
        "grupos": [grupo for grupo in grupos if grupo["itens"]],
        "atual": bruto.get("atual") if isinstance(bruto.get("atual"), dict) else {},
        "digitando": bruto.get("digitando") if isinstance(bruto.get("digitando"), dict) else None,
    }


def tem_conteudo(estado: dict[str, Any]) -> bool:
    if estado["grupos"]:
        return True
    atual = estado["atual"]
    if str(atual.get("local") or "").strip():
        return True
    retirante = atual.get("retirante")
    if isinstance(retirante, dict) and str(retirante.get("matricula") or "").strip():
        return True
    digitando = estado["digitando"]
    return bool(digitando and str(digitando.get("codigo") or "").strip())


def como_dict(registro: RetiradaAssistida | None, agora=None) -> dict[str, Any]:
    agora = agora or _agora()
    if registro is None:
        return {"versao": 0, "ativa": False}
    viva = _viva(registro, agora)
    return {
        "versao": int(registro.versao or 0),
        "ativa": viva,
        "origem": registro.origem,
        "autor": registro.autor,
        "motivo": registro.motivo,
        "trava": _trava(registro, agora) if viva else None,
        "estado": _estado_salvo(registro) if viva else {},
    }


def ler(matricula: str, desde: int | None = None) -> dict[str, Any]:
    """Estado atual; com `desde` igual à versão, só {"versao", "mudou": False} (a consulta de cada segundo)."""
    registro = _registro(matricula)
    versao = int(registro.versao or 0) if registro is not None else 0
    if desde is not None and desde == versao:
        return {"versao": versao, "mudou": False}
    return como_dict(registro)


def gravar(matricula: str, *, origem: str, autor: Any, estado: Any, base: Any = None, motivo: str | None = None) -> dict[str, Any]:
    if origem not in ORIGENS:
        raise Recusada("ORIGEM INVÁLIDA.", 400)
    autor = str(autor or "")[:40]
    agora = _agora()
    registro = _registro(matricula)
    viva = _viva(registro, agora)
    estado = limpar_estado(estado)
    registrada = motivo == "registrada"

    if origem == "site":
        if not viva:
            raise Recusada("A RETIRADA ASSISTIDA JÁ TERMINOU.", 409, como_dict(registro, agora))
        anterior = _estado_salvo(registro)
        # O site não mexe no que o app está digitando agora nem no tipo da operação.
        estado["digitando"] = anterior.get("digitando") if isinstance(anterior.get("digitando"), dict) else None
        estado["tipo"] = anterior.get("tipo") if anterior.get("tipo") in ("retirada", "devolucao") else estado["tipo"]
        if registrada:
            estado["digitando"] = None
    trava = _trava(registro, agora) if viva else None
    if trava and registro is not None and registro.trava_autor != autor:
        raise Recusada(_mensagem_trava(trava), 423, como_dict(registro, agora))
    if viva and not registrada and base is not None:
        try:
            base_int = int(base)
        except (TypeError, ValueError):
            base_int = -1
        if base_int != int(registro.versao or 0):
            raise Recusada("A RETIRADA MUDOU NO OUTRO APARELHO.", 409, como_dict(registro, agora))

    conteudo = tem_conteudo(estado)
    if not conteudo and not viva and not registrada:
        return como_dict(registro, agora)  # nada começado e nada para encerrar: não cria linha nem sobe a versão
    texto = json.dumps(estado, ensure_ascii=False, separators=(",", ":"))
    if len(texto.encode("utf-8")) > LIMITE_BYTES:
        raise Recusada("RETIRADA GRANDE DEMAIS PARA O PAINEL.", 413, como_dict(registro, agora))

    if registro is None:
        registro = RetiradaAssistida(matricula=str(matricula).strip(), versao=0)
        db.session.add(registro)
    registro.versao = int(registro.versao or 0) + 1
    registro.estado = texto
    registro.origem = origem
    registro.autor = autor
    registro.ativa = conteudo
    registro.motivo = "registrada" if registrada else (None if conteudo else "vazia")
    if registrada or not conteudo:
        registro.trava_origem = registro.trava_autor = None
        registro.trava_ate = None
    registro.atualizado_em = agora
    db.session.commit()
    return como_dict(registro, agora)


def travar(matricula: str, *, origem: str, autor: Any) -> dict[str, Any]:
    """Antes de registrar: o outro lado para de mexer e não registra a mesma lista. Sem assistida viva, nada a travar."""
    autor = str(autor or "")[:40]
    agora = _agora()
    registro = _registro(matricula)
    if not _viva(registro, agora):
        if origem == "site":
            raise Recusada("A RETIRADA ASSISTIDA JÁ TERMINOU.", 409, como_dict(registro, agora))
        return como_dict(registro, agora)
    trava = _trava(registro, agora)
    if trava and registro.trava_autor != autor:
        raise Recusada(_mensagem_trava(trava), 423, como_dict(registro, agora))
    registro.trava_origem, registro.trava_autor, registro.trava_ate = origem, autor, agora + TRAVA
    registro.versao = int(registro.versao or 0) + 1
    registro.origem, registro.autor, registro.motivo = origem, autor, None
    registro.atualizado_em = agora
    db.session.commit()
    return como_dict(registro, agora)


def soltar(matricula: str, *, autor: Any) -> dict[str, Any]:
    """O registro não foi adiante (erro de rede, nada saiu): tira a trava sem mexer na lista."""
    autor = str(autor or "")[:40]
    agora = _agora()
    registro = _registro(matricula)
    if registro is not None and registro.trava_autor == autor and registro.trava_ate:
        registro.trava_origem = registro.trava_autor = None
        registro.trava_ate = None
        registro.versao = int(registro.versao or 0) + 1
        registro.atualizado_em = agora
        db.session.commit()
    return como_dict(registro, agora)


def para_o_site(dados: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta o que só o site mostra: foto, preço e se é ferramenta de cada item; rosto e setor de cada pessoa; e
    quanto cada local já gastou hoje (services/valor_local.py)."""
    estado = dados.get("estado") or {}
    if not dados.get("ativa") or not isinstance(estado, dict):
        return dados
    from flask import url_for

    from ..models import Item, Usuario
    from .tool_custody_service import ToolCustodyService
    from .valor_local import chave_local, e_ferramenta, preco_unitario, valores_do_dia

    grupos = estado.get("grupos") or []
    atual = estado.get("atual") or {}
    digitando = estado.get("digitando") or {}
    codigos = {str(linha.get("codigo") or "").strip() for grupo in grupos for linha in grupo.get("itens") or []}
    if digitando.get("codigo"):
        codigos.add(str(digitando.get("codigo")).strip())
    itens: dict[str, Any] = {}
    for codigo in sorted(c for c in codigos if c):
        item = db.session.get(Item, codigo)
        if item is None:
            continue
        foto = str(item.foto_path or "").strip().lstrip("/")
        if foto.lower().startswith("static/"):
            foto = foto[len("static/"):]
        itens[codigo] = {
            "descricao": item.descricao,
            "foto_url": url_for("static", filename=foto) if foto else None,
            "preco": preco_unitario(item) or None,
            "ferramenta": e_ferramenta(item),
        }
    matriculas = {str(grupo.get("matricula") or "").strip() for grupo in grupos}
    retirante = atual.get("retirante") if isinstance(atual.get("retirante"), dict) else {}
    if retirante.get("matricula"):
        matriculas.add(str(retirante.get("matricula")).strip())
    pessoas: dict[str, Any] = {}
    for matricula in sorted(m for m in matriculas if m):
        usuario = db.session.get(Usuario, matricula)
        if usuario is None:
            continue
        rosto = ToolCustodyService.get_employee_photo_path(matricula)
        pessoas[matricula] = {
            "nome": usuario.nome,
            "setor": str(usuario.setor or "").upper(),
            "rosto_url": url_for("static", filename=str(rosto).lstrip("/")) if rosto else None,
        }
    locais = [grupo.get("local") for grupo in grupos] + [atual.get("local")]
    locais = [local for local in locais if chave_local(local)]
    dados = dict(dados)
    dados["itens"] = itens
    dados["pessoas"] = pessoas
    dados["hoje"] = valores_do_dia(locais=locais) if locais else {}
    return dados
