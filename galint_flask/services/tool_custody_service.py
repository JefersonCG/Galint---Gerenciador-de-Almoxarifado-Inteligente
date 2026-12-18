"""Serviço para controle de custódia de ferramentas."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from flask import current_app
from sqlalchemy import func, or_
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import Entrada, Item, RetiradaFerramenta, Saida, Usuario, InventarioEvento
from ..services.inventory import MovimentoPayload, inventory_service
from ..services.item_foto_service import ItemFotoService
from ..utils.time_service import TimeService


LOST_BROKEN_EVENT_TYPES = ("quebra_ferramenta",)


def _normalize_loss_damage_kind(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in {"perda", "perdida", "lost"}:
        return "perdida"
    return "quebrada"


def _loss_damage_label(kind: str | None) -> str:
    return "Perdida" if _normalize_loss_damage_kind(kind) == "perdida" else "Quebrada"


def _parse_loss_damage_description(value: str | None) -> dict[str, str | None]:
    text = (value or "").strip()
    parsed: dict[str, str | None] = {"kind": None, "motivo": text or None, "saida_id": None, "source": None}
    if not text:
        return parsed

    parts = [part.strip() for part in text.split("|")]
    remaining: list[str] = []
    for part in parts:
        lower = part.lower()
        if lower.startswith("tipo:"):
            parsed["kind"] = _normalize_loss_damage_kind(part.split(":", 1)[1])
        elif lower.startswith("motivo:"):
            parsed["motivo"] = part.split(":", 1)[1].strip() or None
        elif lower.startswith("saida:"):
            parsed["saida_id"] = part.split(":", 1)[1].strip() or None
            parsed["source"] = "saida"
        elif lower.startswith("retirada_ferramenta:"):
            parsed["saida_id"] = part.split(":", 1)[1].strip() or None
            parsed["source"] = "retirada_ferramenta"
        else:
            remaining.append(part)

    if not parsed.get("motivo") and remaining:
        parsed["motivo"] = " | ".join(remaining).strip() or None
    if not parsed.get("kind"):
        lower_text = text.lower()
        parsed["kind"] = "perdida" if "perd" in lower_text else "quebrada"
    return parsed


def _format_loss_damage_description(*, kind: str, motivo: str, source: str, record_id: int) -> str:
    source_label = "retirada_ferramenta" if source == "retirada_ferramenta" else "saida"
    return f"Tipo: {_loss_damage_label(kind)} | Motivo: {motivo.strip()} | {source_label}:{int(record_id)}"


# ---------------------------------------------------------------- o que fecha uma retirada (07/12/2026)
#
# Pedido do usuário: cada perda é a perda de uma retirada. Ele pega o ponteiro, devolve, pega de novo, perde, recebe
# outro do estoque e perde de novo: são duas perdas, em datas e locais diferentes, e cada uma conta uma vez ("pega os
# dados mais precisos, que é a mesma ferramenta, e as datas diferentes e os locais que são diferentes").
#
# Antes, qualquer evento do mesmo item e da mesma pessoa depois de uma saída a fechava. Quem estava com duas iguais e
# perdia uma ficava com as duas fechadas como perdidas (a perda contava duas vezes e a outra sumia da ficha). Agora:
# - a perda ou quebra fecha só a retirada dela: a gravada no registro (`saida:<id>` ou `retirada_ferramenta:<id>`;
#   retirada do módulo que é cópia de uma saída vale pela saída) ou, no registro antigo sem vínculo, a última saída da
#   ferramenta da pessoa antes da perda (a mesma da lista de perdas);
# - a retirada do módulo que o registro da perda fechou (status "devolvida" com a descrição da perda) não conta como
#   devolução das outras;
# - devolução e reparo fecham como antes (a devolução do app vale para várias de uma vez).

TIPOS_QUE_FECHAM = ("devolucao_ferramenta", "devolucao_material", "quebra_ferramenta", "reparo_ferramenta")
MESMA_RETIRADA = timedelta(minutes=5)  # saída e retirada do módulo gravadas juntas (colaborador_extrato.MESMO_MOVIMENTO)


def e_registro_de_perda(texto: str | None) -> bool:
    """Descrição gravada pelo registro de perda ou quebra ("Tipo: Perdida | Motivo: ... | saida:12")."""
    minusculo = str(texto or "").strip().lower()
    return minusculo.startswith("tipo:") and "motivo:" in minusculo


def vinculo_da_perda(descricao: str | None) -> tuple[str, int] | None:
    """("saida" | "retirada_ferramenta", id) gravado na perda; None no registro antigo sem vínculo."""
    lido = _parse_loss_damage_description(descricao)
    origem, ident = lido.get("source"), str(lido.get("saida_id") or "").strip()
    if origem in ("saida", "retirada_ferramenta") and ident.isdigit():
        return str(origem), int(ident)
    return None


def dono_da_perda(evento: InventarioEvento) -> tuple[str, int] | None:
    """A retirada a que pertence a perda ou quebra; None para devolução e reparo (e perda sem saída para achar)."""
    if evento.tipo != "quebra_ferramenta":
        return None
    vinculo = vinculo_da_perda(evento.descricao)
    if vinculo and vinculo[0] == "saida":
        return vinculo
    if vinculo:
        retirada = db.session.get(RetiradaFerramenta, vinculo[1])
        if retirada is None or retirada.data_retirada is None:
            return vinculo
        copia = (
            db.session.query(Saida.id_saida)
            .filter(
                Saida.matricula == retirada.matricula,
                Saida.codigo_item == retirada.codigo_item,
                Saida.data_saida >= retirada.data_retirada - MESMA_RETIRADA,
                Saida.data_saida <= retirada.data_retirada + MESMA_RETIRADA,
            )
            .order_by(Saida.data_saida.asc())
            .first()
        )
        return ("saida", int(copia[0])) if copia else vinculo
    ultima = (
        db.session.query(Saida.id_saida)
        .filter(
            Saida.matricula == evento.matricula,
            Saida.codigo_item == evento.codigo_item,
            Saida.data_saida <= evento.data_evento,
        )
        .order_by(Saida.data_saida.desc(), Saida.id_saida.desc())
        .first()
    )
    return ("saida", int(ultima[0])) if ultima else None


def evento_que_fecha(
    matricula: str | None, codigo_item: str | None, data_base: datetime | None, *,
    saida_id: int | None = None, retirada_id: int | None = None, mais_recente: bool = False,
) -> InventarioEvento | None:
    """O evento (devolução, perda, quebra ou reparo) que fecha esta retirada; None se ela segue aberta."""
    if not matricula or not codigo_item or data_base is None:
        return None
    ordem = InventarioEvento.data_evento.desc() if mais_recente else InventarioEvento.data_evento.asc()
    eventos = (
        db.session.query(InventarioEvento)
        .filter(
            InventarioEvento.matricula == matricula,
            InventarioEvento.codigo_item == codigo_item,
            InventarioEvento.tipo.in_(TIPOS_QUE_FECHAM),
            InventarioEvento.data_evento >= data_base,
        )
        .order_by(ordem, InventarioEvento.id_evento)
        .all()
    )
    proprios = {("saida", saida_id), ("retirada_ferramenta", retirada_id)}
    for evento in eventos:
        dono = dono_da_perda(evento)
        if dono is None or dono in proprios:
            return evento
    return None


def retirada_devolvida_depois(matricula: str | None, codigo_item: str | None, data_base: datetime | None) -> int | None:
    """Retirada do módulo devolvida (ou em reparo) depois da saída; a que o registro de perda fechou não conta."""
    if not matricula or not codigo_item or data_base is None:
        return None
    fechadas = (
        db.session.query(RetiradaFerramenta)
        .filter(
            RetiradaFerramenta.codigo_item == codigo_item,
            RetiradaFerramenta.matricula == matricula,
            RetiradaFerramenta.status.in_(["devolvida", "para_reparo"]),
            RetiradaFerramenta.data_retirada >= data_base,
        )
        .order_by(RetiradaFerramenta.data_retirada.asc())
        .all()
    )
    for retirada in fechadas:
        if not (retirada.status == "devolvida" and e_registro_de_perda(retirada.observacao_devolucao)):
            return int(retirada.id)
    return None


class ToolCustodyService:
    """Gerencia custódia de ferramentas por funcionário."""

    _PERMANENT_MARKERS = (
        "responsab",
        "uso no condominio",
        "uso no condomínio",
        "uso no condomin",
        "uso exclusivo",
        "ficou sob",
        "permanente",
    )
    _EMPLOYEE_PHOTO_DIR = ("uploads", "funcionarios")

    @staticmethod
    def _build_employee_initials(nome: str | None) -> str:
        partes = [parte[:1].upper() for parte in (nome or "").split() if parte.strip()]
        if not partes:
            return "FN"
        return "".join(partes[:2])

    @classmethod
    def _employee_photo_folder(cls) -> Path:
        folder = Path(current_app.root_path) / "static"
        for segment in cls._EMPLOYEE_PHOTO_DIR:
            folder /= segment
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    @classmethod
    def _employee_photo_candidates(cls, matricula: str) -> list[Path]:
        matricula_segura = secure_filename(matricula or "")
        if not matricula_segura:
            return []

        folder = cls._employee_photo_folder()
        return sorted(folder.glob(f"{matricula_segura}.*"), key=lambda item: item.stat().st_mtime, reverse=True)

    @classmethod
    def get_employee_photo_path(cls, matricula: str) -> str | None:
        """Foto do colaborador; sem foto, o avatar escolhido no cadastro (09/12/2026, services/avatares.py)."""
        return cls.get_employee_real_photo_path(matricula) or cls.get_employee_avatar_path(matricula)

    @classmethod
    def get_employee_real_photo_path(cls, matricula: str) -> str | None:
        candidatos = cls._employee_photo_candidates(matricula)
        if not candidatos:
            return None

        return "/".join([*cls._EMPLOYEE_PHOTO_DIR, candidatos[0].name])

    @classmethod
    def get_employee_avatar_path(cls, matricula: str) -> str | None:
        from . import avatares

        chave = str(matricula or "").strip()
        if not chave:
            return None
        try:
            usuario = db.session.get(Usuario, chave)
        except Exception:  # banco ainda sem a coluna (antes de religar) ou sessão com erro: fica sem avatar
            return None
        return avatares.do_usuario(usuario) if usuario is not None else None

    @classmethod
    def delete_employee_photo(cls, matricula: str) -> bool:
        candidatos = cls._employee_photo_candidates(matricula)
        if not candidatos:
            return False

        removed = False
        for candidato in candidatos:
            try:
                candidato.unlink()
                removed = True
            except OSError:
                current_app.logger.warning("Não foi possível remover foto do funcionário %s", matricula)
        return removed

    @classmethod
    def upload_employee_photo(cls, file: Any, matricula: str) -> str:
        valido, mensagem = ItemFotoService.validar_arquivo(file)
        if not valido:
            raise ValueError(mensagem)

        matricula_segura = secure_filename(matricula or "")
        if not matricula_segura:
            raise ValueError("Matrícula inválida para foto")

        if not getattr(file, "filename", None):
            raise ValueError("Arquivo de foto não informado")

        folder = cls._employee_photo_folder()
        for existente in cls._employee_photo_candidates(matricula_segura):
            try:
                existente.unlink()
            except OSError:
                current_app.logger.warning("Não foi possível substituir foto do funcionário %s", matricula_segura)

        extensao = secure_filename(file.filename).rsplit('.', 1)[1].lower()
        filename = f"{matricula_segura}.{extensao}"
        file_path = folder / filename
        file.save(str(file_path))

        return "/".join([*cls._EMPLOYEE_PHOTO_DIR, filename])

    @classmethod
    def is_permanent_custody(cls, *, tipo_custodia_raw: str | None = None, local_servico: str | None = None, observacao: str | None = None, days_in_use: int = 0) -> bool:
        raw = (tipo_custodia_raw or "").strip().lower()
        if raw == "permanente":
            return True

        texto = f"{local_servico or ''} {observacao or ''}".lower()
        if any(marker in texto for marker in cls._PERMANENT_MARKERS):
            return True

        return False

    @classmethod
    def _infer_tipo_custodia(cls, saida: Saida, days_in_use: int) -> str:
        if cls.is_permanent_custody(
            tipo_custodia_raw=getattr(saida, "tipo_custodia", None),
            local_servico=saida.local_servico,
            observacao=saida.observacao,
            days_in_use=days_in_use,
        ):
            return "permanente"
        return "temporaria"

    @staticmethod
    def _normalize_custody_type(value: str | None) -> str:
        raw = (value or "").strip().lower()
        if raw in {"diaria", "diária", "daily", "d"}:
            return "temporaria"
        if raw in {"perm", "p"}:
            return "permanente"
        if raw not in {"temporaria", "permanente"}:
            return "temporaria"
        return raw

    @staticmethod
    def get_all_employees_with_tools() -> list[dict[str, Any]]:
        """Retorna todos os funcionários que possuem ferramentas ativas."""
        # Buscar saídas sem devolução (ferramentas ativas)
        query = (
            db.session.query(
                Usuario.matricula,
                Usuario.nome,
                Usuario.setor,
                Usuario.cargo,
                func.count(Saida.id_saida).label("total_ferramentas"),
                func.min(Saida.data_saida).label("mais_antiga"),
            )
            .join(Saida, Usuario.matricula == Saida.matricula)
            .join(Item, Saida.codigo_item == Item.codigo_item)
            .filter(func.lower(Item.categoria).contains("ferrament"))
            .group_by(Usuario.matricula, Usuario.nome, Usuario.setor, Usuario.cargo)
            .order_by(Usuario.nome)
        )
        
        results = query.all()
        employees = []
        
        for row in results:
            # Verificar se tem ferramentas sem devolução
            active_tools = ToolCustodyService._get_active_tools_for_employee(row.matricula)
            if not active_tools:
                continue
                
            days_oldest = (TimeService.now_db() - row.mais_antiga).days if row.mais_antiga else 0
            
            # Contar alertas apenas em ferramentas temporárias atrasadas.
            alerts = sum(1 for tool in active_tools if tool.get("is_alert", False))
            
            # Separar por tipo de custódia
            tools_temporaria = [t for t in active_tools if t.get("tipo_custodia") == "temporaria"]
            tools_permanente = [t for t in active_tools if t.get("tipo_custodia") == "permanente"]
            
            employees.append({
                "matricula": row.matricula,
                "nome": row.nome,
                "setor": row.setor or "N/D",
                "cargo": row.cargo or "N/D",
                "total_ferramentas": len(active_tools),
                "days_oldest": days_oldest,
                "has_alerts": alerts > 0,
                "alerts_count": alerts,
                "tools": active_tools,
                "has_temporaria": len(tools_temporaria) > 0,
                "has_permanente": len(tools_permanente) > 0,
                "total_temporaria": len(tools_temporaria),
                "total_permanente": len(tools_permanente),
            })
        
        return employees

    @staticmethod
    def get_daily_custody_feed_items() -> list[dict[str, Any]]:
        """Retorna itens de custódia diária ativos para painéis operacionais."""
        employees = ToolCustodyService.get_all_employees_with_tools()
        itens: list[dict[str, Any]] = []

        for employee in employees:
            matricula_full = employee.get("matricula") or ""
            matricula_short = (
                matricula_full[-5:] if isinstance(matricula_full, str) and len(matricula_full) >= 5 else matricula_full
            )

            for tool in employee.get("tools", []):
                if tool.get("tipo_custodia") == "permanente":
                    continue

                data_saida = tool.get("data_saida")
                dias_em_uso = int(tool.get("days_in_use") or 0)

                itens.append(
                    {
                        "id": tool.get("saida_id"),
                        "source": "saida",
                        "codigo": tool.get("codigo_item"),
                        "descricao": tool.get("descricao") or "",
                        "observacao": tool.get("observacao") or "",
                        "foto_path": tool.get("foto_path") or None,
                        "quantidade": tool.get("quantidade") or 0,
                        "usuario": employee.get("nome") or "",
                        "matricula": matricula_short,
                        "matricula_full": matricula_full,
                        "local_servico": tool.get("local_servico") or "Não informado",
                        "data_retirada_iso": TimeService.isoformat_utc(data_saida),
                        "dias_em_uso": dias_em_uso,
                        "atrasada": bool(tool.get("is_alert", False)),
                        "data_prevista_devolucao": None,
                    }
                )

        pares_ja_no_feed = {
            (str(i.get("matricula_full") or ""), str(i.get("codigo") or ""))
            for i in itens
            if i.get("matricula_full") and i.get("codigo")
        }

        retiradas_abertas = (
            db.session.query(RetiradaFerramenta, Item, Usuario)
            .join(Item, RetiradaFerramenta.codigo_item == Item.codigo_item)
            .join(Usuario, RetiradaFerramenta.matricula == Usuario.matricula)
            .filter(
                RetiradaFerramenta.status.in_(["em_uso", "atrasada"]),
                func.lower(Item.categoria).contains("ferrament"),
            )
            .order_by(RetiradaFerramenta.data_retirada.desc())
            .all()
        )

        # A mesma retirada gravada também como saída (até 5 minutos, metade delas): vale a saída. Antes a devolução
        # pelo app fechava a saída e a cópia da retirada seguia "em uso" na ficha e aqui (PONTEIRO SEXTAVADO do VICTOR,
        # devolvido às 10:21 de 07/12/2026), e um "Baixar / devolver" nela poria +1 no estoque.
        saidas_dos_pares: dict[tuple[str, str], list[datetime]] = {}
        if retiradas_abertas:
            matriculas_abertas = {str(usuario.matricula) for _, _, usuario in retiradas_abertas}
            codigos_abertos = {str(item.codigo_item) for _, item, _ in retiradas_abertas}
            for matricula_saida, codigo_saida, data_saida in (
                db.session.query(Saida.matricula, Saida.codigo_item, Saida.data_saida)
                .filter(Saida.matricula.in_(matriculas_abertas), Saida.codigo_item.in_(codigos_abertos))
                .all()
            ):
                saidas_dos_pares.setdefault((str(matricula_saida), str(codigo_saida)), []).append(data_saida)

        for retirada, item, usuario in retiradas_abertas:
            matricula_full = usuario.matricula or ""
            matricula_short = (
                matricula_full[-5:]
                if isinstance(matricula_full, str) and len(matricula_full) >= 5
                else matricula_full
            )
            key = (str(matricula_full), str(item.codigo_item))
            if key in pares_ja_no_feed:
                continue
            if retirada.data_retirada is not None and any(
                data_saida is not None and abs(data_saida - retirada.data_retirada) <= timedelta(minutes=5)
                for data_saida in saidas_dos_pares.get(key, ())
            ):
                continue

            try:
                dias_em_uso = int((TimeService.now_db() - retirada.data_retirada).days)
            except Exception:
                dias_em_uso = 0

            if ToolCustodyService.is_permanent_custody(
                tipo_custodia_raw=None,
                local_servico=getattr(retirada, "local_servico", None),
                observacao=getattr(retirada, "observacao", None),
                days_in_use=dias_em_uso,
            ):
                continue

            data_prevista = getattr(retirada, "data_prevista_devolucao", None)
            if data_prevista is not None:
                atrasada = date.today() > data_prevista
            else:
                atrasada = dias_em_uso > 30

            itens.append(
                {
                    "id": retirada.id,
                    "source": "retirada_ferramenta",
                    "codigo": item.codigo_item,
                    "descricao": item.descricao or "",
                    "observacao": getattr(retirada, "observacao", "") or "",
                    "foto_path": item.foto_path or None,
                    "quantidade": retirada.quantidade or 0,
                    "usuario": usuario.nome or "",
                    "matricula": matricula_short,
                    "matricula_full": matricula_full,
                    "local_servico": getattr(retirada, "local_servico", None) or "Não informado",
                    "data_retirada_iso": TimeService.isoformat_utc(getattr(retirada, "data_retirada", None)),
                    "dias_em_uso": dias_em_uso,
                    "atrasada": bool(atrasada),
                    "data_prevista_devolucao": TimeService.isoformat_utc(datetime.combine(data_prevista, datetime.min.time())) if data_prevista is not None else None,
                }
            )

        return itens

    @staticmethod
    def _parse_feed_datetime(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return TimeService.to_utc(parsed).replace(tzinfo=None)
        except Exception:
            return None

    @staticmethod
    def _get_daily_feed_tools_for_employee(matricula: str) -> list[dict[str, Any]]:
        """Monta a lista da ficha usando a mesma fonte da custódia diária do dashboard."""
        matricula_norm = str(matricula or "").strip()
        if not matricula_norm:
            return []

        feed_items = [
            item for item in ToolCustodyService.get_daily_custody_feed_items()
            if str(item.get("matricula_full") or "").strip() == matricula_norm
        ]
        if not feed_items:
            return []

        codes = sorted({str(item.get("codigo") or "").strip() for item in feed_items if item.get("codigo")})
        item_lookup = {
            item.codigo_item: item
            for item in Item.query.filter(Item.codigo_item.in_(codes)).all()
        } if codes else {}

        tools: list[dict[str, Any]] = []
        for feed_item in feed_items:
            codigo = str(feed_item.get("codigo") or "").strip()
            item = item_lookup.get(codigo)
            data_saida = ToolCustodyService._parse_feed_datetime(feed_item.get("data_retirada_iso"))
            try:
                days_in_use = int(feed_item.get("dias_em_uso") or 0)
            except (TypeError, ValueError):
                days_in_use = 0

            tools.append({
                "saida_id": feed_item.get("id"),
                "source": feed_item.get("source") or "saida",
                "codigo_item": codigo,
                "descricao": feed_item.get("descricao") or (item.descricao if item else ""),
                "categoria": (item.categoria if item else None) or "Ferramentas",
                "marca": (item.marca if item else None) or "N/D",
                "foto_path": feed_item.get("foto_path") or (item.foto_path if item else None),
                "quantidade": feed_item.get("quantidade") or 0,
                "data_saida": data_saida,
                "data_saida_formatada": TimeService.format_local(data_saida, "%d/%m/%Y %H:%M") if data_saida else "N/D",
                "local_servico": feed_item.get("local_servico") or "Não informado",
                "observacao": feed_item.get("observacao") or "",
                "days_in_use": max(0, days_in_use),
                "is_alert": bool(feed_item.get("atrasada", False)),
                "tipo_custodia": "temporaria",
                "data_prevista_devolucao": feed_item.get("data_prevista_devolucao"),
            })

        tools.sort(
            key=lambda tool: (
                bool(tool.get("is_alert")),
                int(tool.get("days_in_use") or 0),
                tool.get("data_saida") or datetime.min,
            ),
            reverse=True,
        )
        return tools

    @staticmethod
    def list_lost_broken_tools(limit: int | None = 500) -> list[dict[str, Any]]:
        """Lista ferramentas registradas como perdidas ou quebradas."""
        query = (
            db.session.query(InventarioEvento, Item, Usuario)
            .join(Item, InventarioEvento.codigo_item == Item.codigo_item)
            .outerjoin(Usuario, Usuario.matricula == InventarioEvento.matricula)
            .filter(InventarioEvento.tipo.in_(LOST_BROKEN_EVENT_TYPES))
            .order_by(Usuario.nome.asc(), InventarioEvento.data_evento.asc())
        )
        if limit:
            query = query.limit(limit)

        rows: list[dict[str, Any]] = []
        for evento, item, usuario in query.all():
            parsed = _parse_loss_damage_description(evento.descricao)
            source = parsed.get("source") or "saida"
            source_id = parsed.get("saida_id")
            retirada_data = None
            local_servico = None
            observacao_saida = None

            if source == "retirada_ferramenta" and source_id:
                retirada = RetiradaFerramenta.query.get(int(source_id)) if str(source_id).isdigit() else None
                if retirada:
                    retirada_data = retirada.data_retirada
                    local_servico = retirada.local_servico
                    observacao_saida = retirada.observacao
            elif source_id:
                saida = Saida.query.get(int(source_id)) if str(source_id).isdigit() else None
                if saida:
                    retirada_data = saida.data_saida
                    local_servico = saida.local_servico
                    observacao_saida = saida.observacao

            if retirada_data is None:
                fallback_saida = (
                    db.session.query(Saida)
                    .filter(
                        Saida.codigo_item == evento.codigo_item,
                        Saida.matricula == evento.matricula,
                        Saida.data_saida <= evento.data_evento,
                    )
                    .order_by(Saida.data_saida.desc())
                    .first()
                )
                if fallback_saida:
                    retirada_data = fallback_saida.data_saida
                    local_servico = fallback_saida.local_servico
                    observacao_saida = fallback_saida.observacao

            quantidade = float(evento.quantidade or 0.0)
            valor_unitario = None
            valor_fonte = "Sem valor"
            for attr, fonte in (
                ("preco_compra_unitario_base", "NF/compra"),
                ("preco_compra_unitario", "NF/compra"),
                ("preco_reposicao_unitario_base", "Estimado/reposição"),
                ("preco_reposicao_unitario", "Estimado/reposição"),
            ):
                try:
                    candidate = float(getattr(item, attr, None) or 0.0)
                except (TypeError, ValueError):
                    candidate = 0.0
                if candidate > 0:
                    valor_unitario = candidate
                    valor_fonte = fonte
                    break

            rows.append(
                {
                    "event_id": evento.id_evento,
                    "kind": _normalize_loss_damage_kind(parsed.get("kind")),
                    "kind_label": _loss_damage_label(parsed.get("kind")),
                    "motivo": parsed.get("motivo") or "Motivo não informado",
                    "codigo_item": item.codigo_item,
                    "descricao": item.descricao or "Ferramenta",
                    "marca": item.marca or "N/D",
                    "foto_path": item.foto_path or None,
                    "quantidade": quantidade,
                    "valor_unitario": valor_unitario,
                    "valor_total": (valor_unitario * quantidade) if valor_unitario is not None else None,
                    "valor_fonte": valor_fonte,
                    "matricula": evento.matricula or "N/D",
                    "colaborador": usuario.nome if usuario else (evento.matricula or "N/D"),
                    "setor": usuario.setor if usuario else "N/D",
                    "local_servico": local_servico or "Não informado",
                    "observacao_saida": observacao_saida or "",
                    "data_retirada": retirada_data,
                    "data_retirada_label": TimeService.format_local(retirada_data, "%d/%m/%Y %H:%M") if retirada_data else "N/D",
                    "data_evento": evento.data_evento,
                    "data_evento_label": TimeService.format_local(evento.data_evento, "%d/%m/%Y %H:%M"),
                }
            )

        rows.sort(key=lambda row: (row.get("colaborador") or "", row.get("data_retirada") or row.get("data_evento") or datetime.min, row.get("local_servico") or ""))
        return rows

    @staticmethod
    def _get_active_tools_for_employee(matricula: str) -> list[dict[str, Any]]:
        """Retorna ferramentas ativas (sem devolução) de um funcionário."""
        # Buscar todas as saídas de ferramentas
        saidas = (
            db.session.query(Saida, Item)
            .join(Item, Saida.codigo_item == Item.codigo_item)
            .filter(
                Saida.matricula == matricula,
                func.lower(Item.categoria).contains("ferrament")
            )
            .order_by(Saida.data_saida.desc())
            .all()
        )
        
        active_tools = []
        
        for saida, item in saidas:
            # Devolução, reparo ou a perda/quebra DESTA saída (07/12/2026: a perda de outra não fecha esta).
            devolucao = evento_que_fecha(matricula, saida.codigo_item, saida.data_saida, saida_id=saida.id_saida)

            # Compatibilidade (legado mobile): algumas devoluções antigas de ferramentas geravam
            # Entrada com NF = NULL. Isso não deve ser tratado como "adição" no histórico, mas
            # precisamos reconhecer como devolução para não bloquear a custódia.
            entrada_legado = (
                db.session.query(Entrada.id_entrada)
                .filter(
                    Entrada.codigo_item == saida.codigo_item,
                    Entrada.matricula == matricula,
                    Entrada.nota_fiscal.is_(None),
                    Entrada.data_entrada >= saida.data_saida,
                )
                .first()
            )

            retirada_devolvida = retirada_devolvida_depois(matricula, saida.codigo_item, saida.data_saida)

            if not devolucao and not entrada_legado and not retirada_devolvida:
                days_in_use = (TimeService.now_db() - saida.data_saida).days
                # Tratar NULL como 'temporaria' (getattr não trata None)
                tipo_custodia = ToolCustodyService._infer_tipo_custodia(saida, days_in_use)
                
                # Alertas só para ferramentas temporárias
                is_alert = (tipo_custodia == 'temporaria' and days_in_use > 30)
                
                active_tools.append({
                    "saida_id": saida.id_saida,
                    "source": "saida",
                    "codigo_item": item.codigo_item,
                    "descricao": item.descricao,
                    "categoria": item.categoria,
                    "marca": item.marca or "N/D",
                    "foto_path": item.foto_path,
                    "quantidade": saida.quantidade,
                    "data_saida": saida.data_saida,
                    "data_saida_formatada": TimeService.format_local(saida.data_saida, "%d/%m/%Y %H:%M"),
                    "local_servico": saida.local_servico or "Não informado",
                    "observacao": saida.observacao or "",
                    "days_in_use": days_in_use,
                    "is_alert": is_alert,
                    "tipo_custodia": tipo_custodia,
                })
        
        return active_tools

    @staticmethod
    def _get_active_tool_saida(saida_id: int) -> tuple[Saida, Item]:
        """Localiza uma saída de ferramenta ainda ativa na custódia."""
        row = (
            db.session.query(Saida, Item)
            .join(Item, Saida.codigo_item == Item.codigo_item)
            .filter(Saida.id_saida == saida_id)
            .first()
        )

        if not row:
            raise ValueError("Saída não encontrada")

        saida, item = row
        if "ferrament" not in str(item.categoria or "").lower():
            raise ValueError("Saída não é ferramenta")

        devolucao = evento_que_fecha(saida.matricula, saida.codigo_item, saida.data_saida, saida_id=saida.id_saida)

        entrada_legado = (
            db.session.query(Entrada.id_entrada)
            .filter(
                Entrada.codigo_item == saida.codigo_item,
                Entrada.matricula == saida.matricula,
                Entrada.nota_fiscal.is_(None),
                Entrada.data_entrada >= saida.data_saida,
            )
            .first()
        )

        retirada_fechada = retirada_devolvida_depois(saida.matricula, saida.codigo_item, saida.data_saida)

        if devolucao or entrada_legado or retirada_fechada:
            raise ValueError("Ferramenta já não está ativa em custódia")

        return saida, item

    @staticmethod
    def add_tool_to_employee(
        *,
        matricula: str,
        codigo_item: str,
        quantidade: int = 1,
        tipo_custodia: str = "temporaria",
        local_servico: str | None = None,
        observacao: str | None = None,
        atividade_operacional: str | None = None,
        ordem_servico: str | None = None,
        centro_custo: str | None = None,
        skip_notification: bool = False,
    ) -> int:
        """Adiciona uma ferramenta diretamente à custódia de um funcionário.

        skip_notification e o contexto operacional (18/12/2026) servem à atribuição em lote da lista de itens, que
        avisa uma vez só no fim (views/inventory.py, registrar_saida_lote).
        """
        codigo_norm = (codigo_item or "").strip()
        matricula_norm = (matricula or "").strip()
        tipo_norm = ToolCustodyService._normalize_custody_type(tipo_custodia)

        if not matricula_norm:
            raise ValueError("Funcionário não informado")
        if not codigo_norm:
            raise ValueError("Ferramenta não informada")

        usuario = Usuario.query.get(matricula_norm)
        if not usuario:
            raise ValueError("Funcionário não encontrado")

        item = Item.query.get(codigo_norm)
        if not item:
            raise ValueError("Ferramenta não encontrada")
        if "ferrament" not in str(item.categoria or "").lower():
            raise ValueError("O item selecionado não é uma ferramenta")

        item_data = inventory_service.get_item(codigo_norm)
        if item_data and item_data.get("is_available") is False:
            raise ValueError(
                str(
                    item_data.get("unavailable_detail")
                    or item_data.get("unavailable_reason")
                    or "Ferramenta indisponível para retirada."
                )
            )

        try:
            quantidade_int = int(quantidade)
        except (TypeError, ValueError):
            raise ValueError("Quantidade inválida")

        if quantidade_int < 1:
            raise ValueError("Quantidade deve ser maior que zero")

        observacao_norm = (observacao or "").strip() or None
        local_norm = (local_servico or "").strip() or None

        saida_id = inventory_service.registrar_saida(
            MovimentoPayload(
                codigo=codigo_norm,
                quantidade=float(quantidade_int),
                matricula=matricula_norm,
                observacao=observacao_norm,
                local_servico=local_norm,
                tipo_custodia=tipo_norm,
                canal_saida="ferramentas",
                atividade_operacional=(atividade_operacional or "").strip() or None,
                ordem_servico=(ordem_servico or "").strip() or None,
                centro_custo=(centro_custo or "").strip() or None,
            ),
            skip_notification=skip_notification,
        )

        if tipo_norm != "permanente":
            retirada = RetiradaFerramenta(
                codigo_item=codigo_norm,
                matricula=matricula_norm,
                quantidade=quantidade_int,
                local_servico=local_norm,
                observacao=observacao_norm,
                data_prevista_devolucao=date.today(),
                status="em_uso",
            )
            db.session.add(retirada)
            db.session.commit()

        return int(saida_id)

    @staticmethod
    def transfer_tool(
        *,
        saida_id: int,
        nova_matricula: str,
        local_servico: str | None = None,
        observacao: str | None = None,
    ) -> int:
        """Transfere a custódia de uma ferramenta para outro funcionário."""
        saida, item = ToolCustodyService._get_active_tool_saida(saida_id)

        nova_matricula_norm = (nova_matricula or "").strip()
        if not nova_matricula_norm:
            raise ValueError("Informe o funcionário de destino")
        if str(saida.matricula or "").strip() == nova_matricula_norm:
            raise ValueError("Selecione um funcionário diferente do atual")

        usuario_atual = Usuario.query.get(saida.matricula)
        usuario_destino = Usuario.query.get(nova_matricula_norm)
        if not usuario_destino:
            raise ValueError("Funcionário de destino não encontrado")

        try:
            quantidade_float = float(saida.quantidade or 0)
        except (TypeError, ValueError):
            quantidade_float = 0.0

        if quantidade_float <= 0:
            raise ValueError("Quantidade inválida para transferência")
        if not quantidade_float.is_integer():
            raise ValueError("Transferência disponível apenas para quantidades inteiras de ferramentas")

        quantidade_int = int(quantidade_float)
        days_in_use = max(0, int((TimeService.now_db() - saida.data_saida).days)) if saida.data_saida else 0
        tipo_custodia = ToolCustodyService._infer_tipo_custodia(saida, days_in_use)

        local_final = (local_servico or saida.local_servico or "").strip() or None
        observacao_norm = (observacao or "").strip()

        origem_label = usuario_atual.nome if usuario_atual else str(saida.matricula or "N/D")
        destino_label = usuario_destino.nome or nova_matricula_norm

        observacao_saida_parts = [f"Transferência de custódia para {destino_label} ({nova_matricula_norm})"]
        if observacao_norm:
            observacao_saida_parts.append(observacao_norm)

        observacao_destino_parts = []
        if str(saida.observacao or "").strip():
            observacao_destino_parts.append(str(saida.observacao).strip())
        observacao_destino_parts.append(f"Transferida de {origem_label} ({saida.matricula})")
        if observacao_norm:
            observacao_destino_parts.append(observacao_norm)

        ToolCustodyService.register_return(saida_id, " | ".join(observacao_saida_parts))

        return ToolCustodyService.add_tool_to_employee(
            matricula=nova_matricula_norm,
            codigo_item=item.codigo_item,
            quantidade=quantidade_int,
            tipo_custodia=tipo_custodia,
            local_servico=local_final,
            observacao=" | ".join(part for part in observacao_destino_parts if part),
        )

    @staticmethod
    def get_employee_details(matricula: str) -> dict[str, Any] | None:
        """Retorna detalhes completos de um funcionário e suas ferramentas."""
        usuario = Usuario.query.get(matricula)
        if not usuario:
            return None
        
        active_tools = ToolCustodyService._get_active_tools_for_employee(matricula)
        history = ToolCustodyService._get_employee_history(matricula, days=30)
        
        # Separar por tipo de custódia
        tools_permanente = [t for t in active_tools if t.get("tipo_custodia") == "permanente"]
        legacy_temporaria = [t for t in active_tools if t.get("tipo_custodia") != "permanente"]
        dashboard_temporaria = ToolCustodyService._get_daily_feed_tools_for_employee(matricula)
        tools_temporaria = []
        seen_daily_keys: set[tuple[str, str]] = set()
        for tool in [*dashboard_temporaria, *legacy_temporaria]:
            source = str(tool.get("source") or "saida")
            record_id = str(tool.get("saida_id") or "")
            key = (source, record_id or str(tool.get("codigo_item") or ""))
            if key in seen_daily_keys:
                continue
            seen_daily_keys.add(key)
            tools_temporaria.append(tool)

        active_tools = [*tools_permanente, *tools_temporaria]
        overdue_count = sum(1 for tool in tools_temporaria if tool.get("is_alert"))
        average_daily_days = round(
            sum(tool.get("days_in_use", 0) for tool in tools_temporaria) / len(tools_temporaria),
            1,
        ) if tools_temporaria else 0
        longest_open_days = max((tool.get("days_in_use", 0) for tool in active_tools), default=0)

        return_actions = sum(1 for item in history if item.get("tipo") == "Devolveu")
        repair_actions = sum(1 for item in history if item.get("tipo") == "Enviou para Reparo")
        damage_actions = sum(1 for item in history if item.get("tipo") == "Quebrou/Danificou")

        performance_score = 100
        performance_score -= overdue_count * 18
        performance_score -= repair_actions * 7
        performance_score -= damage_actions * 10
        performance_score += min(return_actions * 2, 8)
        performance_score = max(0, min(100, performance_score))

        if performance_score >= 85:
            performance_label = "Excelente controle"
            performance_tone = "success"
        elif performance_score >= 70:
            performance_label = "Operação estável"
            performance_tone = "info"
        elif performance_score >= 50:
            performance_label = "Ponto de atenção"
            performance_tone = "warning"
        else:
            performance_label = "Risco elevado"
            performance_tone = "danger"

        timeline = []
        for item in history:
            tipo = item.get("tipo") or "Ação"
            if tipo == "Devolveu":
                icon = "bi-arrow-return-left"
                accent = "success"
            elif tipo == "Enviou para Reparo":
                icon = "bi-wrench-adjustable-circle"
                accent = "info"
            elif tipo == "Quebrou/Danificou":
                icon = "bi-exclamation-octagon"
                accent = "warning"
            else:
                icon = "bi-clock-history"
                accent = "secondary"

            timeline.append({
                **item,
                "icon": icon,
                "accent": accent,
            })

        cargo_display = usuario.cargo or usuario.setor or "N/D"
        photo_path = ToolCustodyService.get_employee_photo_path(usuario.matricula)
        
        return {
            "matricula": usuario.matricula,
            "nome": usuario.nome,
            "setor": usuario.setor or "N/D",
            "cargo": usuario.cargo or "N/D",
            "cargo_display": cargo_display,
            "initials": ToolCustodyService._build_employee_initials(usuario.nome),
            "photo_path": photo_path,
            "active_tools": active_tools,
            "tools_permanente": tools_permanente,
            "tools_temporaria": tools_temporaria,
            "history": history,
            "timeline": timeline,
            "total_active": len(active_tools),
            "total_history": len(history),
            "kpis": {
                "permanent_count": len(tools_permanente),
                "temporary_count": len(tools_temporaria),
                "overdue_count": overdue_count,
                "average_daily_days": average_daily_days,
                "longest_open_days": longest_open_days,
                "return_actions": return_actions,
                "repair_actions": repair_actions,
                "damage_actions": damage_actions,
                "performance_score": performance_score,
                "performance_label": performance_label,
                "performance_tone": performance_tone,
            },
        }

    @staticmethod
    def _get_employee_history(matricula: str, days: int = 30) -> list[dict[str, Any]]:
        """Retorna histórico de devoluções dos últimos N dias."""
        cutoff = TimeService.now_db() - timedelta(days=days)
        
        devolucoes = (
            db.session.query(InventarioEvento, Item, Usuario)
            .join(Item, InventarioEvento.codigo_item == Item.codigo_item)
            .outerjoin(Usuario, Usuario.matricula == InventarioEvento.matricula)
            .filter(
                InventarioEvento.matricula == matricula,
                InventarioEvento.tipo.in_([
                    "devolucao_ferramenta",
                    "devolucao_material",
                    "devolucao_ferramenta_cancelada",
                    "quebra_ferramenta",
                    "reparo_ferramenta",
                ]),
                InventarioEvento.data_evento >= cutoff,
            )
            .order_by(InventarioEvento.data_evento.desc())
            .all()
        )
        
        history = []
        for evento, item, usuario_dev in devolucoes:
            tipo_label = {
                "devolucao_ferramenta": "Devolveu",
                "devolucao_material": "Devolveu",
                "devolucao_ferramenta_cancelada": "Devolução cancelada",
                "quebra_ferramenta": "Quebrou/Danificou",
                "reparo_ferramenta": "Enviou para Reparo",
            }.get(evento.tipo, "Ação")
            
            history.append({
                "data": evento.data_evento,
                "tipo": tipo_label,
                "descricao": item.descricao,
                "observacao": evento.descricao or "",
                "devolvido_por": usuario_dev.nome if usuario_dev else None,
                "matricula_dev": usuario_dev.matricula if usuario_dev else None,
            })
        
        return history

    @staticmethod
    def register_return(
        retirada_id: int,
        observacao: str | None = None,
        *,
        devolvedor_matricula: str | None = None,
        notificar: bool = True,
    ) -> int | None:
        """Registra devolução de ferramenta (custódia diária).

        Importante: os endpoints desta aplicação enviam `Saida.id_saida`.
        Por isso, tentamos resolver primeiro como Saida para evitar colisão
        com `RetiradaFerramenta.id` (pode haver ids iguais em tabelas distintas).

        `notificar=False` não dispara o aviso por item e devolve o id do InventarioEvento criado (ou None quando a
        devolução só concilia, sem evento novo): a baixa de várias ferramentas de uma vez pelo card de Custódia Diária
        junta tudo numa notificação só (09/12/2026, "no apk as notificações ficam separadas").
        """

        def _has_return_evidence(
            matricula: str, codigo_item: str, data_base: datetime, *, saida_id: int | None = None,
            retirada_id: int | None = None,
        ) -> tuple[bool, int | None]:
            # 07/12/2026: a perda de outra retirada da mesma ferramenta não é evidência de devolução desta.
            devolucao_evento = evento_que_fecha(matricula, codigo_item, data_base, saida_id=saida_id, retirada_id=retirada_id)
            if devolucao_evento:
                return True, None

            entrada_legado = (
                db.session.query(Entrada.id_entrada)
                .filter(
                    Entrada.codigo_item == codigo_item,
                    Entrada.matricula == matricula,
                    Entrada.nota_fiscal.is_(None),
                    Entrada.data_entrada >= data_base,
                )
                .order_by(Entrada.data_entrada.asc())
                .first()
            )
            if entrada_legado:
                return True, int(entrada_legado[0])
            return False, None

        def _responsabilidade(owner_matricula: str, descricao: str | None) -> str | None:
            actor_matricula = str(devolvedor_matricula or owner_matricula).strip()
            if not actor_matricula or actor_matricula == str(owner_matricula or "").strip():
                return descricao
            titular = db.session.get(Usuario, owner_matricula)
            ator = db.session.get(Usuario, actor_matricula)
            titular_nome = titular.nome if titular and titular.nome else owner_matricula
            ator_nome = ator.nome if ator and ator.nome else actor_matricula
            parts = [f"Retirado por: {titular_nome}", f"Devolvido por: {ator_nome}"]
            if descricao:
                parts.append(descricao)
            return " | ".join(parts)

        saida = Saida.query.get(retirada_id)
        if saida:
            from .registros_de_teste import MARCADOR

            if saida.observacao == MARCADOR:
                # 07/12/2026: a "devolução" de uma saída de teste punha +1 no estoque (BOMBA SAPO chegou a 8).
                raise ValueError("Saída de teste: exclua pela lixeira na página do colaborador.")
            observacao = _responsabilidade(saida.matricula, observacao)
            # 07/12/2026: o evento fica no TITULAR, como na devolução de material; quem devolveu vai na descrição
            # ("Retirado por X | Devolvido por Y") e no razão. Gravado no devolvedor, a custódia do titular seguia
            # aberta e cada novo "Baixar / devolver" punha +1 no saldo (BOMBA SAPO 400W do RONALDO chegou a 8).
            matricula_ator = str(devolvedor_matricula or saida.matricula)
            matricula_evento = str(saida.matricula or matricula_ator)
            categoria = (saida.item.categoria or "").lower() if saida.item else ""
            if "ferrament" not in categoria:
                raise ValueError("Saída não é ferramenta")

            retirada = (
                RetiradaFerramenta.query
                .filter(
                    RetiradaFerramenta.codigo_item == saida.codigo_item,
                    RetiradaFerramenta.matricula == saida.matricula,
                    RetiradaFerramenta.status.in_(["em_uso", "atrasada"]),
                )
                .order_by(RetiradaFerramenta.data_retirada.desc())
                .first()
            )

            has_evidence, entrada_legado_id = _has_return_evidence(
                saida.matricula,
                saida.codigo_item,
                saida.data_saida,
                saida_id=saida.id_saida,
            )

            # Se a devolução já foi registrada no estoque por outro caminho,
            # só “dá baixa” na custódia (não duplica ajuste no saldo).
            if retirada and has_evidence:
                if retirada.status == "para_reparo":
                    raise ValueError("Ferramenta está marcada para reparo")

                observacao_final = observacao or "Devolução conciliada (já registrada no estoque)"
                if entrada_legado_id:
                    observacao_final = f"{observacao_final} | entrada legada id={entrada_legado_id}"

                retirada.registrar_devolucao(observacao_final)
                db.session.commit()
                return

            # Se não há RetiradaFerramenta aberta, ainda podemos reconciliar a devolução
            # (mantém compatibilidade para casos legados/fora de fluxo).
            if not retirada:
                if has_evidence:
                    raise ValueError("Ferramenta já foi devolvida")

                quantidade_evento = float(saida.quantidade or 1)
                descricao_base = observacao or f"Devolução de Ferramenta: {saida.item.descricao if saida.item else 'Item'}"

                ledger_result = inventory_service.mirror_legacy_movement(
                    product_id=saida.codigo_item or "",
                    movement_type="devolucao",
                    quantity=float(saida.quantidade or 1),
                    payload=MovimentoPayload(
                        codigo=saida.codigo_item or "",
                        quantidade=float(saida.quantidade or 1),
                        matricula=matricula_ator,
                        observacao=descricao_base,
                        is_devolucao=True,
                    ),
                    metadata={"reference_type": "tool_custody_service", "legacy_event_type": "devolucao_ferramenta"},
                )

                evento = InventarioEvento(
                    codigo_item=saida.codigo_item,
                    matricula=matricula_evento,
                    quantidade=quantidade_evento,
                    tipo="devolucao_ferramenta",
                    descricao=descricao_base,
                    data_evento=TimeService.now_db(),
                )
                db.session.add(evento)
                db.session.commit()
                if ledger_result is not None:
                    ledger_result.metadata["reference_id"] = str(evento.id_evento)
                    inventory_service.finalize_ledger_mirror(ledger_result)

                if notificar:
                    try:
                        from ..services.notification_router import NotificationRouterService

                        NotificationRouterService.route_inventory_event(evento.id_evento)
                    except Exception:
                        pass
                return evento.id_evento

            # Fluxo normal quando há custódia aberta e ainda não há devolução registrada.
            if retirada.status == "devolvida":
                raise ValueError("Ferramenta já foi devolvida")
            if retirada.status == "para_reparo":
                raise ValueError("Ferramenta está marcada para reparo")

            retirada.registrar_devolucao(observacao)

            ledger_result = inventory_service.mirror_legacy_movement(
                product_id=retirada.codigo_item or "",
                movement_type="devolucao",
                quantity=float(retirada.quantidade or 1),
                payload=MovimentoPayload(
                    codigo=retirada.codigo_item or "",
                    quantidade=float(retirada.quantidade or 1),
                    matricula=matricula_ator,
                    observacao=observacao or f"Devolução de Ferramenta: {retirada.item.descricao if retirada.item else 'Item'}",
                    is_devolucao=True,
                ),
                metadata={"reference_type": "tool_custody_service", "legacy_event_type": "devolucao_ferramenta"},
            )

            evento = InventarioEvento(
                codigo_item=retirada.codigo_item,
                matricula=matricula_evento,
                quantidade=retirada.quantidade,
                tipo="devolucao_ferramenta",
                descricao=observacao or f"Devolução de Ferramenta: {retirada.item.descricao if retirada.item else 'Item'}",
                data_evento=TimeService.now_db(),
            )
            db.session.add(evento)
            db.session.commit()
            if ledger_result is not None:
                ledger_result.metadata["reference_id"] = str(evento.id_evento)
                inventory_service.finalize_ledger_mirror(ledger_result)

            if notificar:
                try:
                    from ..services.notification_router import NotificationRouterService

                    NotificationRouterService.route_inventory_event(evento.id_evento)
                except Exception:
                    pass
            return evento.id_evento

        # Fallback: compatibilidade para lugares que enviem `RetiradaFerramenta.id`
        retirada = RetiradaFerramenta.query.get(retirada_id)
        if not retirada:
            raise ValueError("Retirada não encontrada")
        observacao = _responsabilidade(retirada.matricula, observacao)
        matricula_ator = str(devolvedor_matricula or retirada.matricula)
        matricula_evento = str(retirada.matricula or matricula_ator)  # titular, como acima

        if retirada.status == "devolvida":
            raise ValueError("Ferramenta já foi devolvida")

        if retirada.status == "para_reparo":
            raise ValueError("Ferramenta está marcada para reparo")

        # Se já existe devolução/entrada legada após a retirada, concilia e não duplica estoque.
        has_evidence, entrada_legado_id = _has_return_evidence(
            retirada.matricula,
            retirada.codigo_item,
            retirada.data_retirada,
            retirada_id=retirada.id,
        )
        if has_evidence:
            observacao_final = observacao or "Devolução conciliada (já registrada no estoque)"
            if entrada_legado_id:
                observacao_final = f"{observacao_final} | entrada legada id={entrada_legado_id}"
            retirada.registrar_devolucao(observacao_final)
            db.session.commit()
            return

        retirada.registrar_devolucao(observacao)

        ledger_result = inventory_service.mirror_legacy_movement(
            product_id=retirada.codigo_item or "",
            movement_type="devolucao",
            quantity=float(retirada.quantidade or 1),
            payload=MovimentoPayload(
                codigo=retirada.codigo_item or "",
                quantidade=float(retirada.quantidade or 1),
                matricula=matricula_ator,
                observacao=observacao or f"Devolução de Ferramenta: {retirada.item.descricao if retirada.item else 'Item'}",
                is_devolucao=True,
            ),
            metadata={"reference_type": "tool_custody_service", "legacy_event_type": "devolucao_ferramenta"},
        )

        evento = InventarioEvento(
            codigo_item=retirada.codigo_item,
            matricula=matricula_evento,
            quantidade=retirada.quantidade,
            tipo="devolucao_ferramenta",
            descricao=observacao or f"Devolução de Ferramenta: {retirada.item.descricao if retirada.item else 'Item'}",
            data_evento=TimeService.now_db(),
        )
        db.session.add(evento)
        db.session.commit()
        if ledger_result is not None:
            ledger_result.metadata["reference_id"] = str(evento.id_evento)
            inventory_service.finalize_ledger_mirror(ledger_result)

        if notificar:
            try:
                from ..services.notification_router import NotificationRouterService

                NotificationRouterService.route_inventory_event(evento.id_evento)
            except Exception:
                pass
        return evento.id_evento

    @staticmethod
    def register_damage(saida_id: int, observacao: str | None = None, *, kind: str = "quebrada", source: str = "saida") -> None:
        """Registra ferramenta quebrada ou perdida sem devolver ao estoque."""
        kind_norm = _normalize_loss_damage_kind(kind)
        source_norm = "retirada_ferramenta" if str(source or "").lower() == "retirada_ferramenta" else "saida"
        motivo = (observacao or "").strip()
        if not motivo:
            raise ValueError("Informe o motivo da quebra ou perda")

        saida = None
        retirada = None
        if source_norm == "retirada_ferramenta":
            retirada = RetiradaFerramenta.query.get(saida_id)
            if not retirada:
                raise ValueError("Retirada não encontrada")
            if retirada.status == "devolvida":
                raise ValueError("Ferramenta já foi devolvida")
            if retirada.status == "para_reparo":
                raise ValueError("Ferramenta já possui ocorrência registrada")
            item = retirada.item
            codigo_item = retirada.codigo_item
            matricula = retirada.matricula
            quantidade = float(retirada.quantidade or 0)
            data_base = retirada.data_retirada
        else:
            saida = Saida.query.get(saida_id)
            if not saida:
                raise ValueError("Saída não encontrada")
            item = saida.item
            codigo_item = saida.codigo_item
            matricula = saida.matricula
            quantidade = float(saida.quantidade or 0)
            data_base = saida.data_saida
            retirada = (
                RetiradaFerramenta.query
                .filter(
                    RetiradaFerramenta.codigo_item == codigo_item,
                    RetiradaFerramenta.matricula == matricula,
                    RetiradaFerramenta.status.in_(["em_uso", "atrasada"]),
                )
                .order_by(RetiradaFerramenta.data_retirada.desc())
                .first()
            )

        # 07/12/2026: perdeu outra igual antes (outra retirada) não impede registrar a perda desta.
        existing_event = evento_que_fecha(
            matricula, codigo_item, data_base,
            saida_id=saida_id if source_norm == "saida" else None,
            retirada_id=saida_id if source_norm == "retirada_ferramenta" else None,
        )
        if existing_event:
            raise ValueError("Ferramenta já possui baixa ou ocorrência registrada")

        descricao_evento = _format_loss_damage_description(
            kind=kind_norm,
            motivo=motivo,
            source=source_norm,
            record_id=saida_id,
        )

        ledger_result = inventory_service.mirror_legacy_movement(
            product_id=codigo_item or "",
            movement_type="ajuste",
            quantity=-float(quantidade or 0),
            payload=MovimentoPayload(
                codigo=codigo_item or "",
                quantidade=float(quantidade or 0),
                matricula=matricula,
                observacao=descricao_evento,
            ),
            metadata={"reference_type": "tool_custody_service", "legacy_event_type": "quebra_ferramenta"},
        )

        if retirada and retirada.status != "devolvida":
            retirada.registrar_devolucao(descricao_evento)
            retirada.observacao_reparo = descricao_evento

        evento = InventarioEvento(
            codigo_item=codigo_item,
            matricula=matricula,
            quantidade=quantidade,
            tipo="quebra_ferramenta",
            descricao=descricao_evento,
            data_evento=TimeService.now_db(),
        )
        
        db.session.add(evento)
        db.session.commit()
        try:
            inventory_service.invalidate_realtime_views()
        except Exception:
            pass
        if ledger_result is not None:
            ledger_result.metadata["reference_id"] = str(evento.id_evento)
            inventory_service.finalize_ledger_mirror(ledger_result)

        try:
            from ..services.telegram_service import TelegramService

            TelegramService.notify_tool_damage(evento.id_evento)
        except Exception:
            pass

    @staticmethod
    def register_repair(saida_id: int, observacao: str | None = None) -> None:
        """Registra envio para reparo."""
        saida = Saida.query.get(saida_id)
        if not saida:
            raise ValueError("Saída não encontrada")
        
        ledger_result = inventory_service.mirror_legacy_movement(
            product_id=saida.codigo_item or "",
            movement_type="ajuste",
            quantity=-float(saida.quantidade or 0),
            payload=MovimentoPayload(
                codigo=saida.codigo_item or "",
                quantidade=float(saida.quantidade or 0),
                matricula=saida.matricula,
                observacao=observacao or f"Enviada para reparo: {saida.item.descricao if saida.item else 'Item'}",
            ),
            metadata={"reference_type": "tool_custody_service", "legacy_event_type": "reparo_ferramenta"},
        )

        evento = InventarioEvento(
            codigo_item=saida.codigo_item,
            matricula=saida.matricula,
            quantidade=saida.quantidade,
            tipo="reparo_ferramenta",
            descricao=observacao or f"Enviada para reparo: {saida.item.descricao if saida.item else 'Item'}",
            data_evento=TimeService.now_db(),
        )
        
        db.session.add(evento)
        db.session.commit()
        if ledger_result is not None:
            ledger_result.metadata["reference_id"] = str(evento.id_evento)
            inventory_service.finalize_ledger_mirror(ledger_result)

        try:
            from ..services.telegram_service import TelegramService

            TelegramService.notify_tool_repair(evento.id_evento)
        except Exception:
            pass

    @staticmethod
    def get_statistics() -> dict[str, Any]:
        """Retorna estatísticas gerais do controle de ferramentas."""
        employees = ToolCustodyService.get_all_employees_with_tools()
        
        total_tools = sum(e["total_ferramentas"] for e in employees)
        total_alerts = sum(e["alerts_count"] for e in employees)
        
        # Devoluções hoje
        today_start = TimeService.now_db().replace(hour=0, minute=0, second=0, microsecond=0)
        returns_today = (
            db.session.query(func.count(InventarioEvento.id_evento))
            .filter(
                InventarioEvento.tipo.in_(["devolucao_ferramenta", "devolucao_material"]),
                InventarioEvento.data_evento >= today_start,
            )
            .scalar()
        ) or 0
        
        return {
            "total_employees": len(employees),
            "total_tools": total_tools,
            "total_alerts": total_alerts,
            "returns_today": returns_today,
        }

    @staticmethod
    def delete_tool_record(saida_id: int) -> None:
        """Exclui registro de saída de ferramenta (APENAS PARA ADMINISTRADORES)."""
        saida = Saida.query.get(saida_id)
        if not saida:
            raise ValueError("Registro não encontrado")
        
        # Excluir eventos relacionados (inventario)
        InventarioEvento.query.filter(
            InventarioEvento.codigo_item == saida.codigo_item,
            InventarioEvento.matricula == saida.matricula,
            InventarioEvento.data_evento >= saida.data_saida,
        ).delete()
        
        # Excluir registro de saída
        db.session.delete(saida)
        db.session.commit()

    @staticmethod
    def change_custody_type(saida_id: int, novo_tipo: str) -> None:
        """Altera tipo de custódia (permanente ou temporaria)."""
        saida = Saida.query.get(saida_id)
        if not saida:
            raise ValueError("Registro não encontrado")

        raw = (novo_tipo or "").strip().lower()
        # Compat: evitar persistir o valor legado "diaria".
        if raw in {"diaria", "diária", "daily", "d"}:
            raw = "temporaria"

        if raw not in ["temporaria", "permanente"]:
            raise ValueError("Tipo inválido. Use 'temporaria' ou 'permanente'")

        saida.tipo_custodia = raw
        db.session.commit()

    @staticmethod
    def send_telegram_alert(saida_id: int) -> bool:
        """Envia alerta via Telegram sobre ferramenta não devolvida."""
        saida = db.session.query(Saida, Item, Usuario).join(
            Item, Saida.codigo_item == Item.codigo_item
        ).join(
            Usuario, Saida.matricula == Usuario.matricula
        ).filter(
            Saida.id_saida == saida_id
        ).first()
        
        if not saida:
            raise ValueError("Registro não encontrado")
        
        saida_obj, item, usuario = saida
        
        # Verificar se já foi devolvida
        devolucao = evento_que_fecha(saida_obj.matricula, saida_obj.codigo_item, saida_obj.data_saida, saida_id=saida_obj.id_saida)
        
        if devolucao:
            raise ValueError("Ferramenta já foi devolvida")

        # Compatibilidade (legado): tratar Entrada sem NF pós-saída como devolução já registrada.
        entrada_legado = db.session.query(Entrada.id_entrada).filter(
            Entrada.codigo_item == saida_obj.codigo_item,
            Entrada.matricula == saida_obj.matricula,
            Entrada.nota_fiscal.is_(None),
            Entrada.data_entrada >= saida_obj.data_saida,
        ).first()

        if entrada_legado:
            raise ValueError("Ferramenta já foi devolvida")
        
        try:
            from ..services.telegram_service import TelegramService
            from ..utils.time_service import TimeService
            from ..models import TelegramUser
            
            days_late = (TimeService.now_db() - saida_obj.data_saida).days
            data_retirada = TimeService.format_local(saida_obj.data_saida, "%d/%m/%Y")
            
            mensagem = (
                f"⚠️ <b>ALERTA DE FERRAMENTA NÃO DEVOLVIDA</b>\n\n"
                f"<b>Funcionário:</b> {usuario.nome}\n"
                f"<b>Matrícula:</b> {usuario.matricula}\n"
                f"<b>Ferramenta:</b> {item.descricao}\n"
                f"<b>Marca:</b> {item.marca or 'N/D'}\n"
                f"<b>Quantidade:</b> {saida_obj.quantidade}\n"
                f"<b>Data da retirada:</b> {data_retirada}\n"
                f"<b>Dias sem devolução:</b> {days_late}\n"
                f"<b>Status:</b> ❌ NÃO DEVOLVIDA"
            )
            
            # Buscar todos os usuários Telegram habilitados
            telegram_users = db.session.query(TelegramUser).filter_by(enabled=True).all()
            
            # Enviar para todos os usuários habilitados
            success_count = 0
            for telegram_user in telegram_users:
                result = TelegramService.send_message(
                    chat_id=telegram_user.chat_id,
                    text=mensagem,
                    parse_mode="HTML"
                )
                if result.get("success", False):
                    success_count += 1
            
            return success_count > 0
        except Exception as e:
            import logging
            logging.error(f"Erro ao enviar alerta Telegram: {e}")
            return False

    @staticmethod
    def send_grouped_alert_by_employee(matricula: str) -> bool:
        """Envia alerta agrupado de todas as ferramentas atrasadas de um funcionário."""
        from ..services.telegram_service import TelegramService
        from ..utils.time_service import TimeService
        
        # Buscar funcionário
        usuario = Usuario.query.get(matricula)
        if not usuario:
            raise ValueError("Funcionário não encontrado")
        
        # Buscar todas as ferramentas ativas (sem devolução)
        active_tools = ToolCustodyService._get_active_tools_for_employee(matricula)
        
        # Filtrar apenas ferramentas temporárias atrasadas (> 30 dias)
        overdue_tools = [
            tool for tool in active_tools 
            if tool.get('tipo_custodia') == 'temporaria' and tool.get('days_in_use', 0) > 30
        ]
        
        if not overdue_tools:
            raise ValueError("Nenhuma ferramenta atrasada encontrada para este funcionário")
        
        # Criar mensagem consolidada
        if len(overdue_tools) == 1:
            # Se tiver apenas 1, usar formato individual
            tool = overdue_tools[0]
            data_retirada = TimeService.format_local(tool['data_saida'], "%d/%m/%Y")
            mensagem = (
                f"⚠️ <b>ALERTA: Ferramenta não devolvida</b>\n\n"
                f"👤 <b>{usuario.nome}</b>\n"
                f"📋 Matrícula: {usuario.matricula}\n"
                f"🏢 Setor: {usuario.setor or 'N/D'}\n\n"
                f"🔧 <b>{tool['descricao']}</b>\n"
                f"📦 Marca: {tool['marca']}\n"
                f"📅 Desde: {data_retirada}\n"
                f"⏰ <b>{tool['days_in_use']} dias sem devolução</b>"
            )
        else:
            # Múltiplas ferramentas - formato agrupado
            mensagem = (
                f"⚠️ <b>ALERTA: Múltiplas ferramentas não devolvidas</b>\n\n"
                f"👤 <b>{usuario.nome}</b>\n"
                f"📋 Matrícula: {usuario.matricula}\n"
                f"🏢 Setor: {usuario.setor or 'N/D'}\n"
                f"📦 <b>{len(overdue_tools)} ferramentas pendentes:</b>\n\n"
            )
            
            for i, tool in enumerate(overdue_tools, 1):
                data_retirada = TimeService.format_local(tool['data_saida'], "%d/%m/%Y")
                mensagem += (
                    f"<b>{i}. {tool['descricao']}</b>\n"
                    f"   • Marca: {tool['marca']}\n"
                    f"   • Desde: {data_retirada}\n"
                    f"   • ⏰ <b>{tool['days_in_use']} dias sem devolução</b>\n\n"
                )
        
        try:
            from ..models import TelegramUser
            
            # Buscar todos os usuários Telegram habilitados
            telegram_users = db.session.query(TelegramUser).filter_by(enabled=True).all()
            
            # Enviar para todos os usuários habilitados
            success_count = 0
            for telegram_user in telegram_users:
                result = TelegramService.send_message(
                    chat_id=telegram_user.chat_id,
                    text=mensagem,
                    parse_mode="HTML"
                )
                if result.get("success", False):
                    success_count += 1
            
            return success_count > 0
        except Exception as e:
            import logging
            logging.error(f"Erro ao enviar alerta agrupado: {e}")
            return False


tool_custody_service = ToolCustodyService()
