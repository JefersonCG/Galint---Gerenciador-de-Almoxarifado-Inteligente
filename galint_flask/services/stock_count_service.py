"""Contagem física de um item: consulta e gravação, iguais no site e no app.

O site (modal da busca do topo) e o app (tela "Conferência física") leem o código de
barras da planilha, mostram o saldo do sistema e gravam a quantidade contada pelo motor
auditado de ajuste (`apply_admin_item_adjustments`). Este módulo é o ponto comum: o que
muda entre os dois é só a origem registrada na auditoria e a forma de montar a URL da foto.
"""
from __future__ import annotations

from typing import Any

from ..models import Item
from .inventory import inventory_service

SOURCE_WEB_MODAL = "barcode_stock_count_modal"
SOURCE_MOBILE_APP = "barcode_stock_count_mobile"

MOTIVO_BY_SOURCE = {
    SOURCE_WEB_MODAL: "Contagem física pelo modal de código de barras",
    SOURCE_MOBILE_APP: "Contagem física pelo app (código de barras)",
}


NO_PERMISSION_MESSAGE = (
    "Você pode consultar, mas não alterar o estoque. "
    "Peça a um administrador para marcar \"Pode alterar o estoque\" no seu cadastro."
)


class StockCountError(ValueError):
    """Erro que vira mensagem para quem está contando (status HTTP junto)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def can_adjust_stock(user: Any) -> bool:
    """Gravar a contagem: administradores sempre; os demais só com "Pode alterar o estoque".

    Até 21/11/2026 qualquer usuário logado gravava. A partir daí, por decisão do usuário, a consulta
    continua livre e a gravação depende da permissão marcada em Usuários.
    """
    if user is None:
        return False
    return bool(getattr(user, "is_admin", 0)) or bool(getattr(user, "pode_ajustar_estoque", 0))


def ensure_can_adjust_stock(user: Any) -> None:
    if not can_adjust_stock(user):
        raise StockCountError(NO_PERMISSION_MESSAGE, status=403)


def photo_static_path(item: Item) -> str | None:
    """Caminho da foto dentro de /static (sem barra inicial nem prefixo "static/")."""
    path = str(getattr(item, "foto_path", None) or "").strip().lstrip("/")
    if path.lower().startswith("static/"):
        path = path[len("static/"):]
    return path or None


ULTIMAS_NFS_LIMITE = 3


def _quantidade_texto(quantidade: Any, unidade: Any) -> str:
    """"2 UN", "1,5 M": número sem zeros à toa e a unidade como veio na NF."""
    try:
        valor = float(quantidade or 0.0)
    except (TypeError, ValueError):
        valor = 0.0
    texto = f"{valor:.3f}".rstrip("0").rstrip(".") or "0"
    texto = texto.replace(".", ",")
    rotulo = str(unidade or "").strip()
    return f"{texto} {rotulo}".strip()


def ultimas_entradas(codigo: str, *, limite: int = ULTIMAS_NFS_LIMITE) -> list[dict[str, Any]]:
    """Últimas NFs (ou documentos) em que o item entrou, da mais nova para a mais antiga.

    Pedido do usuário em 15/12/2026: na conferência, depois de achar o item, ver de onde veio o
    que está na prateleira. A data é a do recebimento; sem ela, a da emissão; sem as duas, a do
    lançamento. A mesma lista serve ao modal do site e ao app (o snapshot é um só).
    """
    from ..extensions import db
    from ..models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem

    codigo_norm = str(codigo or "").strip()
    if not codigo_norm:
        return []

    data_documento = db.func.coalesce(DocumentoEntradaEstoque.data_recebimento, DocumentoEntradaEstoque.data_emissao)
    linhas = (
        db.session.query(DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem)
        .join(DocumentoEntradaEstoqueItem, DocumentoEntradaEstoqueItem.documento_id == DocumentoEntradaEstoque.id_documento)
        .filter(DocumentoEntradaEstoqueItem.codigo_item == codigo_norm)
        .order_by(data_documento.desc().nullslast(), DocumentoEntradaEstoqueItem.id_documento_item.desc())
        .limit(max(int(limite or 0), 0))
        .all()
    )

    return [_entrada(documento, linha) for documento, linha in linhas]


def _entrada(documento: Any, linha: Any) -> dict[str, Any]:
    data_ref = (
        documento.data_recebimento
        or documento.data_emissao
        or (linha.criado_em.date() if getattr(linha, "criado_em", None) else None)
    )
    return {
        "numero": documento.numero_documento,
        "tipo_documento": documento.tipo_documento,
        "data": data_ref.isoformat() if data_ref else None,
        "data_display": data_ref.strftime("%d/%m/%Y") if data_ref else None,
        "quantidade": float(linha.quantidade) if linha.quantidade is not None else None,
        "unidade": linha.unidade_quantidade,
        "quantidade_display": _quantidade_texto(linha.quantidade, linha.unidade_quantidade),
        "fornecedor": documento.nome_emitente(),
        # Chave de acesso da NF-e (15/12/2026): vai no cartão em imagem da saída, para consultar a
        # nota pela chave sem precisar do sistema.
        "chave_acesso": str(documento.chave_acesso or "").strip() or None,
    }


def ultimas_entradas_de_varios(codigos: Any, *, limite: int = ULTIMAS_NFS_LIMITE) -> dict[str, list[dict[str, Any]]]:
    """`ultimas_entradas` de muitos itens numa consulta só: {código: [entradas, da mais nova para a mais antiga]}.

    Para o relatório da categoria em imagem (23/12/2026, "coloque numero das NF e chave de acesso!!!"): uma consulta
    por item seriam 237 idas ao banco só no Material Elétrico. Mesma ordem e mesmos campos da lista da conferência.
    """
    from ..extensions import db
    from ..models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem

    lista = sorted({str(codigo or "").strip() for codigo in (codigos or []) if str(codigo or "").strip()})
    limite = max(int(limite or 0), 0)
    resultado: dict[str, list[dict[str, Any]]] = {codigo: [] for codigo in lista}
    if not lista or not limite:
        return resultado
    data_documento = db.func.coalesce(DocumentoEntradaEstoque.data_recebimento, DocumentoEntradaEstoque.data_emissao)
    for parte in range(0, len(lista), 500):
        linhas = (
            db.session.query(DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem)
            .join(DocumentoEntradaEstoqueItem, DocumentoEntradaEstoqueItem.documento_id == DocumentoEntradaEstoque.id_documento)
            .filter(DocumentoEntradaEstoqueItem.codigo_item.in_(lista[parte:parte + 500]))
            .order_by(DocumentoEntradaEstoqueItem.codigo_item, data_documento.desc().nullslast(),
                      DocumentoEntradaEstoqueItem.id_documento_item.desc())
            .all()
        )
        for documento, linha in linhas:
            do_item = resultado.setdefault(str(linha.codigo_item), [])
            if len(do_item) < limite:
                do_item.append(_entrada(documento, linha))
    return resultado


def item_snapshot(item: Item) -> dict[str, Any]:
    """O que a tela de contagem mostra do item (sem a URL da foto, que cada lado monta)."""
    try:
        snapshot = inventory_service.get_stock_count_snapshot(item.codigo_item)
    except ValueError as exc:
        raise StockCountError(str(exc), status=404) from exc
    return {
        "codigo": snapshot["codigo"],
        "descricao": snapshot["descricao"],
        "unidade": snapshot["unidade"],
        "saldo": snapshot["saldo_exibido"],
        "saldo_display": snapshot["saldo_display"],
        "input": snapshot["admin_balance_input"],
        "pre_cadastro_pendente": snapshot["pre_cadastro_pendente"],
        # A lista de NFs é um extra: falha nela não pode tirar do ar a contagem (o saldo e a foto
        # são o que a pessoa está esperando com o material na mão).
        "ultimas_nfs": _ultimas_entradas_seguras(snapshot["codigo"]),
    }


def _ultimas_entradas_seguras(codigo: str) -> list[dict[str, Any]]:
    import logging

    try:
        return ultimas_entradas(codigo)
    except Exception:
        logging.getLogger(__name__).exception("Conferência: falha ao listar as últimas NFs de %s", codigo)
        return []


def build_adjustment_payload(data: Any) -> dict[str, Any]:
    """Traduz o corpo enviado pela tela para o formato do motor de ajuste."""
    if not isinstance(data, dict):
        raise StockCountError("Informe a contagem física do item.")
    mode = str(data.get("mode") or "").strip().lower()
    if mode == "packages_plus_internal":
        return {
            "admin_balance_mode": mode,
            "admin_balance_packaging_quantity": data.get("package_quantity"),
            "admin_balance_internal_extra": data.get("internal_quantity"),
        }
    if mode == "direct":
        return {
            "admin_balance_mode": mode,
            "admin_balance_direct_value": data.get("quantity"),
        }
    raise StockCountError("Modo de contagem inválido.")


def apply_count(
    codigo: str,
    data: Any,
    *,
    user_id: str,
    user_name: str | None,
    source: str,
    route: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    extra_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Grava a quantidade contada. Erros de validação do motor viram StockCountError."""
    adjustment_payload = build_adjustment_payload(data)
    audit_context = {
        "source": source,
        "route": route,
        "user_id": user_id,
        "user_name": user_name,
        "ip_address": ip_address,
        "user_agent": user_agent,
    }
    if extra_audit:
        audit_context.update(extra_audit)
    try:
        result = inventory_service.apply_admin_item_adjustments(
            codigo_atual=codigo,
            novo_codigo=None,
            novo_saldo=None,
            adjustment_payload=adjustment_payload,
            matricula=user_id,
            motivo=MOTIVO_BY_SOURCE.get(source, "Contagem física"),
            audit_context=audit_context,
        )
    except StockCountError:
        raise
    except ValueError as exc:
        raise StockCountError(str(exc)) from exc
    marcar_conferido(str(result.get("codigo_atual") or codigo), user_id=user_id, source=source, alterou=bool(result.get("changed")))
    return result


def marcar_conferido(codigo: str, *, user_id: str | None, source: str | None, alterou: bool) -> None:
    """Grava que o item foi contado agora (08/12/2026), para sair do "Saldo a conferir" mesmo quando o saldo já estava
    certo (a contagem igual não grava ajuste). Falha aqui não desfaz a contagem."""
    import logging

    from ..extensions import db
    from ..models import ConferenciaSaldo
    from .balance_provider import balance_provider

    try:
        item = db.session.get(Item, codigo)
        if item is None:
            return
        saldo = float(balance_provider.get_balance(codigo, item=item).quantity_base or 0.0)
        db.session.add(ConferenciaSaldo(
            codigo_item=codigo,
            saldo_base=saldo,
            alterou=alterou,
            matricula=(str(user_id or "").strip() or None),
            origem=(str(source or "").strip()[:40] or None),
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        logging.getLogger(__name__).exception("Saldo a conferir: falha ao marcar %s como conferido", codigo)
