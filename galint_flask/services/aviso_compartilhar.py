"""Compartilhar de novo uma saída, retirada ou devolução a partir do aviso (app 2.8.0, 01/12/2026).

Pedido do usuário: "lá em avisos, no app, o card da saída, da retirada, da devolução tem que ter um ícone de
compartilhar, porque caso alguém não consiga ver ou fique muito tempo sem verificar, eu vou lá, coloco a data,
pesquiso o dia e a hora da saída de tal material, pego ele e recompartilho no WhatsApp".

O aviso guarda só um resumo (num aviso de várias saídas, a galeria traz no máximo 4 itens e só os que têm foto).
Aqui a mensagem sai dos registros de verdade (Saida / InventarioEvento), com a data e a hora do movimento, no
mesmo formato que o app usa ao registrar (src/utils/shareWhatsApp.js monta o texto com o que voltar daqui).
Quem registrou não fica gravado na saída: a linha "Registrado por" não vai no compartilhamento de novo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import GalintNotifyMessage, GalintNotifyRecipient, InventarioEvento, Item, Saida, Usuario
from .material_return_metadata import extract_material_return_metadata, format_material_return_actor_label
from .operation_visual_payload import operation_visual_payload_service as visual

CUSTODIA_TEXTO = {"temporaria": "diária", "permanente": "permanente"}


class NaoCompartilhavel(Exception):
    """O aviso não é de saída, retirada ou devolução (ou o movimento não existe mais)."""


def _quando(momento: datetime | None) -> str | None:
    if not momento:
        return None
    return f"{momento:%d/%m/%Y} às {momento:%H:%M}"


def _e_ferramenta(item: Item | None) -> bool:
    return "ferrament" in ((item.categoria if item else "") or "").lower()


def _foto(item: Item | None) -> str | None:
    foto = visual._photo_payload(item)
    return foto.get("foto_url") or foto.get("foto_path")


def _nome(matricula: str | None) -> str | None:
    if not matricula:
        return None
    usuario = Usuario.query.get(matricula)
    return (usuario.nome if usuario and usuario.nome else matricula).strip()


def _saidas(saida_ids: list[int]) -> dict[str, Any]:
    saidas = Saida.query.filter(Saida.id_saida.in_(saida_ids)).order_by(Saida.data_saida, Saida.id_saida).all()
    if not saidas:
        raise NaoCompartilhavel("Essa saída não existe mais.")
    grupos: list[dict[str, Any]] = []
    por_chave: dict[tuple[str, str], dict[str, Any]] = {}
    fotos: list[str] = []
    for saida in saidas:
        item = saida.item or Item.query.get(saida.codigo_item)
        colaborador = _nome(saida.matricula)
        local = (saida.local_servico or "").strip()
        chave = (colaborador or "", local)
        grupo = por_chave.get(chave)
        if grupo is None:
            grupo = {"retiradoPor": colaborador, "local": local or None, "items": []}
            por_chave[chave] = grupo
            grupos.append(grupo)
        ferramenta = _e_ferramenta(item)
        grupo["items"].append({
            "codigo": saida.codigo_item or "",
            "descricao": item.descricao if item else (saida.codigo_item or "Item"),
            "quantidade": visual.format_saida_quantity_display(saida, item) or "",
            "ferramenta": ferramenta,
            "custodia": CUSTODIA_TEXTO.get((saida.tipo_custodia or "").lower()) if ferramenta else None,
        })
        foto = _foto(item)
        if foto and foto not in fotos:
            fotos.append(foto)
    return {"tipo": "saida", "grupos": grupos, "quando": _quando(saidas[0].data_saida), "fotos": fotos}


def _devolucao(evento_id: int) -> dict[str, Any]:
    evento = InventarioEvento.query.get(evento_id)
    tipo = ((evento.tipo if evento else "") or "").lower()
    if evento is None or "devolucao" not in tipo:
        raise NaoCompartilhavel("Só saídas, retiradas e devoluções podem ser compartilhadas.")
    item = Item.query.get(evento.codigo_item) if evento.codigo_item else None
    devolvido_por = None
    if tipo == "devolucao_material":
        metadados = extract_material_return_metadata(evento.descricao)
        if metadados:
            quem = metadados["returner"].get("matricula") or evento.matricula
            devolvido_por = metadados["returner"].get("raw") or format_material_return_actor_label(nome=_nome(quem), matricula=quem)
    devolvido_por = devolvido_por or _nome(evento.matricula)
    foto = _foto(item)
    return {
        "tipo": "devolucao",
        "devolucao": {
            "codigo": evento.codigo_item or "",
            "descricao": item.descricao if item else (evento.codigo_item or "Item"),
            "quantidade": visual._format_balance(evento.quantidade, item.unidade if item else None) or "",
            "ferramenta": tipo == "devolucao_ferramenta" or _e_ferramenta(item),
            "devolvidoPor": devolvido_por,
        },
        "quando": _quando(evento.data_evento),
        "fotos": [foto] if foto else [],
    }


def _devolucoes(event_ids: list[int]) -> dict[str, Any]:
    """Devolução de várias ferramentas de uma vez (card de Custódia Diária, 09/12/2026): um bloco por quem devolveu,
    para o app montar uma imagem única (returnManyMessage)."""
    eventos = (
        InventarioEvento.query.filter(InventarioEvento.id_evento.in_(event_ids))
        .order_by(InventarioEvento.data_evento, InventarioEvento.id_evento)
        .all()
    )
    eventos = [evento for evento in eventos if "devolucao" in ((evento.tipo or "").lower())]
    if not eventos:
        raise NaoCompartilhavel("Essa devolução não existe mais.")
    grupos: list[dict[str, Any]] = []
    por_pessoa: dict[str, dict[str, Any]] = {}
    fotos: list[str] = []
    for evento in eventos:
        item = Item.query.get(evento.codigo_item) if evento.codigo_item else None
        tipo = (evento.tipo or "").lower()
        devolvido_por = None
        if tipo == "devolucao_material":
            metadados = extract_material_return_metadata(evento.descricao)
            if metadados:
                quem = metadados["returner"].get("matricula") or evento.matricula
                devolvido_por = metadados["returner"].get("raw") or format_material_return_actor_label(nome=_nome(quem), matricula=quem)
        devolvido_por = devolvido_por or _nome(evento.matricula) or ""
        grupo = por_pessoa.get(devolvido_por)
        if grupo is None:
            grupo = {"devolvidoPor": devolvido_por or None, "items": []}
            por_pessoa[devolvido_por] = grupo
            grupos.append(grupo)
        grupo["items"].append({
            "codigo": evento.codigo_item or "",
            "descricao": item.descricao if item else (evento.codigo_item or "Item"),
            "quantidade": visual._format_balance(evento.quantidade, item.unidade if item else None) or "",
            "ferramenta": tipo == "devolucao_ferramenta" or _e_ferramenta(item),
        })
        foto = _foto(item)
        if foto and foto not in fotos:
            fotos.append(foto)
    return {"tipo": "devolucao_lote", "grupos": grupos, "quando": _quando(eventos[0].data_evento), "fotos": fotos}


def montar(*, matricula: str, message_id: int) -> dict[str, Any]:
    """Conteúdo para compartilhar o aviso `message_id` da pessoa. Levanta LookupError se o aviso não é dela."""
    recebido = GalintNotifyRecipient.query.filter_by(matricula=matricula, message_id=message_id).first()
    if recebido is None:
        raise LookupError("Aviso não encontrado.")
    mensagem: GalintNotifyMessage = recebido.message
    payload = mensagem.payload or {}
    tipo = str(payload.get("kind") or "").lower()
    if tipo in {"withdrawal", "permanent_custody"} and payload.get("saidaId"):
        return _saidas([int(payload["saidaId"])])
    if tipo == "withdrawal_batch" and payload.get("saidaIds"):
        return _saidas([int(valor) for valor in payload["saidaIds"]])
    if tipo == "inventory_event" and payload.get("eventId"):
        return _devolucao(int(payload["eventId"]))
    if tipo == "inventory_batch" and payload.get("eventIds"):
        return _devolucoes([int(valor) for valor in payload["eventIds"]])
    raise NaoCompartilhavel("Só saídas, retiradas e devoluções podem ser compartilhadas.")
