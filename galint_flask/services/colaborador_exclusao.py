"""Exclusão do cadastro pela página do colaborador (02/12/2026).

Pedido do usuário: "quero que seja fácil excluir do sistema. e antes da exclusão total será gerado um pdf, completo de
tudo que tirou devolveu ... após a geração do pdf, será excluído por definitivo."

Escolhas dele:
- "some a pessoa, fica o histórico": o cadastro sai das listas, das buscas, do app e do login (sem senha, sem crachá,
  sessões do app encerradas); as saídas, devoluções e relatórios continuam com o nome;
- ferramenta ainda em custódia: "será dado baixa" (devolução) antes do PDF, que já sai com essas devoluções.

Ordem: baixa nas ferramentas → PDF (com cópia em instance/exclusoes) → exclusão. Se a baixa falhar em alguma, nada é
excluído e o aviso diz qual; se o PDF não sair, também não.

A exclusão antiga de Usuários (services/users.py, delete_user) apagava a linha, tirava a matrícula das saídas (o nome
sumia dos relatórios) e apagava as retiradas de ferramenta; ela não é mais chamada pela tela.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import DevicePushToken, DeviceSession, TelegramUser, Usuario
from ..utils.time_service import TimeService
from .colaborador_extrato import gerar_pdf, montar_extrato


@dataclass
class ResultadoExclusao:
    pdf: bytes
    nome_arquivo: str
    caminho_copia: Path | None
    ferramentas_baixadas: int


def _slug(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", sem_acento).strip("-").upper() or "COLABORADOR"


def _dar_baixa_nas_ferramentas(
    matricula: str,
    observacao: str,
    ferramentas_devolvidas: set[tuple[str, int]],
) -> int:
    from .ferramentas import ferramentas_service
    from .tool_custody_service import tool_custody_service

    detalhes = tool_custody_service.get_employee_details(matricula) or {}
    ferramentas_ativas = {
        (str(ferramenta.get("source") or "saida"), int(ferramenta["saida_id"])): ferramenta
        for ferramenta in detalhes.get("active_tools") or []
        if ferramenta.get("saida_id") not in (None, "")
    }
    inexistentes = ferramentas_devolvidas - ferramentas_ativas.keys()
    if inexistentes:
        raise ValueError("A lista de ferramentas mudou. Atualize a página e confira a custódia novamente.")

    baixadas = 0
    falhas: list[str] = []
    for fonte, registro in ferramentas_devolvidas:
        ferramenta = ferramentas_ativas[(fonte, registro)]
        try:
            if fonte == "retirada_ferramenta":
                ferramentas_service.devolver_ferramenta(registro, observacao)
            else:
                tool_custody_service.register_return(registro, observacao)
            baixadas += 1
        except ValueError as exc:
            if "já foi devolvida" in str(exc).lower():
                continue
            db.session.rollback()
            falhas.append(f"{ferramenta.get('descricao') or ferramenta.get('codigo_item')}: {exc}")
    if falhas:
        raise ValueError(
            "Não deu para devolver: " + "; ".join(falhas[:3]) + (" …" if len(falhas) > 3 else "")
            + ". O cadastro não foi excluído."
        )
    return baixadas


def excluir_colaborador(
    matricula: str,
    *,
    por: Usuario,
    ferramentas_devolvidas: set[tuple[str, int]] | None = None,
) -> ResultadoExclusao:
    usuario = db.session.get(Usuario, matricula)
    if usuario is None:
        raise ValueError("Colaborador não encontrado.")
    if usuario.excluido:
        raise ValueError(f"{usuario.nome} já foi excluído.")
    if usuario.matricula == getattr(por, "matricula", None):
        raise ValueError("Não dá para excluir o próprio cadastro.")

    agora = TimeService.now_db()
    baixadas = _dar_baixa_nas_ferramentas(
        matricula,
        f"Devolução na exclusão do cadastro ({por.nome})",
        ferramentas_devolvidas or set(),
    )

    extrato = montar_extrato(matricula)
    extrato.ex_funcionario = True
    pdf = gerar_pdf(extrato, titulo="EXTRATO FINAL DO COLABORADOR (CADASTRO EXCLUÍDO)", gerado_por=por.nome)
    nome_arquivo = f"EXTRATO-{_slug(usuario.nome)}-{matricula}-{agora.strftime('%Y%m%d-%H%M')}.pdf"

    caminho_copia: Path | None = None
    try:
        pasta = Path(current_app.instance_path) / "exclusoes"
        pasta.mkdir(parents=True, exist_ok=True)
        caminho_copia = pasta / nome_arquivo
        caminho_copia.write_bytes(pdf)
    except OSError:
        current_app.logger.exception("Não deu para guardar a cópia do PDF da exclusão de %s", matricula)
        caminho_copia = None

    usuario = db.session.get(Usuario, matricula)
    usuario.excluido_em = agora
    usuario.excluido_por = por.matricula
    usuario.senha_hash = None
    usuario.barcode_token = None
    usuario.active_session_id = None
    usuario.is_admin = 0
    usuario.pode_ajustar_estoque = 0
    usuario.app_so_retirada = 0
    usuario.pode_enviar_nf = 0
    usuario.plantao_inicio = None
    usuario.plantao_fim = None
    DeviceSession.query.filter(DeviceSession.user_id == matricula, DeviceSession.status == "active").update(
        {"status": "revoked", "revoked_at": agora, "revoked_by": por.matricula, "revoke_reason": "Cadastro excluído"},
        synchronize_session=False,
    )
    DevicePushToken.query.filter_by(matricula=matricula).update({"ativo": False}, synchronize_session=False)
    TelegramUser.query.filter_by(matricula=matricula).update({"enabled": False}, synchronize_session=False)
    db.session.commit()

    try:
        from .tool_custody_service import ToolCustodyService

        ToolCustodyService.delete_employee_photo(matricula)
    except Exception:
        current_app.logger.warning("Não deu para apagar a foto de %s", matricula)

    current_app.logger.info(
        "Cadastro %s (%s) excluído por %s; %d ferramenta(s) devolvida(s); PDF em %s",
        matricula, usuario.nome, por.matricula, baixadas, caminho_copia,
    )
    return ResultadoExclusao(pdf=pdf, nome_arquivo=nome_arquivo, caminho_copia=caminho_copia, ferramentas_baixadas=baixadas)
