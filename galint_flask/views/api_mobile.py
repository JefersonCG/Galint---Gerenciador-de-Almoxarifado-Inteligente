"""API REST para app mobile - cadastro e consulta via código de barras."""
from __future__ import annotations

import hashlib
import os
import logging
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from functools import wraps
from io import BytesIO
from typing import Any

import jwt
from pathlib import Path
from flask import Blueprint, current_app, g, jsonify, request, send_file
from sqlalchemy import and_ as sa_and
from sqlalchemy import case as sa_case
from sqlalchemy import or_ as sa_or
from sqlalchemy import func as sa_func
from sqlalchemy.orm import selectinload

# Configurar poppler automaticamente (Windows)
try:
    from galint_flask.poppler_config import configure_poppler_path
    configure_poppler_path()
except Exception:
    pass

from ..services.auth import (
    authenticate,
    create_mobile_token,
    get_mobile_user,
)
from ..services.balance_provider import balance_provider
from ..services.sai_em import normalizar_sai_em
from ..services.category_catalog import DEFAULT_INVENTORY_CATEGORY_NAME, category_catalog_service
from ..services.finance_service import finance_service
from ..services.inventory_engine import PRE_CADASTRO_PENDING_EXIT_MESSAGE
from ..services.inventory import (
    BASE_ITEM_UNIT_OPTIONS,
    MovimentoPayload,
    apply_operational_context,
    ensure_base_item_unit,
    inventory_service,
    normalize_base_item_unit,
    normalize_operational_activity,
    normalize_operational_text,
    resolve_item_display_unit_label,
)
from ..services.legacy_stock_normalizer import resolve_canonical_unit
from ..services.operation_visual_payload import operation_visual_payload_service
from ..services import stock_count_service
from ..services.unit_conversion_engine import UnitConversionError, unit_conversion_engine
from ..services.item_foto_service import ItemFotoService
from ..services import report_export_service
from ..services.tool_custody_service import ToolCustodyService
from ..utils.time_service import TimeService
from ..services import plantao as plantao_service
from ..extensions import db
from ..models import (
    ApkAuditLog,
    ApkVersion,
    Device,
    DeviceSession,
    Entrada,
    FeatureAssignment,
    FeatureFlag,
    InventarioEvento,
    Item,
    Saida,
    StockBalance,
    StockMovement,
    Usuario,
    RetiradaFerramenta,
)

blueprint = Blueprint("api_mobile", __name__, url_prefix="/api/mobile")

logger = logging.getLogger(__name__)
MOBILE_ACCESS_FLAG_KEY = "mobile_access"


def _convert_pdf_to_jpeg(pdf_path: str, jpeg_path: str, dpi: int = 200) -> None:
    """Converte PDF para JPEG de alta qualidade usando pdf2image + Pillow."""
    try:
        from pdf2image import convert_from_path
        from PIL import Image
    except ImportError as e:
        logger.error(f"Biblioteca necessária não instalada: {e}")
        raise ImportError(
            "Para gerar JPEG, instale: pip install pdf2image pillow\\n"
            "Windows: Também instale poppler (https://github.com/oschwartz10612/poppler-windows/releases)"
        )
    
    try:
        # Converter PDF para lista de imagens (1 imagem por página)
        images = convert_from_path(pdf_path, dpi=dpi)
        
        if len(images) == 1:
            # Apenas 1 página - salvar direto
            images[0].save(jpeg_path, "JPEG", quality=95, optimize=True)
        else:
            # Múltiplas páginas - combinar verticalmente
            total_width = max(img.width for img in images)
            total_height = sum(img.height for img in images)
            
            # Criar imagem grande combinada
            combined = Image.new("RGB", (total_width, total_height), "white")
            y_offset = 0
            for img in images:
                combined.paste(img, (0, y_offset))
                y_offset += img.height
            
            combined.save(jpeg_path, "JPEG", quality=95, optimize=True)
        
        logger.info(f"PDF convertido para JPEG: {jpeg_path}")
    except Exception as e:
        logger.error(f"Erro ao converter PDF para JPEG: {e}")
        raise


def _mobile_user_block_info(user: Usuario | None) -> tuple[bool, str | None]:
    if not user:
        return False, None

    flag = FeatureFlag.query.filter_by(flag_key=MOBILE_ACCESS_FLAG_KEY).first()
    if not flag:
        return False, None

    now = TimeService.now_db()
    assignment = (
        FeatureAssignment.query.filter_by(
            feature_flag_id=flag.id,
            target_type="user",
            target_id=user.matricula,
        )
        .filter(FeatureAssignment.deleted_at.is_(None))
        .filter((FeatureAssignment.expires_at.is_(None)) | (FeatureAssignment.expires_at > now))
        .first()
    )

    if assignment and not assignment.is_enabled:
        return True, assignment.override_value or "Acesso mobile bloqueado pelo administrador."
    return False, None


def _validate_mobile_session_token(token: str, user: Usuario | None) -> tuple[bool, str | None]:
    if not token or not user:
        return False, "Sessão inválida."

    token_hash = _hash_token(token)
    session = DeviceSession.query.filter_by(session_token_hash=token_hash).first()
    if not session:
        return True, None

    if session.user_id != user.matricula:
        return False, "Sessão incompatível com o usuário autenticado."

    if session.status != "active":
        return False, "Sessão revogada. Faça login novamente."

    if session.expires_at and session.expires_at <= TimeService.now_db():
        return False, "Sessão expirada. Faça login novamente."

    return True, None


LIQUID_PRODUCT_TYPES: list[dict[str, Any]] = [
    {
        "id": "massa_acrilica",
        "label": "Massa Acrílica / Massa Corrida",
        "default_unit": "quilo",
        "keywords": ["massa acrilica", "massa corrida"],
    },
    {
        "id": "tinta_piso_base_agua",
        "label": "Tinta para Piso (base água / acrílica)",
        "default_unit": "litro",
        "keywords": ["tinta piso", "piso acrilica", "piso base agua"],
    },
    {
        "id": "tinta_asfaltica",
        "label": "Tinta Asfáltica",
        "default_unit": "litro",
        "keywords": ["tinta asfaltica", "asfaltica"],
    },
    {
        "id": "tinta_epoxi_piso",
        "label": "Tinta Epóxi para Piso (bicomp / industrial)",
        "default_unit": "litro",
        "keywords": ["epoxi", "epóxi", "bicomp", "epoxi piso"],
    },
    {
        "id": "tinta_acrilica",
        "label": "Tinta Acrílica (padrão, PVA, semi-brilho, fosca)",
        "default_unit": "litro",
        "keywords": ["tinta acrilica", "tinta pva", "tinta fosca", "tinta semi"],
    },
    {
        "id": "resina_multuso",
        "label": "Resina Multiuso (base água)",
        "default_unit": "litro",
        "keywords": ["resina", "multiuso"],
    },
    {
        "id": "tinta_esmalte",
        "label": "Tinta Esmalte (base solvente)",
        "default_unit": "litro",
        "keywords": ["tinta esmalte", "esmalte"],
    },
    {
        "id": "impermeabilizante",
        "label": "Impermeabilizante (acrílico / borracha líquida)",
        "default_unit": "litro",
        "keywords": ["impermeabilizante", "borracha liquida", "acrilico"],
    },
    {
        "id": "cloro_granulado",
        "label": "Cloro Granulado HTH (hipoclorito de cálcio 65%)",
        "default_unit": "quilo",
        "keywords": ["cloro", "cloro granulado", "hipoclorito", "hth"],
    },
]

LIQUID_PRODUCT_TYPES_BY_ID = {entry["id"]: entry for entry in LIQUID_PRODUCT_TYPES}

_invalidated_tokens: set[str] = set()

LIQUID_PRODUCT_TYPES_BY_ID = {entry["id"]: entry for entry in LIQUID_PRODUCT_TYPES}

_invalidated_tokens: set[str] = set()

def _invalidate_mobile_token(token: str) -> None:
    """Marca um token mobile como inválido."""
    _invalidated_tokens.add(_hash_token(token))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _normalize_version(value: str | None) -> tuple[int, ...]:
    if not value:
        return tuple()
    parts = [int(p) for p in re.split(r"\D+", value) if p.isdigit()]
    return tuple(parts)


def _is_version_at_least(current: str | None, minimum: str | None) -> bool:
    if not minimum:
        return True
    current_t = _normalize_version(current)
    minimum_t = _normalize_version(minimum)
    if not current_t:
        return False
    max_len = max(len(current_t), len(minimum_t))
    current_t += (0,) * (max_len - len(current_t))
    minimum_t += (0,) * (max_len - len(minimum_t))
    return current_t >= minimum_t


def _get_client_ip() -> str | None:
    return request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr


def _truncate(value: str | None, max_len: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text[:max_len]


def _get_or_create_device(payload: dict[str, Any], user: Usuario | None) -> Device | None:
    raw_uuid = (payload.get("device_uuid") or payload.get("deviceId") or "").strip()
    if not raw_uuid:
        return None

    try:
        device_uuid = str(uuid.UUID(raw_uuid))
    except Exception:
        device_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, raw_uuid))

    device = Device.query.filter_by(device_uuid=device_uuid).first()
    if not device:
        device = Device(device_uuid=device_uuid)
        db.session.add(device)

    device.platform = _truncate((payload.get("platform") or device.platform or "android"), 20)
    device.manufacturer = payload.get("manufacturer") or device.manufacturer
    device.model = payload.get("model") or device.model
    device.os_version = payload.get("os_version") or payload.get("osVersion") or device.os_version
    device.apk_version = _truncate(
        payload.get("apk_version") or payload.get("apkVersion") or device.apk_version,
        20,
    )
    device.apk_build_number = payload.get("apk_build_number") or payload.get("apkBuildNumber") or device.apk_build_number
    device.apk_channel = _truncate(
        payload.get("apk_channel") or payload.get("apkChannel") or device.apk_channel or "production",
        20,
    )
    device.last_heartbeat_at = TimeService.now_db()
    device.last_ip_address = _get_client_ip()
    if user:
        device.current_user_id = user.matricula
    if device.status is None:
        device.status = "active"
    device.status = _truncate(device.status, 20)
    return device


def _normalize_text(value: str | None) -> str:
    value = (value or "").strip().lower()
    if not value:
        return ""
    normalized = unicodedata.normalize("NFD", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _barcode_lookup_candidates(value: str | None) -> list[str]:
    raw = str(value or "").strip()
    if not raw:
        return []

    candidates: list[str] = []
    seen: set[str] = set()

    def add(candidate: str | None) -> None:
        normalized = str(candidate or "").strip()
        if not normalized or normalized in seen:
            return
        seen.add(normalized)
        candidates.append(normalized)

    compact = re.sub(r"\s+", "", raw)
    add(raw)
    add(compact)

    # Alguns scanners incluem identificador de simbologia GS1/AIM, ex.: ]E0 ou ]C1.
    if compact.startswith("]") and len(compact) > 3:
        add(compact[3:])

    digits_only = re.sub(r"\D+", "", compact)
    add(digits_only)

    # Compatibilidade comum entre UPC-A (12) e EAN-13 (13 com zero a esquerda).
    if len(digits_only) == 13 and digits_only.startswith("0"):
        add(digits_only[1:])
    if len(digits_only) == 12:
        add(f"0{digits_only}")
    if len(digits_only) == 14 and digits_only.startswith("00"):
        add(digits_only[2:])
        add(digits_only[1:])

    return candidates


def _find_item_by_barcode(value: str | None) -> Item | None:
    candidates = _barcode_lookup_candidates(value)
    if not candidates:
        return None

    for candidate in candidates:
        item = Item.query.filter_by(codigo_item=candidate).first()
        if item is not None:
            return item

    # Fallback defensivo para bases antigas com prefixos/sufixos no código salvo.
    for candidate in candidates:
        if len(candidate) < 8:
            continue
        matches = Item.query.filter(Item.codigo_item.ilike(f"%{candidate}%")).limit(2).all()
        if len(matches) == 1:
            return matches[0]

    return None


def _collect_operational_context(source: Any) -> dict[str, str | None]:
    getter = getattr(source, "get", None)
    if getter is None:
        return {
            "atividade_operacional": None,
            "ordem_servico": None,
            "centro_custo": None,
        }
    activity = getter("atividade_operacional") or getter("atividadeOperacional")
    order = getter("ordem_servico") or getter("ordemServico") or getter("os")
    cost_center = getter("centro_custo") or getter("centroCusto")
    return {
        "atividade_operacional": normalize_operational_activity(activity),
        "ordem_servico": normalize_operational_text(order, max_length=120),
        "centro_custo": normalize_operational_text(cost_center, max_length=120),
    }


def _merge_operational_context(primary: dict[str, str | None], fallback: dict[str, str | None]) -> dict[str, str | None]:
    return {
        key: primary.get(key) or fallback.get(key)
        for key in ("atividade_operacional", "ordem_servico", "centro_custo")
    }


def _infer_unidade(unidade: str | None) -> str:
    normalized = _normalize_text(unidade)
    if not normalized:
        return ""
    if re.search(r"\b(litro|litros|lt|lts)\b", normalized):
        return "litro"
    if re.search(r"\b(kg|quilo|quilos)\b", normalized):
        return "quilo"
    return normalized


def _normalize_saida_unit_request(value: str | None) -> str:
    normalized = _normalize_text(value)
    if not normalized:
        return ""
    if re.search(r"\b(cm|centimetro|centimetros)\b", normalized):
        return "cm"
    if re.search(r"\b(m|mt|mts|metro|metros)\b", normalized):
        return "m"
    # 17/12/2026 (app 2.11.3): kg e litro digitados direto, como a Saída Fracionada do site — "meio balde de
    # cloro" é 5 num balde de 10 kg. Antes só cm/m valiam e o app mandava a pessoa para o computador.
    if re.search(r"\b(kg|kgs|quilo|quilos|quilograma|quilogramas)\b", normalized):
        return "kg"
    if re.search(r"\b(l|lt|lts|litro|litros)\b", normalized):
        return "litro"
    return ""


# Saída fracionada em kg/L pelo app: o mesmo que views/movements.py:_prepare_saida_quantity faz no site —
# a quantidade JÁ vem na unidade base (5 kg), sem embalagem, e o movimento nasce no canal fracionado.
def _fracao_direta_payload(unidade: str, quantidade: float) -> dict[str, Any]:
    if unidade not in {"kg", "litro"}:
        return {}
    return {
        "usou_fracao": True,
        "quantidade_retirada_em_quilos": round(float(quantidade), 6) if unidade == "kg" else None,
        "quantidade_retirada_em_litros": round(float(quantidade), 6) if unidade == "litro" else None,
    }


def _nota_fracao_direta(observacao: str | None, *, quantidade: float, unidade: str) -> str:
    nota = f"RETIRADA FRACIONADA: {float(quantidade):g} {'KG' if unidade == 'kg' else 'L'}"
    return f"{observacao} | {nota}" if observacao else nota


def _parse_saida_quantity_value(
    item: Item,
    quantity_raw: Any,
    *,
    requested_unit: str | None = None,
) -> tuple[float, str]:
    requested_unit_code = _normalize_saida_unit_request(requested_unit)
    canonical_unit = (resolve_canonical_unit(item) or "").strip().lower()

    if requested_unit_code in {"cm", "m"}:
        try:
            quantity_value = float(quantity_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("Quantidade inválida") from exc
        if quantity_value <= 0:
            raise ValueError("Quantidade inválida")
        try:
            quantity_base = float(unit_conversion_engine.convert_item_to_base(item, quantity_value, requested_unit_code).quantity_base)
        except UnitConversionError as exc:
            raise ValueError(str(exc)) from exc
        return quantity_base, requested_unit_code

    # kg e litro já chegam na unidade base do saldo (5 kg de um balde de 10 kg): aceita decimal, sem converter.
    if requested_unit_code in {"kg", "litro"}:
        try:
            quantity_value = float(quantity_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("Quantidade inválida") from exc
        if quantity_value <= 0:
            raise ValueError("Quantidade inválida")
        return round(quantity_value, 6), requested_unit_code

    if canonical_unit == "m":
        try:
            quantity_value = float(quantity_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("Quantidade inválida") from exc
        if quantity_value <= 0:
            raise ValueError("Quantidade inválida")
        return quantity_value, "m"

    try:
        quantity_int = int(quantity_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Quantidade inválida") from exc
    if quantity_int <= 0:
        raise ValueError("Quantidade inválida")
    return float(quantity_int), ""


def _append_linear_withdrawal_note(observacao: str | None, *, quantity_base: float, requested_unit: str, original_quantity: float) -> str:
    note = f"Retirada fracionada: {quantity_base:g} M"
    if requested_unit == "cm":
        note = f"{note} | quantidade original informada: {original_quantity:g} CM"
    if observacao:
        return f"{observacao} | {note}"
    return note


def _is_developer(user) -> bool:
    """Verifica se o usuário é desenvolvedor (permissões totais)."""
    if not user:
        return False
    cargo = (getattr(user, "cargo", "") or "").strip().lower()
    return "desenvolvedor" in cargo


def _is_admin_or_manager(user) -> bool:
    if not user:
        return False
    if _is_developer(user):
        return True
    if bool(getattr(user, "is_admin", False)) or str(getattr(user, "is_admin", "")).strip() == "1":
        return True
    cargo = (getattr(user, "cargo", "") or "").strip().lower()
    return "gerente" in cargo


def _pode_devolver_pelo_app(user) -> bool:
    """Devolução pelo app: administrador/gerente ou quem tem "App só de retirada" (30/11/2026).

    Pedido do usuário: supervisores e zeladores usam o app com Retirada, Devolução e "Será que temos!?". Erro que
    originou: FELIPE (zelador, sem ser administrador) recebia "Acesso negado" ao devolver; o mesmo valeria para
    JARLENE, AUGUSTO CESAR e EDNILSOM. Em nome de outra pessoa continua só administrador/gerente.
    """
    return _is_admin_or_manager(user) or bool(getattr(user, "app_so_retirada", 0))


def _retiradas_ativas_para_devolucao(
    codigo_item: str, quantidade: int, preferir_matricula: str | None = None
) -> list[RetiradaFerramenta]:
    """Retiradas em aberto da ferramenta que a devolução encerra (04/12/2026: devolução por outra pessoa).

    Antes só valia a retirada de quem devolvia; quem devolvia a ferramenta do colega recebia "não possui retirada em
    custódia diária em aberto". Agora vale qualquer retirada em aberto, e a de quem devolve vem primeiro (07/12/2026):
    com três trenas iguais na rua, a devolução não fecha a de outro colaborador por engano.
    """
    preferida = str(preferir_matricula or "").strip()
    ordem = [RetiradaFerramenta.data_retirada, RetiradaFerramenta.id]
    if preferida:
        ordem.insert(0, sa_case((RetiradaFerramenta.matricula == preferida, 0), else_=1))
    retiradas = (
        RetiradaFerramenta.query.filter(
            RetiradaFerramenta.codigo_item == codigo_item,
            RetiradaFerramenta.status.in_(["em_uso", "atrasada"]),
        )
        .order_by(*ordem)
        .limit(quantidade)
        .all()
    )
    if len(retiradas) < quantidade:
        raise ValueError("Devolução não permitida: esta ferramenta não possui retirada em custódia diária em aberto.")
    return retiradas


def _texto_responsabilidade_ferramenta(retirada: RetiradaFerramenta, devolvedor: Usuario) -> str:
    """"Retirado por X | Devolvido por Y" só quando são pessoas diferentes (07/12/2026); a mesma pessoa não precisa."""
    if str(retirada.matricula or "").strip() == str(devolvedor.matricula or "").strip():
        return ""
    titular = retirada.usuario.nome if retirada.usuario and retirada.usuario.nome else retirada.matricula
    nome_devolvedor = devolvedor.nome or devolvedor.matricula
    return f"Retirado por: {titular} | Devolvido por: {nome_devolvedor}"


def _encerrar_retiradas_mobile(retiradas: list[tuple[int, str]]) -> None:
    for retirada_id, responsabilidade in retiradas:
        db.session.query(RetiradaFerramenta).filter_by(id=retirada_id).update(
            {
                "status": "devolvida",
                "data_devolucao": TimeService.now_db(),
                "observacao_devolucao": responsabilidade or None,
            },
            synchronize_session=False,
        )


def _can_operate_mobile_custody(user) -> bool:
    if not user:
        return False
    if _is_admin_or_manager(user) or _is_supervisor(user):
        return True
    cargo = (getattr(user, "cargo", "") or "").strip().lower()
    return "almoxarif" in cargo or cargo == "master"


def _is_supervisor(user) -> bool:
    if not user:
        return False
    setor = (getattr(user, "setor", "") or "").strip().lower()
    cargo = (getattr(user, "cargo", "") or "").strip().lower()
    return "supervisor" in setor or "supervisor" in cargo


def _is_admin_or_supervisor(user) -> bool:
    return _is_developer(user) or _is_admin_flag(user) or _is_supervisor(user)


def _is_admin_flag(user) -> bool:
    if not user:
        return False
    if _is_developer(user):
        return True
    value = getattr(user, "is_admin", 0)
    if isinstance(value, str):
        return value.strip() in ("1", "true", "True", "TRUE")
    return bool(value)


def mobile_login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        # Suporte para token via header (preferencial) ou query parameter (para testes)
        auth_header = request.headers.get("Authorization", "")
        token = None
        
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            logger.debug(f"Token via header: {token[:20]}...")
        else:
            # Fallback: token via query parameter (útil para testes no navegador)
            token = request.args.get("token", "").strip()
            if token:
                logger.debug(f"Token via query param: {token[:20]}...")
            else:
                logger.warning("Token não encontrado nem em header nem em query parameter")
        
        if not token:
            return jsonify({"error": "Token de autenticação ausente. Use header 'Authorization: Bearer <token>' ou query param '?token=<token>'"}), 401
        
        # Verificar se token foi invalidado
        if _hash_token(token) in _invalidated_tokens:
            return jsonify({"error": "Sessão inválida. Faça login novamente."}), 401
        
        user = None

        # 1) Preferir JWT (token atual do APK)
        try:
            secret = current_app.config.get("SECRET_KEY") or current_app.secret_key
            payload = jwt.decode(token, secret, algorithms=["HS256"])
            matricula = (payload or {}).get("matricula")
            if matricula:
                user = Usuario.query.get(matricula)
        except Exception as e:
            logger.debug(f"Erro ao decodificar JWT: {e}")
            user = None

        # 2) Fallback: token legado (itsdangerous)
        if not user:
            user = get_mobile_user(token)

        # Cadastro excluído (02/12/2026): o app sai na próxima chamada.
        if user is not None and getattr(user, "excluido_em", None) is not None:
            user = None

        if not user:
            return jsonify({"error": "Token inválido ou expirado. Faça login novamente."}), 401

        blocked, block_reason = _mobile_user_block_info(user)
        if blocked:
            return jsonify({"error": block_reason or "Acesso mobile bloqueado.", "blocked": True}), 403

        session_ok, session_error = _validate_mobile_session_token(token, user)
        if not session_ok:
            return jsonify({"error": session_error or "Sessão inválida. Faça login novamente."}), 401

        if plantao_service.fora_do_plantao(user, TimeService.now_local()):
            return jsonify({"error": PLANTAO_ENCERRADO, "plantao_encerrado": True}), 401

        g.mobile_user = user
        return func(*args, **kwargs)
    return wrapper


def token_required(func):
    """Compatibilidade com o guia: autenticação via JWT (Bearer).

    Mantém fallback para token antigo (itsdangerous) já usado pelo app.
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"success": False, "message": "Token de autenticação ausente"}), 401

        token = auth_header.split(" ", 1)[1].strip()
        current_user = None

        # 1) Tentar JWT conforme o guia
        try:
            payload = jwt.decode(
                token,
                current_app.config.get("SECRET_KEY"),
                algorithms=["HS256"],
            )
            matricula = (payload or {}).get("matricula")
            if matricula:
                current_user = Usuario.query.get(matricula)
        except Exception:
            current_user = None

        # 2) Fallback: token simples legado
        if not current_user:
            current_user = get_mobile_user(token)

        if current_user is not None and getattr(current_user, "excluido_em", None) is not None:
            current_user = None

        if not current_user:
            return jsonify({"success": False, "message": "Token inválido ou expirado. Faça login novamente."}), 401

        if plantao_service.fora_do_plantao(current_user, TimeService.now_local()):
            return jsonify({"success": False, "plantao_encerrado": True, "message": PLANTAO_ENCERRADO}), 401

        g.mobile_user = current_user
        return func(current_user, *args, **kwargs)

    return wrapper


PLANTAO_ENCERRADO = "Plantão encerrado. Entre de novo no próximo plantão."


def _sem_acento_maiusculo(texto: str | None) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn")
    return " ".join(sem.upper().split())


def _usuarios_pelo_nome(texto: str) -> list[Usuario]:
    """Login do app pelo nome (27/11/2026): nome inteiro, primeiro nome ou trecho, sem diferença de acento.

    Pedido do usuário: no celular da supervisão e da zeladoria "o login dele seja pelo primeiro nome". Nome inteiro
    igual vence ("LEONARDO" e não "LEONARDO ( LBM )"); depois o primeiro nome ("ISAIAS" = ISAÍAS); por último o
    trecho, como era antes (ilike). Mais de um resultado volta como ambíguo.
    """
    alvo = _sem_acento_maiusculo(texto)
    if not alvo:
        return []
    todos = [(usuario, _sem_acento_maiusculo(usuario.nome)) for usuario in Usuario.ativos().all()]
    exatos = [usuario for usuario, nome in todos if nome == alvo]
    if exatos:
        return exatos
    primeiros = [usuario for usuario, nome in todos if re.split(r"[^A-Z0-9]+", nome)[0] == alvo]
    if primeiros:
        return primeiros
    return [usuario for usuario, nome in todos if alvo in nome]


@blueprint.post("/login")
def mobile_login():
    """Autentica usuário por matrícula OU nome (guia de replicação APK)."""
    try:
        data = request.get_json() or {}
        matricula_ou_nome = str(data.get("matricula", "")).strip()
        senha = str(data.get("senha", "")).strip()

        if not matricula_ou_nome or not senha:
            return jsonify({
                "success": False,
                "message": "Matrícula/Nome e senha são obrigatórios",
            }), 400

        # 01/12/2026 (GALINT na internet): 5 senhas erradas bloqueiam a pessoa e o endereço por 15 min; as contas de
        # teste não entram pelo endereço publicado. Ver services/login_tentativas.py.
        from ..services import login_tentativas

        minutos = login_tentativas.minutos_de_bloqueio(None)
        if minutos:
            return jsonify({"success": False, "message": login_tentativas.aviso_de_bloqueio(minutos)}), 429

        # Buscar por matrícula (numérico) ou por nome. 27/11/2026: "o login dele seja pelo primeiro nome": nome
        # inteiro, primeiro nome ou trecho, sem diferença de acento ("ISAIAS" acha ISAÍAS).
        if matricula_ou_nome.isdigit():
            user = Usuario.ativos().filter_by(matricula=matricula_ou_nome).first()
        else:
            users = _usuarios_pelo_nome(matricula_ou_nome)

            if len(users) == 0:
                user = None
            elif len(users) == 1:
                user = users[0]
            else:
                return jsonify({
                    "success": False,
                    "ambiguous": True,
                    "message": "Múltiplos usuários encontrados. Seja mais específico ou use a matrícula.",
                    "matches": [
                        {"matricula": u.matricula, "nome": u.nome}
                        for u in users[:10]
                    ],
                }), 400

        if not user:
            login_tentativas.registrar_falha(None)
            return jsonify({
                "success": False,
                "message": "Usuário não encontrado",
            }), 404

        minutos = login_tentativas.minutos_de_bloqueio(user.matricula)
        if minutos:
            return jsonify({"success": False, "message": login_tentativas.aviso_de_bloqueio(minutos)}), 429

        blocked, block_reason = _mobile_user_block_info(user)
        if blocked:
            return jsonify({
                "success": False,
                "message": block_reason or "Acesso mobile bloqueado pelo administrador.",
                "blocked": True,
            }), 403

        # Verificar senha
        senha_certa = not login_tentativas.conta_bloqueada_na_internet(user.matricula) and (
            # Compatibilidade: alguns ambientes usam authenticate() para login de sessão
            user.check_password(senha) or bool(authenticate(user.matricula, senha))
        )
        if not senha_certa:
            login_tentativas.registrar_falha(user.matricula)
            return jsonify({
                "success": False,
                "message": "Senha incorreta",
            }), 401
        login_tentativas.registrar_sucesso(user.matricula)

        # Plantão (27/11/2026): fora dele não entra; o token vence no fim dele.
        janela_plantao = None
        if plantao_service.tem_plantao(user):
            janela_plantao = plantao_service.janela_do_usuario(user, TimeService.now_local())
            if janela_plantao is None:
                return jsonify({
                    "success": False,
                    "fora_do_plantao": True,
                    "message": f"Fora do seu plantão ({plantao_service.rotulo(user)}).",
                }), 403
        fim_plantao = janela_plantao[1] if janela_plantao else None

        # Invalidar sessão mobile anterior da mesma matrícula
        if user.active_session_id and user.active_session_id.startswith('mobile:'):
            logger.info(f"[Mobile] Invalidando sessão mobile anterior de {user.matricula}")
            # Marcar token anterior como inválido
            _invalidate_mobile_token(user.active_session_id.replace('mobile:', '', 1))
        
        # Gerar token JWT
        # 01/12/2026 (print do celular da zeladoria: "UniqueViolation ... device_sessions_session_token_hash_key"): com o
        # plantão (27/11), o token vence no fim dele, uma hora fixa; a mesma pessoa entrando de novo no mesmo plantão
        # recebia o MESMO token (só matrícula e vencimento), e a sessão nova batia na unicidade do hash. O "jti" deixa
        # cada login com um token próprio.
        token = jwt.encode(
            {
                "matricula": user.matricula,
                "exp": int(fim_plantao.timestamp()) if fim_plantao else TimeService.now_db() + timedelta(days=30),
                "jti": uuid.uuid4().hex,
            },
            current_app.config.get("SECRET_KEY"),
            algorithm="HS256",
        )
        
        # Registrar nova sessão mobile
        user.active_session_id = f"mobile:{token[:32]}"

        # Registrar device + sessão (se houver device_uuid)
        device = _get_or_create_device(data, user)
        if device and device.status == "blocked":
            return jsonify({
                "success": False,
                "message": "Dispositivo bloqueado. Contate o administrador.",
                "blocked": True,
            }), 403

        session_token_hash = _hash_token(token)
        if device:
            db.session.flush()
            session = DeviceSession(
                device_id=device.id,
                user_id=user.matricula,
                session_token_hash=session_token_hash,
                expires_at=fim_plantao.replace(tzinfo=None) if fim_plantao else TimeService.now_db() + timedelta(days=30),
                ip_address=_get_client_ip(),
                user_agent=request.headers.get("User-Agent"),
                status="active",
            )
            db.session.add(session)

            ApkAuditLog.log_action(
                action_type="login",
                action_result="success",
                user_id=user.matricula,
                device_id=device.id,
                apk_version=device.apk_version,
                ip_address=_get_client_ip(),
            )

        db.session.commit()

        is_admin = _is_admin_flag(user)
        is_manager = _is_admin_or_manager(user) and not is_admin
        return jsonify({
            "success": True,
            "message": "Login realizado com sucesso",
            "data": {
                "token": token,
                "user": {
                    "matricula": user.matricula,
                    "nome": user.nome,
                    "setor": user.setor,
                    "is_admin": is_admin,
                    "cargo": getattr(user, "cargo", None),
                    "is_manager": is_manager,
                    "pode_ajustar_estoque": stock_count_service.can_adjust_stock(user),
                    # Celular da supervisão e zeladoria (26/11/2026): tela inicial só com Retirada, Devolução e
                    # "Será que temos!?".
                    "app_so_retirada": bool(getattr(user, "app_so_retirada", 0)),
                    # Upload NFs pelo app (09/12/2026): administrador, "Pode alterar o estoque" ou "Pode enviar NF".
                    "pode_enviar_nf": _pode_enviar_nf_no_app(user),
                    # Plantão (27/11/2026): o app desloga sozinho em "ate" (milissegundos) e pede a digital no login.
                    "plantao": {
                        "inicio": plantao_service.normalizar_hora(user.plantao_inicio),
                        "fim": plantao_service.normalizar_hora(user.plantao_fim),
                        "ate": int(fim_plantao.timestamp() * 1000),
                    } if fim_plantao else None,
                },
                "device": {
                    "device_uuid": getattr(device, "device_uuid", None),
                    "status": getattr(device, "status", None),
                    "apk_version": getattr(device, "apk_version", None),
                    "apk_channel": getattr(device, "apk_channel", None),
                }
            },
        }), 200

    except Exception as e:
        logger.exception("Erro no login mobile")
        db.session.rollback()
        # 01/12/2026: o aviso não mostra mais o SQL e os dados técnicos na tela do celular; o detalhe fica no log.
        return jsonify({
            "success": False,
            "message": "Não foi possível entrar agora. Tente de novo; se continuar, avise o almoxarifado.",
        }), 500


@blueprint.post("/heartbeat")
@mobile_login_required
def mobile_heartbeat():
    """Atualiza last_heartbeat_at e status do dispositivo."""
    try:
        data = request.get_json() or {}
        user = g.mobile_user
        device = _get_or_create_device(data, user)

        if not device:
            return jsonify({"success": False, "message": "device_uuid é obrigatório"}), 400

        if device.status == "blocked":
            return jsonify({"success": False, "message": "Dispositivo bloqueado"}), 403

        db.session.commit()

        return jsonify({
            "success": True,
            "data": {
                "device_uuid": device.device_uuid,
                "status": device.status,
                "last_heartbeat_at": device.last_heartbeat_at.isoformat() if device.last_heartbeat_at else None,
            },
        }), 200
    except Exception:
        db.session.rollback()
        logger.exception("Erro no heartbeat mobile")
        return jsonify({"success": False, "message": "Erro interno"}), 500


@blueprint.get("/features")
@mobile_login_required
def mobile_features():
    """Retorna feature flags resolvidas para o device/usuário."""
    user = g.mobile_user
    device_uuid = (request.args.get("device_uuid") or "").strip()
    device = Device.query.filter_by(device_uuid=device_uuid).first() if device_uuid else None

    flags = FeatureFlag.active_query().all()
    flag_ids = [flag.id for flag in flags]
    now = TimeService.now_db()

    assignments_query = FeatureAssignment.query.filter(
        FeatureAssignment.feature_flag_id.in_(flag_ids),
        FeatureAssignment.deleted_at.is_(None),
    ).filter(
        (FeatureAssignment.expires_at.is_(None)) | (FeatureAssignment.expires_at > now)
    )

    assignments = assignments_query.all()

    by_flag: dict[int, list[FeatureAssignment]] = {}
    for assignment in assignments:
        by_flag.setdefault(assignment.feature_flag_id, []).append(assignment)

    resolved: dict[str, Any] = {}
    for flag in flags:
        enabled = bool(flag.is_enabled)
        value = flag.default_value

        candidates = by_flag.get(flag.id, [])

        def match(target_type: str, target_id: str | None):
            if not target_id:
                return None
            for item in candidates:
                if item.target_type == target_type and str(item.target_id) == str(target_id):
                    return item
            return None

        assignment = None
        if device:
            assignment = match("device", str(device.id))
        if not assignment:
            assignment = match("user", user.matricula)
        if not assignment and getattr(user, "cargo", None):
            assignment = match("profile", str(user.cargo))

        if assignment:
            enabled = bool(assignment.is_enabled)
            if assignment.override_value is not None:
                value = assignment.override_value

        if not _is_version_at_least(device.apk_version if device else None, flag.min_app_version):
            enabled = False

        resolved[flag.flag_key] = {
            "enabled": enabled,
            "value": value,
            "requires_app_restart": bool(flag.requires_app_restart),
            "min_app_version": flag.min_app_version,
            "type": flag.flag_type,
        }

    return jsonify({"success": True, "data": resolved}), 200


@blueprint.post("/logout")
@mobile_login_required
def mobile_logout():
    """Logout explícito do app mobile."""
    try:
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split(" ", 1)[1].strip() if auth_header.startswith("Bearer ") else ""
        token_hash = _hash_token(token) if token else None
        data = request.get_json() or {}
        device_uuid = (data.get("device_uuid") or "").strip()

        session = None
        if token_hash:
            session = DeviceSession.query.filter_by(session_token_hash=token_hash, status="active").first()

        if session:
            session.status = "logged_out"
            session.logged_out_at = TimeService.now_db()  # era func.now() sem import (NameError)

        if device_uuid:
            device = Device.query.filter_by(device_uuid=device_uuid).first()
            if device:
                # Limpar sessão ativa do usuário
                if device.current_user_id:
                    user = Usuario.query.get(device.current_user_id)
                    if user and user.active_session_id and user.active_session_id.startswith('mobile:'):
                        user.active_session_id = None
                
                device.current_user_id = None

        ApkAuditLog.log_action(
            action_type="logout",
            action_result="success",
            user_id=g.mobile_user.matricula,
            device_id=session.device_id if session else None,
            ip_address=_get_client_ip(),
        )

        db.session.commit()
        return jsonify({"success": True, "message": "Logout realizado"}), 200
    except Exception:
        db.session.rollback()
        logger.exception("Erro no logout mobile")
        return jsonify({"success": False, "message": "Erro interno"}), 500


@blueprint.post("/notifications/push/register")
@mobile_login_required
def mobile_register_notification_push():
    data = request.get_json() or {}
    device_uuid = str(data.get("device_uuid", "")).strip()
    token = str(data.get("token", "")).strip()
    provider = str(data.get("provider", "expo")).strip().lower() or "expo"
    if not device_uuid or not token:
        return jsonify({"success": False, "message": "device_uuid e token são obrigatórios"}), 400

    from ..services.galint_notify_service import GalintNotifyService

    entry = GalintNotifyService.register_push_token(
        matricula=g.mobile_user.matricula,
        device_uuid=device_uuid,
        provider=provider,
        token=token,
    )
    return jsonify({"success": True, "id": entry.id, "provider": entry.provider})


@blueprint.get("/notifications/inbox")
@mobile_login_required
def mobile_notifications_inbox():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 20, type=int)
    # ?data=AAAA-MM-DD (app 2.8.0): avisos só daquele dia, para achar e compartilhar de novo uma saída.
    dia = None
    data_texto = (request.args.get("data") or "").strip()
    if data_texto:
        try:
            from datetime import date as _date

            dia = _date.fromisoformat(data_texto)
        except ValueError:
            return jsonify({"success": False, "message": "Data inválida (use AAAA-MM-DD)."}), 400

    from ..services.galint_notify_service import GalintNotifyService

    return jsonify(
        {
            "success": True,
            "data": dia.isoformat() if dia else None,
            **GalintNotifyService.list_inbox(
                matricula=g.mobile_user.matricula,
                page=page,
                per_page=per_page,
                dia=dia,
            ),
        }
    )


@blueprint.get("/notifications/inbox/<int:message_id>/compartilhar")
@mobile_login_required
def mobile_notifications_share(message_id: int):
    """Conteúdo para compartilhar de novo a saída, retirada ou devolução do aviso (app 2.8.0, 01/12/2026)."""
    from ..services import aviso_compartilhar

    try:
        conteudo = aviso_compartilhar.montar(matricula=g.mobile_user.matricula, message_id=message_id)
    except LookupError as exc:
        return jsonify({"success": False, "message": str(exc)}), 404
    except aviso_compartilhar.NaoCompartilhavel as exc:
        return jsonify({"success": False, "message": str(exc)}), 422
    return jsonify({"success": True, **conteudo})


@blueprint.post("/notifications/inbox/<int:message_id>/read")
@mobile_login_required
def mobile_notifications_mark_read(message_id: int):
    from ..services.galint_notify_service import GalintNotifyService

    recipient = GalintNotifyService.mark_read(
        matricula=g.mobile_user.matricula,
        message_id=message_id,
    )
    if recipient is None:
        return jsonify({"success": False, "message": "Notificação não encontrada"}), 404
    return jsonify({"success": True, "message_id": message_id, "status": recipient.status})


@blueprint.post("/notifications/inbox/read-all")
@mobile_login_required
def mobile_notifications_mark_all_read():
    from ..services.galint_notify_service import GalintNotifyService

    updated = GalintNotifyService.mark_all_read(matricula=g.mobile_user.matricula)
    return jsonify({"success": True, "updated": updated, "unread_count": 0})


@blueprint.get("/itens/<codigo>")
@token_required
def buscar_item_por_codigo(current_user: Usuario, codigo: str):
    """Busca item por código (alias para fluxo de retirada do guia)."""
    codigo = (codigo or "").strip()
    if not codigo:
        return jsonify({"success": False, "message": "Código não fornecido"}), 400

    item = _find_item_by_barcode(codigo)

    if not item:
        return jsonify({"success": False, "message": "Item não encontrado"}), 404

    return jsonify({
        "success": True,
        "data": _serialize_mobile_stock_item(item),
    }), 200


@blueprint.get("/conferencia-estoque/item")
@mobile_login_required
def mobile_stock_count_lookup():
    """Conferência física pelo app: item do código lido na planilha, com foto e saldo do sistema."""
    codigo = (request.args.get("codigo") or "").strip()
    if not codigo:
        return jsonify({"success": False, "message": "Leia ou digite o código de barras."}), 400

    item = _find_item_by_barcode(codigo)
    if item is None:
        return jsonify({"success": False, "message": "Item não encontrado.", "codigo_lido": codigo}), 404

    try:
        payload = stock_count_service.item_snapshot(item)
    except stock_count_service.StockCountError as exc:
        return jsonify({"success": False, "message": str(exc)}), exc.status

    payload["foto_url"] = operation_visual_payload_service._build_photo_url(stock_count_service.photo_static_path(item))
    payload["categoria"] = item.categoria
    payload["localizacao"] = item.localizacao
    payload["pode_ajustar"] = stock_count_service.can_adjust_stock(g.mobile_user)
    return jsonify({"success": True, "item": payload}), 200


@blueprint.post("/conferencia-estoque/ajuste")
@mobile_login_required
def mobile_stock_count_adjust():
    """Grava a quantidade contada no app pelo mesmo motor auditado do site (aceita zero)."""
    data = request.get_json(silent=True)
    codigo = str(data.get("codigo") or "").strip() if isinstance(data, dict) else ""
    if not codigo:
        return jsonify({"success": False, "message": "Informe o código do item."}), 400

    user = g.mobile_user
    user_id = str(getattr(user, "matricula", "") or "").strip()
    try:
        stock_count_service.ensure_can_adjust_stock(user)
        result = stock_count_service.apply_count(
            codigo,
            data,
            user_id=user_id,
            user_name=getattr(user, "nome", None),
            source=stock_count_service.SOURCE_MOBILE_APP,
            route=request.path,
            ip_address=_get_client_ip(),
            user_agent=request.user_agent.string if request.user_agent else None,
        )
    except stock_count_service.StockCountError as exc:
        return jsonify({"success": False, "message": str(exc)}), exc.status
    except Exception:
        logger.exception("Falha ao gravar contagem física pelo app")
        return jsonify({"success": False, "message": "Não foi possível salvar a contagem."}), 500

    item = db.session.get(Item, result.get("codigo_atual") or codigo)
    return jsonify({
        "success": True,
        "changed": bool(result.get("changed")),
        "message": result.get("message") or "Contagem física registrada.",
        "saldo_display": item.get_saldo_fisico_display() if item is not None else None,
    }), 200


@blueprint.get("/saldo-a-conferir")
@mobile_login_required
def mobile_saldo_a_conferir():
    """Saldo a conferir no app (08/12/2026): itens que precisam de contagem; o toque abre o painel de contagem da tela
    inicial (o mesmo do "toque para ler"). Só quem pode alterar o estoque. Sem a conta pronta, {"pronto": false}."""
    from ..services import saldo_a_conferir

    if not stock_count_service.can_adjust_stock(g.mobile_user):
        return jsonify({"success": False, "message": stock_count_service.NO_PERMISSION_MESSAGE}), 403
    dados = saldo_a_conferir.listar(esperar=6.0)
    itens = []
    for linha in dados["itens"]:
        foto = str(linha.get("foto_path") or "").strip().lstrip("/")
        if foto.lower().startswith("static/"):
            foto = foto[len("static/"):]
        itens.append({
            "codigo": linha["codigo"],
            "descricao": linha["descricao"],
            "motivo": linha["motivo_texto"],
            "saldo_display": linha["tela_texto"],
            "foto_url": operation_visual_payload_service._build_photo_url(foto) if foto else None,
        })
    return jsonify({"success": True, "pronto": dados["pronto"], "itens": itens}), 200


@blueprint.get("/itens/nomes")
@token_required
def sugerir_nomes_item(current_user: Usuario):
    """Nome padrão no cadastro do app (24/11/2026): nomes de grupo primeiro, depois nomes já cadastrados."""
    from ..services.item_grupo_service import name_suggestions

    return jsonify({"success": True, "data": name_suggestions(str(request.args.get("q") or ""))}), 200


@blueprint.get("/itens/<codigo>/ultima_entrada")
@token_required
def buscar_ultima_entrada(current_user: Usuario, codigo: str):
    """Última NF (ou documento) em que o item entrou: número e data, para o cartão do "Lançar entrada".

    Pedido do usuário em 24/11/2026 ("aplique o número da NF e a data que o item anterior foi inserido no
    sistema"). A data é a do recebimento (entrada no estoque); sem ela, a da emissão; sem as duas, a do
    lançamento. Mostrar a última NF também denuncia o lançamento repetido da mesma NF (caso da fita da NF
    617377 no mesmo dia).
    """
    from ..models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem

    codigo = (codigo or "").strip()
    if not codigo:
        return jsonify({"success": False, "message": "Código não fornecido"}), 400
    data_documento = sa_func.coalesce(DocumentoEntradaEstoque.data_recebimento, DocumentoEntradaEstoque.data_emissao)
    row = (
        db.session.query(DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem)
        .join(DocumentoEntradaEstoqueItem, DocumentoEntradaEstoqueItem.documento_id == DocumentoEntradaEstoque.id_documento)
        .filter(DocumentoEntradaEstoqueItem.codigo_item == codigo)
        .order_by(data_documento.desc().nullslast(), DocumentoEntradaEstoqueItem.id_documento_item.desc())
        .first()
    )
    if row is None:
        return jsonify({"success": True, "data": None}), 200
    documento, linha = row
    data_ref = documento.data_recebimento or documento.data_emissao or (linha.criado_em.date() if linha.criado_em else None)
    return jsonify({
        "success": True,
        "data": {
            "numero": documento.numero_documento,
            "tipo_documento": documento.tipo_documento,
            "data": data_ref.isoformat() if data_ref else None,
            "quantidade": float(linha.quantidade) if linha.quantidade is not None else None,
            "unidade": linha.unidade_quantidade,
        },
    }), 200


@blueprint.get("/itens/<codigo>/ultima_retirada")
@token_required
def buscar_ultima_retirada(current_user: Usuario, codigo: str):
    """Busca informações do último responsável que retirou o item."""
    codigo = (codigo or "").strip()
    if not codigo:
        return jsonify({"success": False, "message": "Código não fornecido"}), 400

    # Buscar a última saída deste item
    ultima_saida = (
        db.session.query(Saida)
        .filter(Saida.codigo_item == codigo)
        .order_by(Saida.data_saida.desc())
        .first()
    )

    if not ultima_saida:
        return jsonify({
            "success": True,
            "data": None,
            "message": "Nenhuma retirada encontrada para este item",
        }), 200

    # Buscar informações do usuário que retirou
    usuario = Usuario.query.filter_by(id=ultima_saida.matricula).first()

    if not usuario:
        return jsonify({
            "success": True,
            "data": {
                "matricula": ultima_saida.matricula,
                "nome": f"Matrícula {ultima_saida.matricula}",
                "data_saida": ultima_saida.data_saida.isoformat(),
                "quantidade": round(float(ultima_saida.quantidade or 0), 6),
                "tipo_custodia": getattr(ultima_saida, "tipo_custodia", None),
            },
        }), 200

    return jsonify({
        "success": True,
        "data": {
            "matricula": usuario.id,
            "nome": usuario.nome or usuario.username,
            "cargo": usuario.cargo,
            "setor": usuario.setor,
            "data_saida": ultima_saida.data_saida.isoformat(),
            "quantidade": round(float(ultima_saida.quantidade or 0), 6),
            "tipo_custodia": getattr(ultima_saida, "tipo_custodia", None),
        },
    }), 200


def _normalize_tipo_custodia(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in {"permanente", "perm", "p"}:
        return "permanente"
    if raw in {"temporaria", "temporária", "diaria", "diária", "daily", "d"}:
        return "temporaria"
    return "temporaria"


@blueprint.post("/retirar_multipla")
@token_required
def retirar_multipla_mobile(current_user: Usuario):
    """Registra múltiplas retiradas de material em uma única operação."""
    try:
        data = request.get_json() or {}
        itens = data.get("itens", [])
        local_servico_geral = data.get("local_servico", "")
        observacao_geral = data.get("observacao", "")
        matricula_retirante_raw = data.get("matricula_retirante")
        tipo_custodia_geral = _normalize_tipo_custodia(data.get("tipo_custodia"))
        operational_context_geral = _collect_operational_context(data)

        if not itens or not isinstance(itens, list):
            return jsonify({"success": False, "message": "Lista de itens é obrigatória"}), 400

        local_servico_geral = str(local_servico_geral or "").strip().upper()
        matricula_retirante = (matricula_retirante_raw or "").strip()

        if not matricula_retirante:
            return jsonify({
                "success": False,
                "message": "Selecione quem está retirando antes de concluir.",
            }), 400

        if not local_servico_geral:
            return jsonify({
                "success": False,
                "message": "Informe o local de serviço antes de concluir.",
            }), 400

        # Verificar permissão se for retirada em nome de outro
        retirante_user = None
        if matricula_retirante and matricula_retirante != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({
                    "success": False,
                    "message": "Apenas administrador/gerente pode registrar retirada em nome de outro usuário.",
                }), 403
            retirante_user = Usuario.query.filter_by(matricula=matricula_retirante).first()
            if not retirante_user:
                return jsonify({"success": False, "message": "Usuário (retirante) não encontrado."}), 400
        else:
            retirante_user = current_user

        saidas_criadas = []
        ledger_results = []
        resultados = []

        # Processar cada item
        for idx, item_data in enumerate(itens, 1):
            codigo = item_data.get("codigo")
            quantidade = item_data.get("quantidade")
            observacao_item = item_data.get("observacao", "")
            tipo_custodia_item = _normalize_tipo_custodia(item_data.get("tipo_custodia") or tipo_custodia_geral)
            operational_context = _merge_operational_context(
                _collect_operational_context(item_data),
                operational_context_geral,
            )

            if not codigo:
                resultados.append({"index": idx, "success": False, "message": "Código não informado"})
                continue

            item = Item.query.filter((Item.codigo_item == str(codigo).strip())).first()
            if not item:
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Item não encontrado"})
                continue

            requested_unit = _normalize_saida_unit_request(
                item_data.get("unidade_saida") or item_data.get("unidade_fracionada") or item_data.get("unidade_medida")
            )
            try:
                quantidade_operacao, requested_unit = _parse_saida_quantity_value(
                    item,
                    quantidade,
                    requested_unit=requested_unit,
                )
            except ValueError:
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Quantidade inválida"})
                continue

            if bool(getattr(item, "pre_cadastro_pendente", False)):
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": False,
                    "message": PRE_CADASTRO_PENDING_EXIT_MESSAGE,
                })
                continue

            try:
                saldo_atual = float(item.get_saldo_atual() or 0)
            except Exception:
                saldo_atual = 0.0

            if saldo_atual < quantidade_operacao:
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": False,
                    "message": f"Saldo insuficiente. Disponível: {int(saldo_atual) if float(saldo_atual).is_integer() else saldo_atual}"
                })
                continue

            obs_final = observacao_item or observacao_geral
            if requested_unit in {"cm", "m"}:
                obs_final = _append_linear_withdrawal_note(
                    obs_final,
                    quantity_base=float(quantidade_operacao),
                    requested_unit=requested_unit,
                    original_quantity=float(quantidade),
                )
            # 17/12/2026 (app 2.11.3): kg/L digitado direto na fila do app vira saída fracionada, como no site.
            fracao_item = _fracao_direta_payload(requested_unit, quantidade_operacao)
            if fracao_item:
                obs_final = _nota_fracao_direta(obs_final, quantidade=quantidade_operacao, unidade=requested_unit)

            is_tool_item = inventory_service._is_tool_item(item)
            payload_saida = MovimentoPayload(
                codigo=item.codigo_item,
                quantidade=float(quantidade_operacao),
                matricula=retirante_user.matricula,
                observacao=str(obs_final or "").upper() or None,
                local_servico=str(local_servico_geral or "").upper() or None,
                atividade_operacional=operational_context.get("atividade_operacional"),
                ordem_servico=operational_context.get("ordem_servico"),
                centro_custo=operational_context.get("centro_custo"),
                quantidade_retirada_em_litros=fracao_item.get("quantidade_retirada_em_litros"),
                quantidade_retirada_em_quilos=fracao_item.get("quantidade_retirada_em_quilos"),
                em_embalagens=False if requested_unit in {"cm", "m"} or fracao_item else None,
                modo_fracionado=bool(fracao_item),
                tipo_custodia=tipo_custodia_item,
                canal_saida=("ferramentas" if is_tool_item else ("fracionado" if fracao_item else "materiais")),
            )
            inventory_service.validate_exit_payload_policy(item, payload_saida)
            if is_tool_item and tipo_custodia_item != "permanente":
                try:
                    inventory_service._ensure_tool_withdrawal_limit(
                        item.codigo_item,
                        retirante_user.matricula,
                        quantidade_operacao,
                    )
                except ValueError as exc:
                    resultados.append({
                        "index": idx,
                        "codigo": codigo,
                        "success": False,
                        "message": str(exc),
                    })
                    continue

            # Ferramenta na custódia do dia: confere antes de gravar qualquer coisa deste item (antes a
            # conferência vinha depois da saída e do razão já estarem na sessão, e o "continue" deixava
            # a saída gravada mesmo com a ferramenta indisponível).
            needs_daily_custody = "ferrament" in (item.categoria or "").lower() and tipo_custodia_item != "permanente"
            tool_quantity = int(max(1, round(float(quantidade_operacao or 1))))
            if needs_daily_custody:
                quantidade_em_uso = db.session.query(
                    sa_func.coalesce(sa_func.sum(RetiradaFerramenta.quantidade), 0)
                ).filter(
                    RetiradaFerramenta.codigo_item == item.codigo_item,
                    RetiradaFerramenta.status == 'em_uso'
                ).scalar() or 0
                if saldo_atual - float(quantidade_em_uso) < tool_quantity:
                    resultados.append({
                        "index": idx,
                        "codigo": codigo,
                        "success": False,
                        "message": f"Ferramenta indisponível. {int(quantidade_em_uso)} em uso por outro(s) funcionário(s)",
                    })
                    continue

            # Criar saída
            saida = Saida()
            saida.codigo_item = item.codigo_item
            saida.quantidade = quantidade_operacao
            saida.matricula = retirante_user.matricula
            saida.data_saida = TimeService.now_db()

            saida.observacao = str(obs_final or "").upper()
            saida.local_servico = str(local_servico_geral or "").upper()
            apply_operational_context(
                saida,
                activity=operational_context.get("atividade_operacional"),
                order=operational_context.get("ordem_servico"),
                cost_center=operational_context.get("centro_custo"),
            )
            if hasattr(saida, "tipo_custodia"):
                saida.tipo_custodia = tipo_custodia_item
            for attr_name, value in fracao_item.items():
                if value is not None and hasattr(saida, attr_name):
                    setattr(saida, attr_name, value)

            ledger_result = inventory_service.mirror_legacy_movement(
                product_id=item.codigo_item,
                movement_type="saida",
                quantity=float(quantidade_operacao),
                payload=payload_saida,
                metadata={
                    "reference_type": "api_mobile_retirar_multipla",
                },
            )

            db.session.add(saida)
            # Ferramenta: registro na custódia do dia (retiradas_ferramentas). Até 23/11/2026 usava
            # "quantidade_int", que não existe nesta rota desde eb50423a (09/04/2026): o NameError
            # caía no except e a custódia não era criada.
            if needs_daily_custody:
                db.session.add(RetiradaFerramenta(
                    codigo_item=item.codigo_item,
                    matricula=retirante_user.matricula,
                    quantidade=tool_quantity,
                    local_servico=str(local_servico_geral or '').upper(),
                    observacao=str(obs_final or '').upper(),
                    status='em_uso',
                ))
            saidas_criadas.append(saida)
            ledger_results.append((ledger_result, saida))
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": True,
                "descricao": item.descricao,
                # Era "quantidade_int", nome que não existe aqui desde eb50423a (09/04/2026): o
                # NameError derrubava toda retirada múltipla com "Erro interno ao processar retiradas".
                "quantidade": int(quantidade_operacao) if float(quantidade_operacao).is_integer() else float(quantidade_operacao),
            })

        if not saidas_criadas:
            return jsonify({"success": False, "message": "Nenhum item foi processado com sucesso", "resultados": resultados}), 400

        db.session.commit()
        for ledger_result, saida in ledger_results:
            if ledger_result is not None:
                ledger_result.metadata["reference_id"] = str(saida.id_saida)
                inventory_service.finalize_ledger_mirror(ledger_result)
        inventory_service.invalidate_realtime_views()

        # Aviso no sino do site e do app
        try:
            from ..services.notification_router import NotificationRouterService
            saida_ids = [s.id_saida for s in saidas_criadas]
            NotificationRouterService.route_multiple_withdrawal(saida_ids)
        except Exception as e:
            logger.warning(f"Falha ao enviar notificação roteada: {e}")

        return jsonify({
            "success": True,
            "message": f"{len(saidas_criadas)} item(ns) retirado(s) com sucesso",
            "resultados": resultados
        }), 201

    except Exception as e:
        db.session.rollback()
        logger.exception(f"Erro em retirar_multipla_mobile: {e}")
        return jsonify({"success": False, "message": "Erro interno ao processar retiradas"}), 500


@blueprint.post("/devolver_multipla_ferramentas")
@token_required
def devolver_multipla_ferramentas_mobile(current_user: Usuario):
    """Registra devolução de múltiplas ferramentas em uma única operação."""
    try:
        data = request.get_json() or {}
        itens = data.get("itens", [])  # [{ codigo, quantidade }, ...]
        observacao_geral = data.get("observacao", "")
        matricula_retirante_raw = data.get("matricula")

        if not itens or not isinstance(itens, list):
            return jsonify({"success": False, "message": "Lista de itens é obrigatória"}), 400

        # Verificar permissão se for devolução em nome de outro
        matricula_retirante = (matricula_retirante_raw or "").strip()
        retirante_user = None
        if matricula_retirante and matricula_retirante != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({
                    "success": False,
                    "message": "Apenas administrador/gerente pode registrar devolução em nome de outro usuário.",
                }), 403
            retirante_user = Usuario.query.filter_by(matricula=matricula_retirante).first()
            if not retirante_user:
                return jsonify({"success": False, "message": "Usuário não encontrado."}), 400
        else:
            retirante_user = current_user

        eventos_criados = []
        ledger_results = []
        resultados = []

        # Processar cada item
        for idx, item_data in enumerate(itens, 1):
            codigo = item_data.get("codigo")
            quantidade = item_data.get("quantidade", 1)
            observacao_item = item_data.get("observacao", "")

            if not codigo:
                resultados.append({"index": idx, "success": False, "message": "Código não informado"})
                continue

            try:
                quantidade_int = int(quantidade)
                if quantidade_int <= 0:
                    raise ValueError()
            except (ValueError, TypeError):
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Quantidade inválida"})
                continue

            item = Item.query.filter((Item.codigo_item == str(codigo).strip())).first()
            if not item:
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Item não encontrado"})
                continue

            # Verificar se é ferramenta
            categoria_text = (item.categoria or '').lower()
            if 'ferrament' not in categoria_text:
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": False,
                    "message": "Item não é uma ferramenta"
                })
                continue

            try:
                retiradas_ativas = _retiradas_ativas_para_devolucao(
                    item.codigo_item, quantidade_int, preferir_matricula=retirante_user.matricula,
                )
            except ValueError as exc:
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": str(exc)})
                continue
            retiradas_com_responsabilidade = [
                (retirada.id, _texto_responsabilidade_ferramenta(retirada, retirante_user))
                for retirada in retiradas_ativas
            ]
            responsabilidades = [texto for _, texto in retiradas_com_responsabilidade if texto]
            obs_final = (observacao_item or observacao_geral or "").strip() or None

            ledger_result = inventory_service.mirror_legacy_movement(
                product_id=item.codigo_item,
                movement_type="devolucao",
                quantity=float(quantidade_int),
                payload=MovimentoPayload(
                    codigo=item.codigo_item,
                    quantidade=float(quantidade_int),
                    matricula=retirante_user.matricula,
                    observacao=obs_final,
                    is_devolucao=True,
                ),
                metadata={
                    "reference_type": "api_mobile_devolver_multipla_ferramentas",
                    "legacy_event_type": "devolucao_ferramenta",
                },
            )
            _encerrar_retiradas_mobile(retiradas_com_responsabilidade)

            evento = InventarioEvento(
                codigo_item=item.codigo_item,
                matricula=retirante_user.matricula,
                quantidade=float(quantidade_int),
                tipo="devolucao_ferramenta",
                descricao=" | ".join(filter(None, [
                    obs_final or f"Devolução de Ferramenta (mobile múltipla): {item.descricao or 'Item'}",
                    "; ".join(responsabilidades),
                ])),
                data_evento=TimeService.now_db(),
            )
            db.session.add(evento)

            eventos_criados.append(evento)
            ledger_results.append((ledger_result, evento))
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": True,
                "descricao": item.descricao,
                "quantidade": quantidade_int
            })

        if not eventos_criados:
            return jsonify({
                "success": False,
                "message": "Nenhuma ferramenta foi devolvida",
                "resultados": resultados
            }), 400

        db.session.commit()
        for ledger_result, evento in ledger_results:
            if ledger_result is not None:
                ledger_result.metadata["reference_id"] = str(evento.id_evento)
                inventory_service.finalize_ledger_mirror(ledger_result)

        # Aviso no sino do site e do app
        try:
            from ..services.notification_router import NotificationRouterService
            for evento in eventos_criados:
                NotificationRouterService.route_inventory_event(evento.id_evento)
        except Exception:
            pass

        return jsonify({
            "success": True,
            "message": f"{len(eventos_criados)} ferramenta(s) devolvida(s) com sucesso",
            "resultados": resultados
        }), 201

    except Exception as e:
        db.session.rollback()
        logger.exception(f"Erro em devolver_multipla_ferramentas_mobile: {e}")
        return jsonify({"success": False, "message": "Erro interno ao processar devoluções"}), 500


@blueprint.post("/devolver_multipla_materiais")
@token_required
def devolver_multipla_materiais_mobile(current_user: Usuario):
    """Registra devolução de múltiplos materiais em uma única operação."""
    try:
        data = request.get_json() or {}
        itens = data.get("itens", [])  # [{ codigo, quantidade }, ...]
        observacao_geral = data.get("observacao", "")
        matricula_retirante_raw = data.get("matricula")

        if not itens or not isinstance(itens, list):
            return jsonify({"success": False, "message": "Lista de itens é obrigatória"}), 400

        # Verificar permissão se for devolução em nome de outro
        matricula_retirante = (matricula_retirante_raw or "").strip()
        retirante_user = None
        if matricula_retirante and matricula_retirante != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({
                    "success": False,
                    "message": "Apenas administrador/gerente pode registrar devolução em nome de outro usuário.",
                }), 403
            retirante_user = Usuario.query.filter_by(matricula=matricula_retirante).first()
            if not retirante_user:
                return jsonify({"success": False, "message": "Usuário não encontrado."}), 400
        else:
            retirante_user = current_user

        eventos_criados = []
        resultados = []

        # Processar cada item
        for idx, item_data in enumerate(itens, 1):
            codigo = item_data.get("codigo")
            quantidade = item_data.get("quantidade")
            observacao_item = item_data.get("observacao", "")

            if not codigo:
                resultados.append({"index": idx, "success": False, "message": "Código não informado"})
                continue

            try:
                quantidade_int = int(quantidade)
                if quantidade_int <= 0:
                    raise ValueError()
            except (ValueError, TypeError):
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Quantidade inválida"})
                continue

            item = Item.query.filter((Item.codigo_item == str(codigo).strip())).first()
            if not item:
                resultados.append({"index": idx, "codigo": codigo, "success": False, "message": "Item não encontrado"})
                continue

            # Verificar se NÃO é ferramenta
            categoria_text = (item.categoria or '').lower()
            if 'ferrament' in categoria_text:
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": False,
                    "message": "Use a API de devolução de ferramentas para este item"
                })
                continue

            obs_final = (observacao_item or observacao_geral or "").strip() or None
            try:
                evento = inventory_service.registrar_devolucao_material(
                    codigo=item.codigo_item,
                    quantidade=quantidade_int,
                    matricula=retirante_user.matricula,
                    observacao=obs_final,
                    commit=False,
                )
                eventos_criados.append(evento)
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": True,
                    "descricao": item.descricao,
                    "quantidade": quantidade_int
                })
            except Exception as e:
                resultados.append({
                    "index": idx,
                    "codigo": codigo,
                    "success": False,
                    "message": str(e),
                })

        if not eventos_criados:
            return jsonify({
                "success": False,
                "message": "Nenhum material foi devolvido",
                "resultados": resultados
            }), 400

        db.session.commit()

        # Aviso no sino do site e do app: um só para a leva inteira.
        try:
            from ..services.notification_router import NotificationRouterService
            NotificationRouterService.route_multiple_inventory_events([evento.id_evento for evento in eventos_criados])
        except Exception as e:
            logger.warning(f"Falha ao enviar o aviso da devolução: {e}")

        return jsonify({
            "success": True,
            "message": f"{len(eventos_criados)} material(is) devolvido(s) com sucesso",
            "resultados": resultados
        }), 201

    except Exception as e:
        db.session.rollback()
        logger.exception(f"Erro em devolver_multipla_materiais_mobile: {e}")
        return jsonify({"success": False, "message": "Erro interno ao processar devoluções"}), 500


@blueprint.get("/ferramentas_ativas/<matricula>")
@token_required
def listar_ferramentas_ativas_mobile(current_user: Usuario, matricula: str):
    """Lista ferramentas ativas de um funcionário específico."""
    try:
        # Verificar permissão
        if matricula != current_user.matricula and not _is_admin_or_manager(current_user):
            return jsonify({
                "success": False,
                "message": "Sem permissão para visualizar ferramentas de outro usuário"
            }), 403

        # Buscar ferramentas ativas
        retiradas = RetiradaFerramenta.query.filter(
            RetiradaFerramenta.matricula == matricula,
            RetiradaFerramenta.status == 'em_uso'
        ).all()

        ferramentas_data = []
        for retirada in retiradas:
            item = Item.query.filter_by(codigo_item=retirada.codigo_item).first()
            if not item:
                continue

            # Calcular dias em uso
            dias_em_uso = 0
            if retirada.data_retirada:
                dias_em_uso = (TimeService.now_db() - retirada.data_retirada).days

            ferramentas_data.append({
                'codigo_barras': item.codigo_item,
                'descricao': item.descricao,
                'categoria': item.categoria,
                'data_retirada': retirada.data_retirada.isoformat() if retirada.data_retirada else None,
                'dias_em_uso': dias_em_uso,
                'local_servico': retirada.local_servico,
                'observacao': retirada.observacao,
            })

        return jsonify({
            "success": True,
            "data": ferramentas_data
        }), 200

    except Exception as e:
        logger.exception(f"Erro em listar_ferramentas_ativas_mobile: {e}")
        return jsonify({"success": False, "message": "Erro ao buscar ferramentas ativas"}), 500


@blueprint.post("/retirar")
@token_required
def retirar_mobile(current_user: Usuario):
    """Registra retirada de material pelo app mobile (guia de replicação APK)."""
    try:
        data = request.get_json() or {}
        codigo = data.get("codigo")
        quantidade = data.get("quantidade")
        observacao = data.get("observacao", "")
        local_servico = data.get("local_servico", "")
        matricula_retirante_raw = data.get("matricula_retirante")
        requested_unit = _normalize_saida_unit_request(
            data.get("unidade_saida") or data.get("unidade_fracionada") or data.get("unidade_medida")
        )
        tipo_custodia = _normalize_tipo_custodia(data.get("tipo_custodia"))
        operational_context = _collect_operational_context(data)
        usa_fracao = str(data.get("modo_fracionado") or data.get("liquido_habilitado") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )

        if not codigo:
            return jsonify({"success": False, "message": "Código do item é obrigatório"}), 400

        local_servico = str(local_servico or "").strip().upper()
        matricula_retirante = (matricula_retirante_raw or "").strip()

        if not matricula_retirante:
            return jsonify({
                "success": False,
                "message": "Selecione quem está retirando antes de concluir.",
            }), 400

        if not local_servico:
            return jsonify({
                "success": False,
                "message": "Informe o local de serviço antes de concluir.",
            }), 400

        quantidade_resolvida = None

        item = Item.query.filter(
            (Item.codigo_item == str(codigo).strip())
        ).first()

        if not item:
            return jsonify({"success": False, "message": "Item não encontrado"}), 404

        if bool(getattr(item, "pre_cadastro_pendente", False)):
            return jsonify({"success": False, "message": PRE_CADASTRO_PENDING_EXIT_MESSAGE}), 400

        if not usa_fracao:
            try:
                quantidade_resolvida, requested_unit = _parse_saida_quantity_value(
                    item,
                    quantidade,
                    requested_unit=requested_unit,
                )
            except ValueError:
                return jsonify({"success": False, "message": "Quantidade inválida"}), 400
            if requested_unit in {"cm", "m"}:
                observacao = _append_linear_withdrawal_note(
                    observacao,
                    quantity_base=float(quantidade_resolvida),
                    requested_unit=requested_unit,
                    original_quantity=float(quantidade),
                )

        # Obter parâmetros de embalagens (se enviados pelo mobile)
        retirada_embalagens_raw = data.get("retirada_embalagens")
        retirada_unidades_soltas_raw = data.get("retirada_unidades_soltas")
        
        quantidade_operacao = float(quantidade_resolvida or 0)
        fracao_payload: dict[str, Any] = {}
        # 17/12/2026 (app 2.11.3): kg/L digitado direto. Vira saída fracionada aqui mesmo, sem fração nem tipo de
        # produto, do mesmo jeito que a Saída Fracionada do site registra "5 kg" de um balde de 10 kg.
        fracao_direta = (not usa_fracao) and requested_unit in {"kg", "litro"}
        if fracao_direta:
            fracao_payload = _fracao_direta_payload(requested_unit, quantidade_operacao)
            observacao = _nota_fracao_direta(observacao, quantidade=quantidade_operacao, unidade=requested_unit)
        if usa_fracao:
            tipo_id = data.get("liquido_tipo_produto") or data.get("tipo_produto_id")
            fracao_numerador = data.get("liquido_fracao_numerador") or data.get("fracao_numerador")
            fracao_denominador = data.get("liquido_fracao_denominador") or data.get("fracao_denominador")
            total_embalagem_raw = data.get("liquido_total_embalagem") or data.get("quantidade_total_embalagem")

            entry = LIQUID_PRODUCT_TYPES_BY_ID.get(str(tipo_id or "").strip())
            if not entry:
                return jsonify({"success": False, "message": "Tipo de produto líquido não reconhecido"}), 400

            try:
                numerador = int(fracao_numerador or 0)
                denominador = int(fracao_denominador or 0)
            except ValueError:
                return jsonify({"success": False, "message": "Selecione uma fração válida"}), 400

            if numerador <= 0 or denominador <= 0 or numerador > denominador:
                return jsonify({"success": False, "message": "Fração selecionada é inválida"}), 400

            try:
                total_embalagem = float(total_embalagem_raw or 0)
            except ValueError:
                return jsonify({"success": False, "message": "Informe a capacidade total da embalagem"}), 400

            if total_embalagem <= 0:
                return jsonify({"success": False, "message": "Informe a capacidade total da embalagem"}), 400

            unidade_item_raw = (item.unidade or "").strip()
            unidade_item = _infer_unidade(unidade_item_raw)
            unidade_calculo = unidade_item
            if unidade_item not in {"litro", "quilo"}:
                unidade_calculo = _infer_unidade(entry.get("default_unit") or "litro")
            if unidade_calculo not in {"litro", "quilo"}:
                unidade_calculo = "litro"

            fracao = numerador / denominador
            quantidade_calculada = total_embalagem * fracao

            retirada_litros: float | None = None
            retirada_quilos: float | None = None

            if unidade_calculo == "litro":
                retirada_litros = quantidade_calculada
                quantidade_para_saida = retirada_litros
                restante = max(total_embalagem - retirada_litros, 0.0)
            else:
                retirada_quilos = quantidade_calculada
                quantidade_para_saida = retirada_quilos
                restante = max(total_embalagem - retirada_quilos, 0.0)

            if unidade_item not in {"litro", "quilo"}:
                quantidade_para_saida = fracao

            if quantidade_para_saida <= 0:
                return jsonify({"success": False, "message": "Quantidade calculada deve ser positiva"}), 400

            if retirada_litros is not None:
                retirada_litros = round(retirada_litros, 6)
            if retirada_quilos is not None:
                retirada_quilos = round(retirada_quilos, 6)
            quantidade_para_saida = round(quantidade_para_saida, 6)
            restante = round(restante, 6)

            unidade_display = unidade_item_raw or ("litro" if unidade_calculo == "litro" else "quilo")
            unidade_retirada = "L" if unidade_calculo == "litro" else "kg"
            retirada_valor = retirada_litros if unidade_calculo == "litro" else retirada_quilos
            retirada_valor = float(retirada_valor or 0)
            resumo_observacao = (
                f"Saída fracionada {numerador}/{denominador} de {total_embalagem:.2f} {unidade_display}. "
                f"Retirada: {retirada_valor:.2f} {unidade_retirada}. "
                f"Restante estimado: {restante:.2f} {unidade_display}."
            )
            if unidade_item not in {"litro", "quilo"}:
                resumo_observacao += f" Quantidade registrada: {quantidade_para_saida:.3f} {unidade_display or 'un'}"
            if observacao:
                observacao = f"{observacao} | {resumo_observacao}"
            else:
                observacao = resumo_observacao

            quantidade_operacao = float(quantidade_para_saida)
            fracao_payload = {
                "usou_fracao": True,
                "tipo_produto": entry["label"],
                "fracao_numerador": numerador,
                "fracao_denominador": denominador,
                "quantidade_total_embalagem": total_embalagem,
                "quantidade_retirada_em_litros": retirada_litros,
                "quantidade_retirada_em_quilos": retirada_quilos,
                "quantidade_restante": restante,
            }

        # Validar/Processar saldo considerando sistema de embalagens
        from galint_flask.services.embalagem_service import EmbalagemService, embalagem_service
        
        # Determinar se a retirada é em embalagens ou unidades
        em_embalagens = False
        if retirada_embalagens_raw is not None and retirada_embalagens_raw > 0:
            em_embalagens = True
            quantidade_operacao = float(retirada_embalagens_raw)
        elif retirada_unidades_soltas_raw is not None and retirada_unidades_soltas_raw > 0:
            em_embalagens = False
            quantidade_operacao = float(retirada_unidades_soltas_raw)
        
        usa_embalagens = EmbalagemService.tem_embalagem(item) and not usa_fracao and not fracao_direta
        saldo_atual = 0.0
        if not usa_embalagens:
            # Sistema tradicional ou fração
            try:
                saldo_atual = float(item.get_saldo_atual() or 0)
            except Exception:
                saldo_atual = 0.0

            if saldo_atual < float(quantidade_operacao or 0):
                return jsonify({
                    "success": False,
                    "message": f"Saldo insuficiente. Disponível: {int(saldo_atual) if saldo_atual.is_integer() else saldo_atual}",
                }), 400

        retirante_user = None
        if matricula_retirante and matricula_retirante != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({
                    "success": False,
                    "message": "Apenas administrador/gerente pode registrar retirada em nome de outro usuário.",
                }), 403
            retirante_user = Usuario.query.filter_by(matricula=matricula_retirante).first()
            if not retirante_user:
                return jsonify({
                    "success": False,
                    "message": "Usuário (retirante) não encontrado.",
                }), 400
        else:
            retirante_user = current_user

        is_tool_item = inventory_service._is_tool_item(item)
        payload_saida = MovimentoPayload(
            codigo=item.codigo_item,
            quantidade=float(quantidade_operacao or 0),
            matricula=retirante_user.matricula,
            observacao=str(observacao or "").upper() or None,
            local_servico=str(local_servico or "").upper() or None,
            atividade_operacional=operational_context.get("atividade_operacional"),
            ordem_servico=operational_context.get("ordem_servico"),
            centro_custo=operational_context.get("centro_custo"),
            tipo_produto=fracao_payload.get("tipo_produto") if fracao_payload else None,
            fracao_numerador=fracao_payload.get("fracao_numerador") if fracao_payload else None,
            fracao_denominador=fracao_payload.get("fracao_denominador") if fracao_payload else None,
            quantidade_total_embalagem=fracao_payload.get("quantidade_total_embalagem") if fracao_payload else None,
            quantidade_retirada_em_litros=fracao_payload.get("quantidade_retirada_em_litros") if fracao_payload else None,
            quantidade_retirada_em_quilos=fracao_payload.get("quantidade_retirada_em_quilos") if fracao_payload else None,
            quantidade_restante=fracao_payload.get("quantidade_restante") if fracao_payload else None,
            em_embalagens=bool(em_embalagens) if em_embalagens is not None else None,
            modo_fracionado=bool(fracao_payload),
            tipo_custodia=tipo_custodia,
            canal_saida=("ferramentas" if is_tool_item else ("fracionado" if fracao_payload else "materiais")),
        )
        inventory_service.validate_exit_payload_policy(item, payload_saida)
        if is_tool_item and tipo_custodia != "permanente":
            qtd = int(max(1, round(float(quantidade_operacao or 1))))
            inventory_service._ensure_tool_withdrawal_limit(item.codigo_item, retirante_user.matricula, qtd)

        ledger_result = inventory_service.mirror_legacy_movement(
            product_id=item.codigo_item,
            movement_type="saida",
            quantity=float(quantidade_operacao or 0),
            payload=payload_saida,
            metadata={
                "reference_type": "api_mobile_retirar",
            },
        )

        saida = Saida()
        saida.codigo_item = item.codigo_item
        saida.quantidade = quantidade_operacao
        saida.matricula = retirante_user.matricula
        saida.data_saida = TimeService.now_db()
        saida.observacao = str(observacao or "").upper()
        saida.local_servico = str(local_servico or "").upper()
        apply_operational_context(
            saida,
            activity=operational_context.get("atividade_operacional"),
            order=operational_context.get("ordem_servico"),
            cost_center=operational_context.get("centro_custo"),
        )
        if hasattr(saida, "tipo_custodia"):
            saida.tipo_custodia = tipo_custodia

        if fracao_payload:
            if getattr(saida.__class__, "usou_fracao", None) is not None:
                saida.usou_fracao = True
            for attr_name, value in fracao_payload.items():
                if value is not None and hasattr(saida, attr_name):
                    setattr(saida, attr_name, value)

        db.session.add(saida)
        # Se for ferramenta, criar retirada antes do commit (apenas custódia diária)
        try:
            categoria_text = (item.categoria or '').lower()
            if 'ferrament' in categoria_text and tipo_custodia != "permanente":
                qtd = int(max(1, round(float(quantidade_operacao or 1))))
                
                # VALIDAÇÃO CRÍTICA: Verificar se há saldo disponível para ferramentas
                from sqlalchemy import func
                quantidade_em_uso = db.session.query(
                    func.coalesce(func.sum(RetiradaFerramenta.quantidade), 0)
                ).filter(
                    RetiradaFerramenta.codigo_item == item.codigo_item,
                    RetiradaFerramenta.status == 'em_uso'
                ).scalar() or 0
                
                try:
                    if usa_embalagens:
                        saldo_atual_ferramenta = float(EmbalagemService.calcular_estoque_total(item) or 0)
                    else:
                        saldo_atual_ferramenta = float(item.get_saldo_atual() or 0)
                except Exception:
                    saldo_atual_ferramenta = 0.0

                saldo_disponivel_ferramenta = saldo_atual_ferramenta - quantidade_em_uso
                
                if saldo_disponivel_ferramenta < qtd:
                    db.session.rollback()
                    return jsonify({
                        "success": False,
                        "message": f"Ferramenta indisponível. {int(quantidade_em_uso)} em uso por outro(s) funcionário(s)"
                    }), 400
                
                retirada = RetiradaFerramenta(
                    codigo_item=item.codigo_item,
                    matricula=retirante_user.matricula,
                    quantidade=qtd,
                    local_servico=str(local_servico or '').upper(),
                    observacao=str(observacao or '').upper(),
                    status='em_uso',
                )
                db.session.add(retirada)
        except ValueError as ve:
            # Exceção de validação deve retornar erro ao cliente
            db.session.rollback()
            return jsonify({"success": False, "message": str(ve)}), 400
        except Exception as e:
            # Outros erros apenas logam mas não interrompem
            logger.warning(f"Erro ao criar RetiradaFerramenta para {item.codigo_item}: {e}")

        db.session.commit()
        if ledger_result is not None:
            ledger_result.metadata["reference_id"] = str(saida.id_saida)
            inventory_service.finalize_ledger_mirror(ledger_result)
        inventory_service.invalidate_realtime_views()

        try:
            if usa_embalagens:
                novo_saldo = round(float(EmbalagemService.calcular_estoque_total(item) or 0), 6)
            else:
                novo_saldo = round(float(item.get_saldo_atual() or 0), 6)
        except Exception:
            novo_saldo = None

        # Aviso no sino do site e do app
        try:
            from ..services.notification_router import NotificationRouterService

            if tipo_custodia == "permanente":
                NotificationRouterService.route_permanent_custody(saida.id_saida)
            else:
                NotificationRouterService.route_withdrawal(saida.id_saida, force_single=True)
        except Exception as e:
            logger.warning(f"Falha ao enviar notificação roteada: {e}")

        return jsonify({
            "success": True,
            "message": "Retirada registrada com sucesso",
            "data": {
                "saida_id": saida.id_saida,
                "retirado_por": {
                    "matricula": retirante_user.matricula,
                    "nome": retirante_user.nome,
                },
                "item": {
                    "codigo": item.codigo_item,
                    "descricao": item.descricao,
                    "saldo": novo_saldo,
                },
            },
        }), 201

    except ValueError as e:
        db.session.rollback()
        return jsonify({
            "success": False,
            "message": str(e),
        }), 400

    except Exception as e:
        db.session.rollback()
        logger.exception("Erro ao registrar retirada mobile")
        return jsonify({
            "success": False,
            "message": f"Erro ao processar retirada: {str(e)}",
        }), 500


@blueprint.post("/devolver_custodia_lote")
@token_required
def devolver_custodia_lote_mobile(current_user: Usuario):
    """Dá baixa em várias ferramentas do card de Custódia Diária de uma vez e manda UMA notificação só (09/12/2026:
    "no apk as notificações ficam separadas ... tem que virar uma imagem única das devoluções").

    Cada item usa `saida_id` (ou `id`): devolve pela mesma regra do /devolver, mas sem o aviso por item; no fim, a leva
    inteira vira um aviso agrupado (route_multiple_inventory_events), de onde sai a imagem única no WhatsApp.
    """
    try:
        if not _pode_devolver_pelo_app(current_user):
            return jsonify({"success": False, "message": "Acesso negado"}), 403

        data = request.get_json() or {}
        itens = data.get("itens")
        if not itens or not isinstance(itens, list):
            return jsonify({"success": False, "message": "Lista de itens é obrigatória"}), 400

        event_ids: list[int] = []
        resultados = []
        for idx, item_data in enumerate(itens, 1):
            if not isinstance(item_data, dict):
                resultados.append({"index": idx, "success": False, "message": "Item inválido"})
                continue
            identificador = item_data.get("saida_id") or item_data.get("id")
            try:
                identificador_int = int(identificador)
            except (TypeError, ValueError):
                resultados.append({"index": idx, "success": False, "message": "Identificador da saída inválido"})
                continue
            try:
                event_id = ToolCustodyService.register_return(identificador_int, "Devolução via mobile", notificar=False)
            except ValueError as exc:
                resultados.append({"index": idx, "saida_id": identificador_int, "success": False, "message": str(exc)})
                continue
            except Exception:
                db.session.rollback()
                logger.exception("Erro ao devolver item do lote de custódia diária")
                resultados.append({"index": idx, "saida_id": identificador_int, "success": False, "message": "Erro ao devolver"})
                continue
            if event_id is not None:
                event_ids.append(int(event_id))
            resultados.append({
                "index": idx, "saida_id": identificador_int, "success": True,
                "codigo": item_data.get("codigo"), "descricao": item_data.get("descricao"),
            })

        feitos = sum(1 for resultado in resultados if resultado.get("success"))
        if not feitos:
            return jsonify({"success": False, "message": "Nenhuma ferramenta foi devolvida", "resultados": resultados}), 400

        if event_ids:
            try:
                from ..services.notification_router import NotificationRouterService

                NotificationRouterService.route_multiple_inventory_events(event_ids)
            except Exception:
                logger.warning("Falha ao notificar as devoluções agrupadas", exc_info=True)

        return jsonify({
            "success": True,
            "message": f"{feitos} ferramenta(s) devolvida(s) com sucesso",
            "resultados": resultados,
            "event_ids": event_ids,
        }), 201

    except Exception:
        db.session.rollback()
        logger.exception("Erro em devolver_custodia_lote_mobile")
        return jsonify({"success": False, "message": "Erro interno ao processar devoluções"}), 500


@blueprint.post("/devolver")
@token_required
def devolver_ferramenta_mobile(current_user: Usuario):
    """Registra devolução de ferramenta (categoria Ferramentas) pelo app mobile.

    Importante: devolução de ferramenta NÃO é "entrada" (não deve criar Entrada).
    A devolução é registrada como InventarioEvento (tipo: devolucao_ferramenta).
    """
    try:
        if not _pode_devolver_pelo_app(current_user):
            return jsonify({"success": False, "message": "Acesso negado"}), 403

        data = request.get_json() or {}
        saida_id_raw = data.get("saida_id")
        codigo = (data.get("codigo") or "").strip()
        quantidade = data.get("quantidade")
        matricula_devolvedor = (data.get("matricula_devolvedor") or "").strip()

        if saida_id_raw not in (None, ""):
            try:
                saida_id = int(saida_id_raw)
            except (TypeError, ValueError):
                return jsonify({"success": False, "message": "Saída inválida"}), 400

            saida = Saida.query.get(saida_id)
            if not saida:
                return jsonify({"success": False, "message": "Saída não encontrada"}), 404

            item = saida.item or Item.query.filter(Item.codigo_item == saida.codigo_item).first()
            if not item:
                return jsonify({"success": False, "message": "Item não encontrado"}), 404

            categoria = (item.categoria or "").strip().lower()
            if "ferrament" not in categoria:
                return jsonify({
                    "success": False,
                    "message": "Somente itens da categoria 'Ferramentas' podem ser devolvidos.",
                }), 400

            if matricula_devolvedor and matricula_devolvedor != (saida.matricula or ""):
                return jsonify({
                    "success": False,
                    "message": "A saída informada não pertence ao colaborador selecionado.",
                }), 400

            try:
                ToolCustodyService.register_return(saida_id, "Devolução via mobile")
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400

            db.session.expire_all()
            item = Item.query.filter(Item.codigo_item == saida.codigo_item).first()

            try:
                novo_saldo = round(float(item.get_saldo_atual() or 0), 6) if item else None
            except Exception:
                novo_saldo = None

            return jsonify({
                "success": True,
                "message": "Devolução registrada com sucesso",
                "data": {
                    "item": {
                        "codigo": item.codigo_item if item else saida.codigo_item,
                        "descricao": item.descricao if item else None,
                        "saldo": novo_saldo,
                    }
                },
            }), 201

        if not codigo:
            return jsonify({"success": False, "message": "Código do item é obrigatório"}), 400

        try:
            quantidade_int = int(quantidade)
            if quantidade_int <= 0:
                raise ValueError()
        except (ValueError, TypeError):
            return jsonify({"success": False, "message": "Quantidade inválida"}), 400

        item = Item.query.filter(Item.codigo_item == codigo).first()
        if not item:
            return jsonify({"success": False, "message": "Item não encontrado"}), 404

        categoria = (item.categoria or "").strip().lower()
        if "ferrament" not in categoria:
            return jsonify({
                "success": False,
                "message": "Somente itens da categoria 'Ferramentas' podem ser devolvidos.",
            }), 400

        devolvedor_user = current_user
        if matricula_devolvedor and matricula_devolvedor != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({"success": False, "message": "Acesso negado"}), 403
            devolvedor_user = Usuario.query.filter_by(matricula=matricula_devolvedor).first()
            if not devolvedor_user:
                return jsonify({"success": False, "message": "Usuário devolvedor não encontrado"}), 404

        try:
            retiradas_ativas = _retiradas_ativas_para_devolucao(
                item.codigo_item, quantidade_int, preferir_matricula=devolvedor_user.matricula,
            )
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

        retiradas_com_responsabilidade = [
            (retirada.id, _texto_responsabilidade_ferramenta(retirada, devolvedor_user))
            for retirada in retiradas_ativas
        ]
        responsabilidades = [texto for _, texto in retiradas_com_responsabilidade if texto]

        # Registrar devolução como evento de inventário (evita tratar como adição/Entrada)
        ledger_result = inventory_service.mirror_legacy_movement(
            product_id=item.codigo_item,
            movement_type="devolucao",
            quantity=float(quantidade_int),
            payload=MovimentoPayload(
                codigo=item.codigo_item,
                quantidade=float(quantidade_int),
                matricula=devolvedor_user.matricula,
                is_devolucao=True,
            ),
            metadata={
                "reference_type": "api_mobile_devolver",
                "legacy_event_type": "devolucao_ferramenta",
            },
        )

        _encerrar_retiradas_mobile(retiradas_com_responsabilidade)
        evento = InventarioEvento(
            codigo_item=item.codigo_item,
            matricula=devolvedor_user.matricula,
            quantidade=float(quantidade_int),
            tipo="devolucao_ferramenta",
            descricao=(
                " | ".join(filter(None, [
                    f"Devolução de Ferramenta (mobile): {item.descricao or 'Item'}",
                    "; ".join(responsabilidades),
                ]))
            ),
            data_evento=TimeService.now_db(),
        )
        db.session.add(evento)
        db.session.commit()
        if ledger_result is not None:
            ledger_result.metadata["reference_id"] = str(evento.id_evento)
            inventory_service.finalize_ledger_mirror(ledger_result)

        # Aviso no sino do site e do app
        try:
            from ..services.notification_router import NotificationRouterService
            NotificationRouterService.route_inventory_event(evento.id_evento)
        except Exception as e:
            logger.warning(f"Falha ao enviar o aviso da devolução: {e}")

        try:
            novo_saldo = round(float(item.get_saldo_atual() or 0), 6)
        except Exception:
            novo_saldo = None

        return jsonify({
            "success": True,
            "message": "Devolução registrada com sucesso",
            "data": {
                "item": {
                    "codigo": item.codigo_item,
                    "descricao": item.descricao,
                    "saldo": novo_saldo,
                },
                "responsabilidade": "; ".join(responsabilidades),
            },
        }), 201

    except Exception as e:
        db.session.rollback()
        logger.exception("Erro ao registrar devolução mobile")
        return jsonify({
            "success": False,
            "message": f"Erro ao processar devolução: {str(e)}",
        }), 500


def _resposta_sera_que_temos(consulta: str):
    """Itens parecidos com a foto, do mais para o menos parecido, com saldo e foto (como na consulta do app)."""
    from ..services import busca_visual

    try:
        resultado = busca_visual.consultar(consulta)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    except busca_visual.BuscaVisualIndisponivel as exc:
        return jsonify({"success": False, "message": str(exc)}), 503
    if not resultado.get("pronto"):
        return jsonify({"success": True, "pronto": False, "consulta": consulta}), 200

    notas = [r for r in resultado.get("resultados") or [] if r.get("codigo")]
    # Sempre os 3 primeiros (a Fase 0 mostrou que limiar fixo não serve); o 4º e o 5º só quando empatam com o 3º
    # (itens que usam a mesma foto, como as CURVA 90 de 32/40/50/60 mm).
    if len(notas) > 3:
        corte = float(notas[2].get("nota") or 0) - 0.005
        notas = notas[:3] + [r for r in notas[3:] if float(r.get("nota") or 0) >= corte]
    codigos = [str(r["codigo"]) for r in notas]
    itens = (
        Item.query.options(selectinload(Item.product_units))
        .filter(Item.codigo_item.in_(codigos), Item.pre_cadastro_pendente.isnot(True))
        .all()
    ) if codigos else []
    por_codigo = {item.codigo_item: item for item in itens}
    with balance_provider.prefetched_balances(itens):
        lista = [
            {**_serialize_mobile_stock_item(por_codigo[str(r["codigo"])]), "nota": r.get("nota")}
            for r in notas
            if str(r["codigo"]) in por_codigo
        ]
    return jsonify({"success": True, "pronto": True, "consulta": consulta, "itens": lista, "ms": resultado.get("ms")}), 200


@blueprint.post("/sera-que-temos")
@token_required
def sera_que_temos_mobile(current_user: Usuario):
    """"Será que temos!?" (26/11/2026): foto do celular → itens parecidos do estoque (DINOv2 + OpenCLIP).

    A primeira busca liga o serviço de visão; enquanto ele carrega, a resposta é {"pronto": false} e o app pergunta
    de novo em GET /sera-que-temos/<consulta>.
    """
    from ..services import busca_visual

    foto = request.files.get("foto")
    if foto is None:
        return jsonify({"success": False, "message": "Falta a foto."}), 400
    if not busca_visual.disponivel():
        return jsonify({"success": False, "message": "O Será que temos!? não está instalado neste servidor."}), 503
    try:
        consulta = busca_visual.guardar_consulta(foto)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    busca_visual.garantir_ligado()
    return _resposta_sera_que_temos(consulta)


@blueprint.get("/sera-que-temos/<consulta>")
@token_required
def sera_que_temos_resultado_mobile(current_user: Usuario, consulta: str):
    return _resposta_sera_que_temos(consulta)


@blueprint.post("/sera-que-temos/<consulta>/confirmar")
@token_required
def sera_que_temos_confirmar_mobile(current_user: Usuario, consulta: str):
    """A pessoa tocou no item certo: a foto vira referência dele e a próxima busca acerta mais."""
    from ..services import busca_visual

    codigo = str((request.get_json(silent=True) or {}).get("codigo") or "").strip()
    if not codigo:
        return jsonify({"success": False, "message": "Falta o item."}), 400
    try:
        busca_visual.confirmar(consulta, codigo, matricula=getattr(current_user, "matricula", None))
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    return jsonify({"success": True}), 200


@blueprint.get("/devolucao/tipo/<path:codigo>")
@token_required
def tipo_devolucao_mobile(current_user: Usuario, codigo: str):
    """Como o item volta na devolução do app (26/11/2026): ferramenta, fracionado ou unitário.

    Pedido do usuário: "sempre que for devolução, reconheça se é ferramenta, fracionado ou item unitário;
    se devolver uma lata de tinta pela metade, tenho que pôr que foi metade". A unidade é a mesma que
    registrar_devolucao_material usa (litro, quilo, metro, unidade ou par), e "conteudo" é quanto cabe
    numa embalagem nessa unidade (lata de 18 L = 18), para o app oferecer ¼, ½ e ¾ da lata.
    """
    item = db.session.get(Item, (codigo or "").strip())
    if item is None:
        return jsonify({"success": False, "message": "Item não encontrado"}), 404
    if "ferrament" in (item.categoria or "").strip().lower():
        return jsonify({"success": True, "data": {"tipo": "ferramenta", "unidade": "unidade", "unidade_curta": "un", "decimal": False}})
    unidade = inventory_service._get_default_material_return_unit_code(item)
    meta = inventory_service._build_material_return_unit_meta(unidade)
    embalagem = (item.tipo_embalagem_novo or "").strip().lower() or None
    conteudo = None
    if embalagem and embalagem != unidade:
        try:
            from ..services.unit_conversion_engine import unit_conversion_engine

            por_embalagem = float(unit_conversion_engine.convert_item_to_base(item, 1.0, embalagem).quantity_base)
            por_unidade = float(unit_conversion_engine.convert_item_to_base(item, 1.0, unidade).quantity_base)
            conteudo = round(por_embalagem / por_unidade, 6) if por_embalagem > 0 and por_unidade > 0 else None
        except Exception:
            conteudo = None
    return jsonify({
        "success": True,
        "data": {
            "tipo": "fracionado" if meta["allow_decimal"] else "unitario",
            "unidade": unidade,
            "unidade_curta": meta["unit_display"],
            "decimal": bool(meta["allow_decimal"]),
            "embalagem": embalagem if conteudo and conteudo > 0 else None,
            "conteudo": conteudo if conteudo and conteudo > 0 else None,
        },
    })


@blueprint.post("/devolver_material")
@token_required
def devolver_material_mobile(current_user: Usuario):
    """Registra devolução de material (qualquer categoria exceto Ferramentas) pelo app mobile.

    Gera registro em Entrada para aparecer no histórico de entradas.
    """
    try:
        if not _pode_devolver_pelo_app(current_user):
            return jsonify({"success": False, "message": "Acesso negado"}), 403

        data = request.get_json() or {}
        codigo = (data.get("codigo") or "").strip()
        quantidade = data.get("quantidade")
        matricula_devolvedor = (data.get("matricula_devolvedor") or "").strip()

        if not codigo:
            return jsonify({"success": False, "message": "Código do item é obrigatório"}), 400

        # Devolução fracionada pelo app (26/11/2026). Pedido do usuário: "se devolver uma lata de tinta pela
        # metade, tenho que pôr que foi metade". Item em litro, quilo ou metro aceita fração (a lata de 18 L
        # pela metade chega aqui como 9, na unidade base do item); unidade e ferramenta seguem inteiras.
        try:
            quantidade_num = float(str(quantidade).strip().replace(",", "."))
            if not (quantidade_num > 0) or quantidade_num == float("inf"):
                raise ValueError()
        except (ValueError, TypeError):
            return jsonify({"success": False, "message": "Quantidade inválida"}), 400
        quantidade_int = int(round(quantidade_num))

        item = Item.query.filter(Item.codigo_item == codigo).first()
        if not item:
            return jsonify({"success": False, "message": "Item não encontrado"}), 404

        categoria = (item.categoria or "").strip().lower()
        if "ferrament" in categoria and abs(quantidade_num - quantidade_int) > 1e-9:
            return jsonify({"success": False, "message": "Ferramenta volta em unidades inteiras."}), 400

        devolvedor_user = current_user
        if matricula_devolvedor and matricula_devolvedor != current_user.matricula:
            if not _is_admin_or_manager(current_user):
                return jsonify({"success": False, "message": "Acesso negado"}), 403
            devolvedor_user = Usuario.query.filter_by(matricula=matricula_devolvedor).first()
            if not devolvedor_user:
                return jsonify({"success": False, "message": "Usuário devolvedor não encontrado"}), 404

        # Compatibilidade: se o app chamar /devolver_material para Ferramentas,
        # executar o fluxo correto (InventarioEvento + baixa de custódia), sem criar Entrada.
        if "ferrament" in categoria:
            try:
                retiradas_ativas = _retiradas_ativas_para_devolucao(
                    item.codigo_item, quantidade_int, preferir_matricula=devolvedor_user.matricula,
                )
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400

            retiradas_com_responsabilidade = [
                (retirada.id, _texto_responsabilidade_ferramenta(retirada, devolvedor_user))
                for retirada in retiradas_ativas
            ]
            responsabilidades = [texto for _, texto in retiradas_com_responsabilidade if texto]

            ledger_result = inventory_service.mirror_legacy_movement(
                product_id=item.codigo_item,
                movement_type="devolucao",
                quantity=float(quantidade_int),
                payload=MovimentoPayload(
                    codigo=item.codigo_item,
                    quantidade=float(quantidade_int),
                    matricula=devolvedor_user.matricula,
                    is_devolucao=True,
                ),
                metadata={
                    "reference_type": "api_mobile_devolver_material",
                    "legacy_event_type": "devolucao_ferramenta",
                },
            )

            _encerrar_retiradas_mobile(retiradas_com_responsabilidade)
            evento = InventarioEvento(
                codigo_item=item.codigo_item,
                matricula=devolvedor_user.matricula,
                quantidade=float(quantidade_int),
                tipo="devolucao_ferramenta",
                descricao=(
                    " | ".join(filter(None, [
                        f"Devolução de Ferramenta (mobile via /devolver_material): {item.descricao or 'Item'}",
                        "; ".join(responsabilidades),
                    ]))
                ),
                data_evento=TimeService.now_db(),
            )
            db.session.add(evento)
            db.session.commit()
            if ledger_result is not None:
                ledger_result.metadata["reference_id"] = str(evento.id_evento)
                inventory_service.finalize_ledger_mirror(ledger_result)

            # Aviso no sino do site e do app
            try:
                from ..services.notification_router import NotificationRouterService
                NotificationRouterService.route_inventory_event(evento.id_evento)
            except Exception as e:
                logger.warning(f"Falha ao enviar o aviso da devolução: {e}")

            try:
                novo_saldo = round(float(item.get_saldo_atual() or 0), 6)
            except Exception:
                novo_saldo = None

            return jsonify({
                "success": True,
                "message": "Ferramenta devolvida com sucesso",
                "data": {
                    "item": {
                        "codigo": item.codigo_item,
                        "descricao": item.descricao,
                        "saldo": novo_saldo,
                    },
                    "responsabilidade": "; ".join(responsabilidades),
                },
            }), 201

        unidade_devolucao = inventory_service._get_default_material_return_unit_code(item)
        unidade_app = inventory_service._normalize_material_return_unit_code(data.get("unidade"))
        if unidade_app and unidade_app != unidade_devolucao:
            quantidade_num = inventory_service._convert_material_quantity_between_units(
                item=item, quantity=quantidade_num, from_unit=unidade_app, to_unit=unidade_devolucao
            )
            if quantidade_num <= 0:
                return jsonify({"success": False, "message": "Unidade de devolução inválida para este item."}), 400
        quantidade_num = round(quantidade_num, 6)
        unit_meta = inventory_service._build_material_return_unit_meta(unidade_devolucao)
        if not unit_meta["allow_decimal"] and abs(quantidade_num - round(quantidade_num)) > 1e-6:
            return jsonify({"success": False, "message": "Este item volta em quantidade inteira."}), 400

        # 2.6.2 (27/11/2026): quem devolve nem sempre é quem retirou. Com retirada pendente dele, abate a dele; sem,
        # abate a retirada pendente mais recente de quem retirou ("Retirado por X | Devolvido por Y"), como o site
        # já permite. Sem retirada pendente de ninguém, segue recusada, e o aviso diz por quê ("Já devolvida: a
        # última retirada (1 unidade, ISAQUE GABRIEL, 07/08/2026) voltou em 04/09/2026."). Origem: a LUVA CORRER
        # SOLDA 25MM, recusada só com "não há retirada pendente para este material".
        pendente_proprio = inventory_service.get_material_return_pending(
            codigo=item.codigo_item,
            matricula=devolvedor_user.matricula,
            unit_code=unidade_devolucao,
        )
        evento = inventory_service.registrar_devolucao_material(
            codigo=item.codigo_item,
            quantidade=quantidade_num if unit_meta["allow_decimal"] else round(quantidade_num),
            retirada_matricula=devolvedor_user.matricula if pendente_proprio > 1e-9 else None,
            devolvido_por_matricula=devolvedor_user.matricula,
            from_unit=unidade_devolucao,
            observacao=None,
            commit=True,
        )

        # Aviso no sino do site e do app
        try:
            if evento and hasattr(evento, 'id_evento'):
                from ..services.notification_router import NotificationRouterService
                logger.info(f"[DEVOLVER_MATERIAL] Enviando notificação roteada para evento {evento.id_evento}")
                NotificationRouterService.route_inventory_event(evento.id_evento)
                logger.info("[DEVOLVER_MATERIAL] Notificação roteada enviada com sucesso")
        except Exception as e:
            logger.error(f"[DEVOLVER_MATERIAL] Falha ao enviar notificação roteada: {e}", exc_info=True)

        try:
            novo_saldo = round(float(item.get_saldo_atual() or 0), 6)
        except Exception:
            novo_saldo = None

        return jsonify({
            "success": True,
            "message": "Material devolvido com sucesso",
            "data": {
                "item": {
                    "codigo": item.codigo_item,
                    "descricao": item.descricao,
                    "saldo": novo_saldo,
                }
            },
        }), 201

    except ValueError as e:
        db.session.rollback()
        return jsonify({
            "success": False,
            "message": str(e),
        }), 400

    except Exception as e:
        db.session.rollback()
        logger.exception("Erro ao devolver material mobile")
        return jsonify({
            "success": False,
            "message": f"Erro ao processar devolução de material: {str(e)}",
        }), 500


def _mobile_report_file(report: report_export_service.Report, fmt: str):
    content = report.render(fmt)
    return send_file(
        BytesIO(content),
        mimetype=report_export_service.FORMATS[fmt],
        as_attachment=True,
        download_name=report.filename(fmt),
    )


def _mobile_report_from_args(tipo: str, args) -> tuple[report_export_service.Report, dict[str, Any]]:
    """Monta o relatório pedido pelo app. ValueError vira 400 com a mensagem."""
    scope = (args.get("escopo") or args.get("scope") or "all").strip().lower()
    if scope not in report_export_service.SCOPES:
        raise ValueError("Escopo inválido")
    if tipo in {"dia", "daily"}:
        raw_day = (args.get("data") or "").strip()
        try:
            day = date.fromisoformat(raw_day) if raw_day else None
        except ValueError as exc:
            raise ValueError("Data inválida") from exc
        return report_export_service.daily_report(day, scope), {}
    if tipo in {"mes", "monthly"}:
        today = TimeService.now_local()
        try:
            year = int(args.get("ano") or args.get("year") or today.year)
            month = int(args.get("mes") or args.get("month") or today.month)
        except (TypeError, ValueError) as exc:
            raise ValueError("Ano/mês inválido") from exc
        if not 1 <= month <= 12 or not 2000 <= year <= 2100:
            raise ValueError("Ano/mês inválido")
        return report_export_service.monthly_report(year, month, scope), {}
    if tipo in {"consumo", "consumption"}:
        panel = finance_service.get_consumption_panel_report(
            (args.get("exercicio") or "").strip() or None,
            local_name=(args.get("local") or "").strip() or None,
            category_name=(args.get("categoria") or "").strip() or None,
            employee_id=(args.get("matricula") or "").strip() or None,
        )
        return (
            report_export_service.consumption_report(panel=panel),
            {"opcoes": report_export_service.consumption_options(panel)},
        )
    raise ValueError("Relatório inválido")


@blueprint.get("/relatorios/<tipo>")
@mobile_login_required
def mobile_relatorio(tipo: str):
    """Relatórios do app (23/11/2026): o resumo para a tela e o arquivo em PDF ou Excel.

    formato=resumo (padrão) devolve o JSON da tela; formato=pdf|xlsx devolve o arquivo que o app
    compartilha no WhatsApp. Os dois saem do mesmo relatório (report_export_service).
    """
    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    fmt = (request.args.get("formato") or "resumo").strip().lower()
    if fmt != "resumo" and fmt not in report_export_service.FORMATS:
        return jsonify({"success": False, "message": "Formato inválido"}), 400
    try:
        report, extra = _mobile_report_from_args(tipo.strip().lower(), request.args)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    if fmt == "resumo":
        return jsonify({"success": True, "data": {**report.as_summary_json(), **extra}}), 200
    return _mobile_report_file(report, fmt)


@blueprint.get("/reports/daily")
@mobile_login_required
def mobile_report_daily():
    """Rota do app até a 2.2.4. Agora sai do mesmo relatório legível (PDF ou xlsx)."""
    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    fmt = (request.args.get("format") or "pdf").strip().lower()
    try:
        report, _ = _mobile_report_from_args("dia", request.args)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    return _mobile_report_file(report, "xlsx" if fmt == "xlsx" else "pdf")


@blueprint.get("/reports/monthly")
@mobile_login_required
def mobile_report_monthly():
    """Rota do app até a 2.2.4. Agora sai do mesmo relatório legível (PDF ou xlsx)."""
    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    if not request.args.get("year") or not request.args.get("month"):
        return jsonify({"success": False, "message": "Ano/mês inválido"}), 400
    fmt = (request.args.get("format") or "pdf").strip().lower()
    try:
        report, _ = _mobile_report_from_args("mes", request.args)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    return _mobile_report_file(report, "xlsx" if fmt == "xlsx" else "pdf")


@blueprint.get("/erp/overview")
@mobile_login_required
def mobile_erp_overview():
    current_user = g.mobile_user
    today_start = datetime.combine(date.today(), datetime.min.time())
    total_itens = Item.query.count()
    total_quantidade = inventory_service.total_quantity()
    categorias_raw = db.session.query(Item.categoria).distinct().all()
    total_categorias = len({(row[0] or "Sem categoria") for row in categorias_raw})

    withdrawals_today = Saida.query.filter(Saida.data_saida >= today_start).count()
    entries_today = Entrada.query.filter(Entrada.data_entrada >= today_start).count()
    inventory_events_today = InventarioEvento.query.filter(InventarioEvento.data_evento >= today_start).count()
    recent_movements = [
        _serialize_mobile_feed_entry(entry)
        for entry in inventory_service.list_movements_feed(limit=8)
    ]

    unread_count = 0
    recent_notifications: list[dict[str, Any]] = []
    router_summary = {
        "notify_enabled": False,
        "push_enabled": False,
    }
    try:
        from ..services.galint_notify_service import GalintNotifyService
        from ..services.notification_router import NotificationRouterService

        inbox = GalintNotifyService.list_inbox(matricula=current_user.matricula, page=1, per_page=5)
        unread_count = int(inbox.get("unread_count") or 0)
        recent_notifications = [
            {
                "id": row.get("id"),
                "title": row.get("title"),
                "category": row.get("category"),
                "message_type": row.get("message_type"),
                "created_at": row.get("created_at"),
            }
            for row in inbox.get("items") or []
        ]
        router_status = NotificationRouterService.status_payload()
        router_summary = {
            "notify_enabled": bool(router_status.get("notify_enabled")),
            "push_enabled": bool(router_status.get("push_enabled")),
        }
    except Exception:
        logger.exception("Erro ao carregar resumo de notificacoes mobile")

    return jsonify({
        "success": True,
        "data": {
            "user": {
                "nome": current_user.nome,
                "matricula": current_user.matricula,
                "cargo": current_user.cargo,
                "setor": current_user.setor,
                "role": "admin" if _is_admin_flag(current_user) else ("manager" if _is_admin_or_manager(current_user) else "operador"),
                "can_manage_documents": _mobile_documents_available() and _mobile_admin_only(current_user),
                "can_view_reports": _mobile_admin_only(current_user),
            },
            "stock": {
                "total_itens": int(total_itens),
                "total_quantidade": int(total_quantidade),
                "total_categorias": int(total_categorias),
            },
            "movement_stats": {
                "today": {
                    "entradas": int(entries_today),
                    "saidas": int(withdrawals_today),
                    "inventario": int(inventory_events_today),
                },
            },
            "recent_movements": recent_movements,
            "notifications": {
                "unread_count": unread_count,
                "recent": recent_notifications,
                "router": router_summary,
            },
            "features": {
                "documentos_fiscais": _mobile_documents_available() and _mobile_admin_only(current_user),
                "document_modes": _mobile_document_mode_cards(),
                "reports": {
                    "daily": _mobile_admin_only(current_user),
                    "monthly": _mobile_admin_only(current_user),
                    "history": _mobile_admin_only(current_user),
                    "consumption": _mobile_admin_only(current_user),
                },
            },
        },
    }), 200


@blueprint.get("/reports/consumption")
@mobile_login_required
def mobile_consumption_report():
    current_user = g.mobile_user
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    panel = finance_service.get_consumption_panel_report(
        (request.args.get("exercicio") or "").strip() or None,
        local_name=(request.args.get("local") or "").strip() or None,
        category_name=(request.args.get("categoria") or "").strip() or None,
        employee_id=(request.args.get("matricula") or "").strip() or None,
    )
    return jsonify({
        "success": True,
        "data": _serialize_mobile_consumption_panel(panel),
    }), 200


@blueprint.get("/reports/consumption/pdf")
@mobile_login_required
def mobile_consumption_report_pdf():
    """Rota do app até a 2.2.4. Agora sai do mesmo relatório legível."""
    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    report, _ = _mobile_report_from_args("consumo", request.args)
    if report.is_empty:
        return jsonify({"success": False, "message": "Não há dados de consumo para gerar este relatório."}), 404
    return _mobile_report_file(report, "pdf")


@blueprint.get("/produtos/buscar/<codigo>")
@mobile_login_required
def buscar_produto(codigo: str):
    """Busca produto por código de barras."""
    if not codigo:
        return jsonify({"error": "Código não fornecido"}), 400

    item_model = _find_item_by_barcode(codigo)
    item = inventory_service.get_item(item_model.codigo_item) if item_model else None

    if not item:
        return jsonify({
            "found": False,
            "codigo": codigo,
            "message": "Produto não encontrado",
        }), 404

    return jsonify({
        "found": True,
        "produto": {
            "codigo": item.get("codigo"),
            "descricao": item.get("descricao"),
            "categoria": item.get("categoria"),
            "marca": item.get("marca") or item.get("setor"),
            "saldo": item.get("saldo"),
            "estoque_minimo": item.get("estoque_minimo"),
            "unidade": item.get("unidade"),
            "localizacao": item.get("localizacao"),
        },
    }), 200


@blueprint.post("/produtos/cadastrar")
@mobile_login_required
def cadastrar_produto():
    """Cadastra novo produto via código de barras."""
    return jsonify({
        "error": "Cadastro de itens foi removido do app mobile. Utilize a tela web de Documentos Fiscais para entrada de estoque.",
        "feature": "mobile_item_maintenance_disabled",
    }), 410


@blueprint.get("/categorias")
@mobile_login_required
def listar_categorias():
    """Lista categorias disponíveis."""
    categorias = category_catalog_service.list_form_choices()
    return jsonify({"categorias": categorias}), 200


MOBILE_DOCUMENT_PACKAGING_OPTIONS: tuple[str, ...] = (
    "par",
    "rolo",
    "lata",
    "balde",
    "bombona",
    "caixa",
    "pacote",
    "fardo",
    "saco",
    "litro",
)


def _mobile_documents_available() -> bool:
    return bool(current_app.config.get("FEATURE_NOTAS_ENABLED", True))


def _mobile_admin_only(current_user: Usuario) -> bool:
    return _is_admin_flag(current_user)


def _packaging_proof_fields(item: Item) -> dict[str, Any]:
    from ..services.item_lookup_service import packaging_proof_fields

    return packaging_proof_fields(item)


def _serialize_mobile_stock_item(item: Item) -> dict[str, Any]:
    try:
        from ..services.embalagem_service import EmbalagemService

        estoque_formatado = EmbalagemService.formatar_estoque(item) if EmbalagemService.tem_embalagem(item) else None
    except Exception:
        estoque_formatado = None

    foto_path = (item.foto_path or "").strip() or None
    foto_url = operation_visual_payload_service._build_photo_url(foto_path)
    return {
        "id": item.codigo_item,
        "descricao": item.descricao,
        "codigo_barras": item.codigo_item,
        "categoria": item.categoria,
        "localizacao": item.localizacao,
        "marca": item.marca,
        "quantidade": round(float(item.get_saldo_fisico_total() or 0), 6),
        # 07/12/2026: a unidade em que o saldo é contado, como o site mostra ("Metro" no rolo, não "Rolo"/"Unidade").
        "unidade": resolve_item_display_unit_label(item),
        "unidade_cadastro": item.unidade,
        "saldo_display": item.get_saldo_fisico_display(),
        "estoque_minimo": item.estoque_minimo,
        "tipo_embalagem_novo": item.tipo_embalagem_novo,
        "unidades_por_embalagem": item.unidades_por_embalagem,
        # 24/12/2026: em que a retirada sai ('embalagem', 'unidade' ou None = os dois); o app mostra só esse botão.
        "sai_em": normalizar_sai_em(getattr(item, "sai_em", None)),
        # Prova real do lançamento de NF no app (24/11/2026): a mesma conta de embalagem do servidor.
        **_packaging_proof_fields(item),
        "estoque_embalagens": item.estoque_embalagens,
        "estoque_unidades_soltas": item.estoque_unidades_soltas,
        "estoque_formatado": estoque_formatado,
        "pre_cadastro_pendente": bool(getattr(item, "pre_cadastro_pendente", False)),
        "foto_path": foto_path,
        "foto_url": foto_url,
        "barcode_image_path": (item.barcode_image_path or "").strip() or None,
    }


def _normalize_mobile_document_type(raw_value: str | None, *, fallback: str = "nf") -> str:
    normalized = (raw_value or "").strip().lower()
    if normalized in {"nf", "cupom", "recibo", "manual"}:
        return normalized
    return fallback


def _resolve_mobile_document_type(
    *,
    ui_mode: str | None,
    raw_document_type: str | None,
    origem_valor: str | None,
    comprovacao_status: str | None,
    supplier_id: int | None,
    supplier_name: str | None,
    supplier_cnpj: str | None,
    chave_acesso: str | None,
    data_emissao_raw: str | None,
) -> str:
    ui_mode_normalized = _normalize_mobile_document_type(ui_mode, fallback="")
    if ui_mode_normalized:
        return ui_mode_normalized

    tipo_documento = _normalize_mobile_document_type(raw_document_type, fallback="nf")
    if tipo_documento != "nf":
        return tipo_documento

    origem_normalizada = (origem_valor or "").strip().lower()
    comprovacao_normalizada = (comprovacao_status or "").strip().lower()
    has_supplier = bool(supplier_id or (supplier_name or "").strip() or (supplier_cnpj or "").strip())
    has_emission_date = bool((data_emissao_raw or "").strip())
    has_access_key = bool((chave_acesso or "").strip())

    if (
        origem_normalizada == "valor_estimado"
        and comprovacao_normalizada == "sem_comprovacao"
        and not has_supplier
        and not has_emission_date
        and not has_access_key
    ):
        return "manual"

    return tipo_documento


def _parse_mobile_decimal(raw_value: Any, *, fallback: float | None = None) -> float | None:
    if raw_value in (None, ""):
        return fallback
    if isinstance(raw_value, (int, float)):
        return float(raw_value)

    raw = str(raw_value).strip().replace(" ", "")
    if not raw:
        return fallback
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")

    try:
        return float(raw)
    except ValueError:
        return fallback


def _parse_mobile_date(raw_value: Any, *, fallback: date | None = None) -> date | None:
    if raw_value in (None, ""):
        return fallback
    if isinstance(raw_value, date) and not isinstance(raw_value, datetime):
        return raw_value
    if isinstance(raw_value, datetime):
        return raw_value.date()

    raw = str(raw_value).strip()
    if not raw:
        return fallback

    for parser in (date.fromisoformat,):
        try:
            return parser(raw)
        except ValueError:
            pass

    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue

    return fallback


def _normalize_mobile_packaging_type(raw_value: str | None) -> str | None:
    normalized = (raw_value or "").strip().lower()
    if not normalized:
        return None
    if normalized in MOBILE_DOCUMENT_PACKAGING_OPTIONS:
        return normalized
    raise ValueError("Unidade da compra/NF inválida para o novo item.")


def _build_mobile_packaging_payload(
    *,
    base_unit: str,
    packaging_type: str | None,
    content_per_package: float | None,
) -> dict[str, Any]:
    if not packaging_type:
        return {}

    normalized_base_unit = ensure_base_item_unit(base_unit, fallback="Unidade")
    if packaging_type == "par":
        if normalized_base_unit == "Par":
            return {}
        raise ValueError(
            "Quando a compra vier em par, use tambem Par como unidade interna do item novo."
        )

    if content_per_package is None or float(content_per_package) <= 0:
        raise ValueError(
            "Informe o conteudo por embalagem do item novo para fechar a conversao documental."
        )

    content_value = float(content_per_package)
    if packaging_type == "litro" and content_value > 1.0:
        raise ValueError(
            "Para recipientes acima de 1 litro, use Lata, Balde ou Bombona como unidade da compra."
        )

    payload: dict[str, Any] = {
        "tipo_embalagem_novo": packaging_type,
        "unidades_por_embalagem": content_value,
    }
    if normalized_base_unit == "Litro":
        payload["litros_por_embalagem"] = content_value
    elif normalized_base_unit in {"Metro", "Quilo"}:
        payload["grandeza_referencia"] = content_value
    return payload


def _validate_mobile_document_registration_fields(
    *,
    numero_documento: str,
    tipo_documento: str,
    supplier_id: int | None,
    supplier_name: str | None,
    supplier_cnpj: str | None,
    data_emissao: date | None,
    data_recebimento: date | None,
    comprovacao_status: str | None = None,
    observacao: str | None = None,
) -> None:
    missing_fields: list[str] = []
    tipo_documento_normalizado = (tipo_documento or "").strip().lower()
    cnpj_allowed = finance_service.document_allows_supplier_cnpj(tipo_documento_normalizado)
    has_supplier_reference = bool(
        supplier_id
        or (supplier_name or "").strip()
        or (((supplier_cnpj or "").strip()) if cnpj_allowed else "")
    )
    if not (numero_documento or "").strip():
        missing_fields.append("numero do documento")
    if tipo_documento_normalizado != "manual" and not has_supplier_reference:
        missing_fields.append("fornecedor ou CNPJ da loja" if cnpj_allowed else "fornecedor")
    if data_recebimento is None:
        missing_fields.append("data de recebimento")
    if tipo_documento_normalizado == "nf" and data_emissao is None:
        missing_fields.append("data de emissao")

    comprovacao = (comprovacao_status or "").strip().lower()
    if comprovacao in {"sem_comprovacao", "parcial"} and not (observacao or "").strip():
        missing_fields.append("observacao financeira")

    if missing_fields:
        raise ValueError(
            "Complete o cadastro do documento antes de salvar: " + ", ".join(missing_fields) + "."
        )


def _build_mobile_document_unit_options() -> list[str]:
    seen: set[str] = set()
    options: list[str] = []
    for value in BASE_ITEM_UNIT_OPTIONS:
        normalized = (value or "").strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            options.append(normalized)
    return options


def _serialize_mobile_document_item(item: Item) -> dict[str, Any]:
    return {
        "id": item.codigo_item,
        "codigo": item.codigo_item,
        "descricao": item.descricao,
        "categoria": item.categoria,
        "marca": item.marca,
        "unidade": resolve_item_display_unit_label(item),
        "unidade_cadastro": item.unidade,
        "saldo": round(float(item.get_saldo_fisico_total() or 0.0), 6),
        "saldo_display": item.get_saldo_fisico_display(),
        "tipo_embalagem_novo": item.tipo_embalagem_novo,
        "unidades_por_embalagem": item.unidades_por_embalagem,
        **_packaging_proof_fields(item),
    }


def _mobile_document_mode_cards() -> list[dict[str, str]]:
    return [
        {"value": "nf", "label": "Nota fiscal"},
        {"value": "cupom", "label": "Cupom não fiscal"},
        {"value": "recibo", "label": "Recibo"},
        {"value": "manual", "label": "Manual"},
    ]


def _serialize_mobile_feed_entry(entry: dict[str, Any]) -> dict[str, Any]:
    data_value = entry.get("data")
    return {
        "id": entry.get("id"),
        "tipo": entry.get("tipo"),
        "codigo": entry.get("codigo"),
        "descricao": entry.get("descricao"),
        "quantidade": round(float(entry.get("quantidade") or 0.0), 6),
        "data": data_value.isoformat() if hasattr(data_value, "isoformat") else None,
        "responsavel": entry.get("responsavel") or entry.get("usuario") or entry.get("matricula"),
        "observacao": entry.get("observacao") or None,
        "local_servico": entry.get("local_servico") or None,
        "matricula": entry.get("matricula") or None,
    }


def _serialize_mobile_consumption_panel(panel: dict[str, Any]) -> dict[str, Any]:
    return {
        "exercise": panel.get("exercise") or {},
        "exercise_options": panel.get("exercise_options") or [],
        "overview": panel.get("overview") or {},
        "scope_type": panel.get("scope_type") or "geral",
        "scope_title": panel.get("scope_title") or "Painel de consumo",
        "scope_subtitle": panel.get("scope_subtitle") or "Visão simplificada do consumo no mobile.",
        "filters": panel.get("filters") or {},
        "current_local": panel.get("current_local"),
        "current_category": panel.get("current_category"),
        "current_employee": panel.get("current_employee"),
        "locations": (panel.get("locations") or [])[:12],
        "categories": (panel.get("categories") or [])[:12],
        "employees": (panel.get("employees") or [])[:12],
        "distribution_charts": (panel.get("distribution_charts") or [])[:3],
        "recent_entries": (panel.get("recent_entries") or [])[:12],
        "entries_count": len(panel.get("entries") or []),
        "global_locations": (panel.get("global_locations") or [])[:24],
        "global_categories": (panel.get("global_categories") or [])[:24],
        "global_employees": (panel.get("global_employees") or [])[:24],
    }


def _serialize_mobile_daily_custody_panel(items: list[dict[str, Any]]) -> dict[str, Any]:
    groups_map: dict[str, dict[str, Any]] = {}

    for item in items or []:
        group_key = str(
            item.get("matricula_full")
            or item.get("matricula")
            or item.get("usuario")
            or item.get("codigo")
            or "sem-matricula"
        )
        group = groups_map.setdefault(
            group_key,
            {
                "key": group_key,
                "usuario": item.get("usuario") or "Funcionário não identificado",
                "matricula": item.get("matricula") or "-",
                "matricula_full": item.get("matricula_full") or item.get("matricula") or "",
                "locations": [],
                "items": [],
                "overdue_count": 0,
                "max_days": 0,
            },
        )

        days_in_use = int(item.get("dias_em_uso") or 0)
        tool_key = f"{item.get('source') or 'saida'}:{item.get('id') or item.get('codigo') or '0'}"

        group["max_days"] = max(group["max_days"], days_in_use)
        if item.get("atrasada"):
            group["overdue_count"] += 1
        if item.get("local_servico"):
            group["locations"].append(item.get("local_servico"))

        group["items"].append(
            {
                "tool_key": tool_key,
                "id": item.get("id"),
                "saida_id": item.get("id") if (item.get("source") or "saida") == "saida" else None,
                "source": item.get("source") or "saida",
                "codigo": item.get("codigo") or "",
                "descricao": item.get("descricao") or "Ferramenta",
                "observacao": item.get("observacao") or None,
                "quantidade": int(round(float(item.get("quantidade") or 0))),
                "local_servico": item.get("local_servico") or "Não informado",
                "data_retirada_iso": item.get("data_retirada_iso") or None,
                "dias_em_uso": days_in_use,
                "atrasada": bool(item.get("atrasada")),
            }
        )

    groups: list[dict[str, Any]] = []
    total_tools = 0
    total_overdue = 0

    for group in groups_map.values():
        group["items"].sort(
            key=lambda current_item: (
                int(current_item.get("dias_em_uso") or 0),
                str(current_item.get("descricao") or ""),
            ),
            reverse=True,
        )
        group["locations"] = list(dict.fromkeys(group.get("locations") or []))[:4]
        group["total_tools"] = len(group.get("items") or [])
        total_tools += group["total_tools"]
        total_overdue += int(group.get("overdue_count") or 0)
        groups.append(group)

    groups.sort(
        key=lambda group: (
            -int(group.get("overdue_count") or 0),
            -int(group.get("max_days") or 0),
            str(group.get("usuario") or ""),
        )
    )

    return {
        "summary": {
            "employees": len(groups),
            "tools": total_tools,
            "overdue": total_overdue,
        },
        "groups": groups,
    }


@blueprint.get("/custodia-diaria")
@token_required
def mobile_daily_custody_panel(current_user: Usuario):
    if not _can_operate_mobile_custody(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    items = ToolCustodyService.get_daily_custody_feed_items()
    return jsonify(
        {
            "success": True,
            "data": _serialize_mobile_daily_custody_panel(items),
        }
    ), 200


@blueprint.get("/custodia")
@token_required
def mobile_com_quem_esta(current_user: Usuario):
    """Com quem estão as ferramentas (app 2.6.2, comando de voz "custódia").

    Pedido do usuário em 27/11/2026: "coloca um comando de custódia, para sabermos com quem está a ferramenta".
    Mesma conta da página Custódia de ferramentas do site (ToolCustodyService.get_all_employees_with_tools:
    temporária e permanente, sem devolução). ?codigo=<código ou código de barras> filtra um item. Só leitura.
    """
    codigo = (request.args.get("codigo") or "").strip()
    codigo_item = None
    if codigo:
        item = _find_item_by_barcode(codigo)
        if not item:
            return jsonify({"success": False, "message": "Item não encontrado"}), 404
        codigo_item = item.codigo_item

    linhas: list[dict[str, Any]] = []
    for pessoa in ToolCustodyService.get_all_employees_with_tools():
        for ferramenta in pessoa.get("tools") or []:
            if codigo_item and ferramenta.get("codigo_item") != codigo_item:
                continue
            local = str(ferramenta.get("local_servico") or "").strip()
            linhas.append({
                "codigo": ferramenta.get("codigo_item"),
                "descricao": ferramenta.get("descricao"),
                "nome": pessoa.get("nome"),
                "matricula": pessoa.get("matricula"),
                "quantidade": ferramenta.get("quantidade"),
                "desde": ferramenta.get("data_saida_formatada"),
                "dias": int(ferramenta.get("days_in_use") or 0),
                "local": "" if local == "Não informado" else local,
                "tipo_custodia": ferramenta.get("tipo_custodia") or "temporaria",
                "atrasada": bool(ferramenta.get("is_alert")),
            })
    linhas.sort(key=lambda linha: (str(linha["descricao"] or ""), str(linha["nome"] or "")))
    return jsonify({"success": True, "data": linhas}), 200


def _ips_da_rede() -> list[str]:
    """O IP deste computador na rede local (a interface da rota padrão; nenhum pacote sai)."""
    import socket

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        return [ip] if ip and not ip.startswith("127.") else []
    except OSError:
        return []


@blueprint.get("/servidor")
def mobile_servidor():
    """Onde achar este GALINT (app 2.7.7). Pedido do usuário em 01/12/2026: "quando a porta do servidor mudar por algum
    motivo, já altere automático no APK". O app que não acha mais o endereço salvo pergunta aqui, pelo endereço
    publicado, qual é o da rede local agora, e troca sozinho. A porta da rede: a desta conexão, quando o pedido chega
    direto ao GALINT da rede; pelo publicado (outro processo), GALINT_PORTA_REDE (padrão 5000)."""
    if current_app.config.get("GALINT_PUBLICO"):
        porta = int(os.environ.get("GALINT_PORTA_REDE") or 5000)
    else:
        porta = int(request.environ.get("SERVER_PORT") or os.environ.get("GALINT_PORTA_REDE") or 5000)
    publico = (os.environ.get("GALINT_PUBLIC_URL") or "").strip().rstrip("/")
    return jsonify({
        "success": True,
        "publico": publico or None,
        "rede": [f"http://{ip}:{porta}" for ip in _ips_da_rede()],
    }), 200


@blueprint.post("/qr/ler")
@token_required
def mobile_qr_ler(current_user: Usuario):
    """App 2.7.6, "💻 Entrar no computador": o QR da tela de login foi lido; devolve o computador e três números
    (um é o da tela). Ver services/login_qr.py (01/12/2026, login web por QR como o Pipocas)."""
    from ..services import login_qr

    try:
        dados = login_qr.ler_qr((request.get_json(silent=True) or {}).get("qr"), current_user)
    except login_qr.QrInvalido as erro:
        return jsonify({"success": False, "codigo": erro.codigo, "message": erro.mensagem}), erro.status
    return jsonify({"success": True, "data": dados}), 200


@blueprint.post("/qr/confirmar")
@token_required
def mobile_qr_confirmar(current_user: Usuario):
    """O número tocado no app (depois da digital): o navegador que mostrou o QR entra com este usuário."""
    from ..services import login_qr

    corpo = request.get_json(silent=True) or {}
    try:
        registro = login_qr.confirmar_qr(corpo.get("qr"), current_user, corpo.get("numero"))
    except login_qr.QrInvalido as erro:
        return jsonify({"success": False, "codigo": erro.codigo, "message": erro.mensagem}), erro.status
    logger.info("[QR] %s liberou a entrada no navegador %s (%s)", current_user.matricula, registro.navegador, registro.ip)
    return jsonify({"success": True, "data": {"computador": registro.navegador or "Navegador"}}), 200


# Unidade de devolução → sufixo curto da lista "Saíram hoje" (unidade e par sem sufixo: "usado 4 de 16").
_UNIDADE_CURTA = {"metro": "m", "litro": "L", "quilo": "kg"}


def _numero_curto(valor: float) -> str:
    """12.0 → "12"; 2.5 → "2,5" (até 3 casas)."""
    texto = f"{round(float(valor or 0.0), 3):.3f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",") or "0"


def _ferramenta_em_uso_por_saida(codigo: str, matricula: str) -> dict[int, float]:
    """Unidades em uso de uma ferramenta pela pessoa, distribuídas pelas saídas dela, da mais recente para a mais antiga.

    Antes (app 2.7.5) a conta corria só pelas saídas de hoje; com a lista de todos os dias de um colaborador (app 2.12.0)
    ela corre pelo histórico inteiro dele no item. Para as saídas de hoje o resultado é o mesmo: as mais recentes
    recebem primeiro.
    """
    em_uso = float(sum(
        int(r.quantidade or 1)
        for r in RetiradaFerramenta.query.filter(
            RetiradaFerramenta.codigo_item == codigo,
            RetiradaFerramenta.matricula == matricula,
            RetiradaFerramenta.status == "em_uso",
        ).all()
    ))
    resultado: dict[int, float] = {}
    if em_uso <= 0:
        return resultado
    saidas = (
        db.session.query(Saida.id_saida, Saida.quantidade)
        .filter(Saida.codigo_item == codigo, Saida.matricula == matricula)
        .order_by(Saida.data_saida.desc(), Saida.id_saida.desc())
        .all()
    )
    for id_saida, quantidade in saidas:
        desta = min(float(quantidade or 1), em_uso)
        resultado[int(id_saida)] = desta
        em_uso -= desta
        if em_uso <= 1e-9:
            break
    return resultado


def _linhas_de_saidas(saidas: list[Saida]) -> list[dict[str, Any]]:
    """As linhas da lista de devolução do app, uma por saída (da rota de hoje e da do colaborador).

    `pendente` é da própria saída; `pendente_quantidade` soma o que falta voltar das saídas da lista daquele item por
    aquela pessoa; `data` (aaaa-mm-dd) separa os dias na lista do colaborador.
    """
    pendencias: dict[tuple[str, str], Any] = {}
    linhas: list[dict[str, Any]] = []
    from ..services.embalagem_service import EmbalagemService
    from ..services.legacy_stock_normalizer import quantidades_base_das_saidas

    em_base = quantidades_base_das_saidas(saidas)  # o texto "1 rolo", não "1 metro" (22/12/2026)
    for saida in saidas:
        item = saida.item
        if item is None:
            continue
        ferramenta = "ferrament" in str(item.categoria or "").lower()
        chave = (str(saida.codigo_item or ""), str(saida.matricula or ""))
        if chave not in pendencias:
            try:
                if ferramenta:
                    pendencias[chave] = {"por_saida": _ferramenta_em_uso_por_saida(chave[0], chave[1])}
                else:
                    pendencias[chave] = {"por_saida": inventory_service.material_return_by_saida(
                        codigo=chave[0], matricula=chave[1]
                    )}
            except Exception:
                logger.exception("Saídas para devolução: pendência de %s/%s", chave[0], chave[1])
                pendencias[chave] = None
        conta = pendencias[chave]
        restante: float | None = None
        devolvida_as = None
        conta_linha: dict[str, Any] | None = None
        if conta is not None and ferramenta:
            restante = float(conta["por_saida"].get(int(saida.id_saida or 0), 0.0))
        elif conta is not None:
            desta = conta["por_saida"].get(int(saida.id_saida or 0)) or {}
            restante = float(desta.get("restante") or 0.0)
            devolvido = float(desta.get("devolvido") or 0.0)
            if devolvido > 1e-9:
                retirado = float(desta.get("retirado") or 0.0)
                conta_linha = {
                    "retirado": round(retirado, 3),
                    "devolvido": round(devolvido, 3),
                    "usado": round(max(0.0, retirado - devolvido), 3),
                    "unidade": _UNIDADE_CURTA.get(str(desta.get("unidade") or "unidade"), ""),
                    "hora": desta["devolvida_em"].strftime("%H:%M") if desta.get("devolvida_em") else "",
                }
                restante = 0.0
            elif restante <= 1e-9 and desta.get("devolvida_em"):
                devolvida_as = desta["devolvida_em"].strftime("%H:%M")
        quantidade_base = em_base.get(int(saida.id_saida or 0), float(saida.quantidade or 0))
        try:
            quantidade_texto = EmbalagemService.formatar_quantidade(quantidade_base, item)
        except Exception:
            quantidade_texto = f"{quantidade_base:g} {item.unidade or ''}".strip()
        if conta_linha is not None and conta_linha["usado"] <= 1e-9:
            devolvida_as = conta_linha["hora"] or None  # voltou tudo: "1 unidade  ✓ devolvido 09:32", como antes
        elif conta_linha is not None:
            sufixo = f" {conta_linha['unidade']}" if conta_linha["unidade"] else ""
            quantidade_texto = f"usado {_numero_curto(conta_linha['usado'])} de {_numero_curto(conta_linha['retirado'])}{sufixo}"
            devolvida_as = f"{_numero_curto(conta_linha['devolvido'])}{sufixo}"
        foto_path = stock_count_service.photo_static_path(item)
        linhas.append({
            "id": saida.id_saida,
            "codigo": item.codigo_item,
            "descricao": item.descricao,
            "quantidade": float(saida.quantidade or 0),
            "quantidade_texto": quantidade_texto,
            "nome": saida.usuario.nome if saida.usuario else None,
            "matricula": saida.matricula,
            "local": str(saida.local_servico or "").strip(),
            "hora": saida.data_saida.strftime("%H:%M") if saida.data_saida else "",
            "data": saida.data_saida.date().isoformat() if saida.data_saida else None,
            "ferramenta": ferramenta,
            "pendente": None if restante is None else restante > 1e-9,
            "pendente_saida": None if restante is None else round(restante, 3),
            "devolvida_as": devolvida_as,
            "conta": conta_linha,
            "foto_url": operation_visual_payload_service._build_photo_url(foto_path) if foto_path else None,
            "_chave": chave,
        })
    total_hoje: dict[tuple[str, str], float] = {}
    for linha in linhas:
        if linha["pendente_saida"] is not None:
            total_hoje[linha["_chave"]] = total_hoje.get(linha["_chave"], 0.0) + linha["pendente_saida"]
    for linha in linhas:
        chave = linha.pop("_chave")
        linha["pendente_quantidade"] = round(total_hoje[chave], 3) if chave in total_hoje else None
    return linhas


@blueprint.get("/saidas/hoje")
@token_required
def mobile_saidas_de_hoje(current_user: Usuario):
    """Saídas de hoje, da mais recente para a mais antiga (app 2.7.5, lista da Devolução).

    Pedido do usuário em 01/12/2026: "quando dermos um comando de devolução de qualquer material, quero que apareça a
    lista de todos os materiais que saíram no dia corrente; então eu escolho e dou a devolução". Materiais e
    ferramentas (tabela saidas). `pendente` diz se ainda há o que devolver daquele item por aquela pessoa (material:
    get_material_return_pending; ferramenta: custódia em uso), para o app marcar o que já voltou. Quem tem "App só
    de retirada" devolve em nome próprio, então vê só as saídas dele. Só leitura.

    App 2.8.2 (02/12/2026, "PRECISO QUE DÊ PARA SELECIONAR MAIS DE 1 ITEM POR VEZ PARA DEVOLUÇÃO"): `pendente_quantidade`
    diz quanto ainda falta devolver daquele item por aquela pessoa, na unidade base (a mesma da devolução de material;
    ferramenta: unidades em uso), para a devolução de vários itens já vir preenchida. A `quantidade` da saída é a que
    foi digitada (3 pacotes = 3) e não serve para isso.
    """
    if not _pode_devolver_pelo_app(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    inicio = datetime.combine(TimeService.now_db().date(), datetime.min.time())
    consulta = (
        Saida.query.options(selectinload(Saida.item), selectinload(Saida.usuario))
        .filter(Saida.data_saida >= inicio)
        .order_by(Saida.data_saida.desc(), Saida.id_saida.desc())
    )
    if not _is_admin_or_manager(current_user):
        consulta = consulta.filter(Saida.matricula == current_user.matricula)

    # 08/12/2026 ("as devoluções, quando eram realizadas via apk, ficavam opacas e inselecionáveis... e não fica mais"):
    # `pendente` é da própria saída. Material: o que falta voltar dela (inventory_service.material_return_by_saida, a
    # mesma conta que barra a devolução repetida); antes era o pendente da vida inteira da pessoa no item, e a linha da
    # luminária do RAIMUNDO seguia acesa depois da devolução. Ferramenta: as unidades em uso vão da saída mais recente
    # para a mais antiga. `pendente_quantidade` (preenche a devolução de vários itens) = soma do que falta voltar das
    # saídas de hoje daquele item por aquela pessoa; `devolvida_as` = hora da devolução que fechou a saída.
    #
    # 22/12/2026, pedido do usuário (prints da Devolução do SAMUEL: ARRUELA 1/4 "16 unidades" depois de devolver as 16,
    # e "Devolver 2 itens" com "5904" na arruela e "de 4" no parafuso de que já tinham voltado 12): "na pagina de
    # seleção dos materiais que posso devolver a quantidade que foi usada após a devolução... Como está hoje, causa
    # duvidas e duvidas gera erros". Material que já teve devolução fecha a linha: o que não voltou foi usado
    # ("materiais não serão usados novamente"). `conta` traz retirado, devolvido e usado (app 2.11.6); para o app
    # que já está nos celulares, `quantidade_texto` vira "usado 4 de 16" e `devolvida_as` "12", e a linha mostra
    # "usado 4 de 16  ✓ devolvido 12" (voltando tudo, segue "16 unidades  ✓ devolvido 13:46"). Devolver o resto
    # continua possível pela busca do item (não pela lista).
    saidas_de_hoje = consulta.limit(400).all()
    return jsonify({"success": True, "data": _linhas_de_saidas(saidas_de_hoje)}), 200


@blueprint.get("/saidas/colaborador/<matricula>")
@token_required
def mobile_saidas_do_colaborador(current_user: Usuario, matricula: str):
    """Todas as saídas de um colaborador, de hoje e dos dias anteriores, da mais recente para a mais antiga (app 2.12.0).

    Pedido do usuário em 23/12/2026: "quando digitarmos o nome do colaborador vai aparecer a lista de todos os itens
    que ele retirou, de todos do dia e dos dias anteriores, com a opção de selecionar para entrar na lista de
    devolução, e assim dá uma devolução unica do colaborador". As mesmas linhas da lista de hoje (_linhas_de_saidas),
    de 60 em 60: `mais` diz se há mais antigas e `antes` é o id da última, para pedir a página seguinte com ?antes=.
    Quem tem "App só de retirada" só vê as próprias saídas. Só leitura.
    """
    if not _pode_devolver_pelo_app(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    matricula = str(matricula or "").strip()
    if not _is_admin_or_manager(current_user) and matricula != str(current_user.matricula or "").strip():
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    pessoa = db.session.get(Usuario, matricula)
    if pessoa is None:
        return jsonify({"success": False, "message": "Colaborador não encontrado."}), 404
    limite = 60
    consulta = (
        Saida.query.options(selectinload(Saida.item), selectinload(Saida.usuario))
        .filter(Saida.matricula == matricula)
    )
    antes = str(request.args.get("antes") or "").strip()
    referencia = db.session.get(Saida, int(antes)) if antes.isdigit() else None
    if referencia is not None and referencia.data_saida is not None:
        consulta = consulta.filter(
            sa_or(
                Saida.data_saida < referencia.data_saida,
                sa_and(Saida.data_saida == referencia.data_saida, Saida.id_saida < referencia.id_saida),
            )
        )
    elif referencia is not None:
        consulta = consulta.filter(Saida.id_saida < referencia.id_saida)
    saidas = consulta.order_by(Saida.data_saida.desc(), Saida.id_saida.desc()).limit(limite + 1).all()
    mais = len(saidas) > limite
    saidas = saidas[:limite]
    return jsonify({
        "success": True,
        "data": _linhas_de_saidas(saidas),
        "pessoa": {"matricula": pessoa.matricula, "nome": pessoa.nome},
        "mais": mais,
        "antes": saidas[-1].id_saida if mais and saidas else None,
    }), 200


@blueprint.get("/documentos-fiscais/config")
@mobile_login_required
def mobile_documentos_fiscais_config():
    current_user = g.mobile_user
    if not _mobile_documents_available():
        return jsonify({"success": False, "message": "Documentos Fiscais indisponível neste ambiente."}), 404
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    return jsonify({
        "success": True,
        "data": {
            "today": date.today().isoformat(),
            "categorias": category_catalog_service.list_form_choices(),
            "unidades_base": _build_mobile_document_unit_options(),
            "unidades_documentais": list(MOBILE_DOCUMENT_PACKAGING_OPTIONS),
            "fornecedores": finance_service.list_suppliers(limit=120),
            "tipos_documento": [
                {"value": "nf", "label": "Nota fiscal"},
                {"value": "cupom", "label": "Cupom não fiscal"},
                {"value": "recibo", "label": "Recibo"},
                {"value": "manual", "label": "Manual"},
            ],
            "origens_valor": [
                {"value": "compra_nf", "label": "Compra com NF"},
                {"value": "compra_cupom", "label": "Compra com cupom"},
                {"value": "valor_estimado", "label": "Valor estimado"},
                {"value": "inventario_inicial", "label": "Inventário inicial"},
            ],
            "comprovacoes": [
                {"value": "comprovado", "label": "Comprovado"},
                {"value": "parcial", "label": "Parcialmente comprovado"},
                {"value": "sem_comprovacao", "label": "Sem comprovação"},
            ],
        },
    }), 200


@blueprint.get("/chave-acesso")
@mobile_login_required
def mobile_access_key_preview():
    """Lançamento rápido de entrada pelo app (21/11/2026): a chave lida pela câmera vira número da
    NF, série, modelo e CNPJ do emitente (mesma decodificação do site, nf._decode_nfe_access_key),
    com o fornecedor achado pelo CNPJ e, se a nota já está no GALINT, as datas dela."""
    if not _mobile_documents_available():
        return jsonify({"success": False, "message": "Documentos Fiscais indisponível neste ambiente."}), 404
    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Só administradores lançam entradas."}), 403

    from . import nf as nf_views
    from ..models import DocumentoEntradaEstoque

    raw = str(request.args.get("chave") or "")
    match = re.search(r"\d{44}", re.sub(r"\s+", "", raw))
    decoded, error = nf_views._decode_nfe_access_key(match.group(0) if match else raw)
    if error or decoded is None:
        return jsonify({"success": False, "message": error or "Chave de acesso inválida."}), 400

    supplier = nf_views._find_supplier_by_cnpj(decoded.get("cnpj_emitente"))
    document = (
        DocumentoEntradaEstoque.query
        .filter(DocumentoEntradaEstoque.chave_acesso == decoded["chave_acesso"])
        .order_by(DocumentoEntradaEstoque.id_documento.desc())
        .first()
    )
    return jsonify({
        "success": True,
        "chave": decoded,
        "fornecedor": (
            {"id": supplier.id, "nome": supplier.nome_fantasia or supplier.razao_social}
            if supplier else None
        ),
        "documento": nf_views._document_model_preview(document),
    }), 200


@blueprint.get("/documentos-fiscais/itens")
@mobile_login_required
def mobile_documentos_fiscais_itens():
    current_user = g.mobile_user
    if not _mobile_documents_available():
        return jsonify({"success": False, "message": "Documentos Fiscais indisponível neste ambiente."}), 404
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    term = (request.args.get("search") or "").strip()
    limit_raw = request.args.get("limit")
    try:
        limit = max(1, min(int(limit_raw or 12), 20))
    except (TypeError, ValueError):
        limit = 12

    if len(term) < 2:
        return jsonify({"success": True, "data": []}), 200

    search_term = f"%{term}%"
    items = (
        Item.query
        .filter(
            (Item.descricao.ilike(search_term))
            | (Item.codigo_item.ilike(search_term))
            | (Item.marca.ilike(search_term))
            | (Item.categoria.ilike(search_term))
        )
        .order_by(Item.descricao.asc())
        .limit(limit)
        .all()
    )

    return jsonify({
        "success": True,
        "data": [_serialize_mobile_document_item(item) for item in items],
    }), 200


@blueprint.post("/documentos-fiscais")
@mobile_login_required
def mobile_registrar_documento_fiscal():
    current_user = g.mobile_user
    if not _mobile_documents_available():
        return jsonify({"success": False, "message": "Documentos Fiscais indisponível neste ambiente."}), 404
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403

    data = request.get_json() or {}
    warnings: list[str] = []
    item_criado_na_nf = False
    pre_registration_count = 0
    stock_process_result: dict[str, Any] | None = None
    documento = None
    document_item = None
    ledger_entry = None

    try:
        codigo = str(data.get("codigo") or "").strip()
        novo_codigo = str(data.get("novo_codigo") or "").strip()
        nova_descricao = str(data.get("nova_descricao") or "").strip()
        nova_marca = str(data.get("nova_marca") or "").strip() or None
        nova_categoria = category_catalog_service.resolve_name(
            str(data.get("nova_categoria") or "").strip(),
            fallback=DEFAULT_INVENTORY_CATEGORY_NAME,
            actor=getattr(current_user, "nome", None) or getattr(current_user, "matricula", None),
        )
        nova_unidade = normalize_base_item_unit(str(data.get("nova_unidade") or "").strip(), fallback="Unidade")
        nota = str(data.get("nota_fiscal") or "").strip()
        supplier_raw = str(data.get("finance_supplier_id") or "").strip()
        supplier_id = int(supplier_raw) if supplier_raw.isdigit() else None
        supplier_name = str(data.get("supplier_name") or data.get("finance_supplier_search") or "").strip() or None
        supplier_cnpj = str(data.get("supplier_cnpj") or "").strip() or None
        origem_valor = str(data.get("finance_origem_valor") or "compra_nf").strip() or "compra_nf"
        comprovacao_status = str(data.get("finance_comprovacao_status") or "comprovado").strip() or "comprovado"
        observacao = str(data.get("finance_observacao") or "").strip() or None
        chave_acesso = str(data.get("chave_acesso") or "").strip() or None
        data_emissao_raw = str(data.get("data_emissao") or "").strip()
        data_recebimento_raw = str(data.get("data_recebimento") or "").strip()

        quantidade = _parse_mobile_decimal(data.get("quantidade"), fallback=0.0) or 0.0
        preco_unitario = _parse_mobile_decimal(data.get("preco_unitario"), fallback=None)
        novo_conteudo_embalagem = _parse_mobile_decimal(data.get("novo_conteudo_embalagem"), fallback=None)
        nova_unidade_documental = _normalize_mobile_packaging_type(data.get("nova_unidade_documental"))
        data_emissao = _parse_mobile_date(data_emissao_raw, fallback=None)
        data_recebimento = _parse_mobile_date(data_recebimento_raw, fallback=date.today())
        tipo_documento = _resolve_mobile_document_type(
            ui_mode=data.get("doc_mode"),
            raw_document_type=data.get("finance_tipo_documento"),
            origem_valor=origem_valor,
            comprovacao_status=comprovacao_status,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            supplier_cnpj=supplier_cnpj,
            chave_acesso=chave_acesso,
            data_emissao_raw=data_emissao_raw,
        )

        if tipo_documento != "nf":
            chave_acesso = None
        supplier_inputs = finance_service.sanitize_document_supplier_inputs(
            tipo_documento=tipo_documento,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            supplier_cnpj=supplier_cnpj,
        )
        supplier_id = supplier_inputs["supplier_id"]
        supplier_name = supplier_inputs["supplier_name"]
        supplier_cnpj = supplier_inputs["supplier_cnpj"]

        movimenta_estoque = finance_service.resolve_document_movimenta_estoque(
            data_emissao=data_emissao,
            data_recebimento=data_recebimento,
        )

        nova_unidade = ensure_base_item_unit(nova_unidade, fallback="Unidade")
        if not codigo and novo_codigo:
            codigo = novo_codigo

        if quantidade <= 0:
            raise ValueError("Informe uma quantidade válida")
        if not nota:
            raise ValueError("Informe o número do documento")

        _validate_mobile_document_registration_fields(
            numero_documento=nota,
            tipo_documento=tipo_documento,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            supplier_cnpj=supplier_cnpj,
            data_emissao=data_emissao,
            data_recebimento=data_recebimento,
            comprovacao_status=comprovacao_status,
            observacao=observacao,
        )

        item_existente = inventory_service.get_item(codigo) if codigo else None
        previous_balance = None
        if item_existente:
            try:
                previous_balance = float(item_existente.get("saldo") or 0.0)
            except Exception:
                previous_balance = None
        if not item_existente:
            if not codigo:
                raise ValueError("Selecione um item existente ou informe o código do novo item")
            if not nova_descricao:
                raise ValueError("Informe a descrição para cadastrar o novo item do documento")

            create_payload = {
                "codigo": codigo,
                "descricao": nova_descricao,
                "categoria": nova_categoria,
                "unidade": nova_unidade,
                "nota_fiscal": nota or None,
                "marca": nova_marca,
                "localizacao": None,
                "quantidade": 0,
                "pre_cadastro_pendente": True,
                "pre_cadastro_origem": "nf",
                "pre_cadastro_criado_em": TimeService.now_db(),
                "pre_cadastro_finalizado_em": None,
            }
            create_payload.update(
                _build_mobile_packaging_payload(
                    base_unit=nova_unidade,
                    packaging_type=nova_unidade_documental,
                    content_per_package=novo_conteudo_embalagem,
                )
            )
            inventory_service.create_item(create_payload)
            item_criado_na_nf = True

        actor_id = getattr(current_user, "matricula", None) or getattr(current_user, "id", None)
        item = inventory_service.get_item(codigo) or {}

        document_result = finance_service.register_stock_document_entry(
            codigo_item=codigo,
            quantidade=float(quantidade),
            tipo_documento=tipo_documento,
            numero_documento=nota,
            data_emissao=data_emissao,
            data_recebimento=data_recebimento,
            chave_acesso=chave_acesso,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            supplier_cnpj=supplier_cnpj,
            entrada_id=None,
            valor_unitario=preco_unitario,
            lote=(item.get("lote") or "") if item else None,
            data_validade=None,
            observacao=observacao,
            usuario_matricula=actor_id,
            origem_valor=origem_valor,
            document_only=True,
            movimenta_estoque=movimenta_estoque,
        )
        document_item = document_result.get("document_item")
        documento = document_result.get("document")

        if documento and documento.movimenta_estoque and document_item is not None:
            item_model = document_item.item or db.session.get(Item, document_item.codigo_item)
            if item_model is not None and (item_criado_na_nf or bool(getattr(item_model, "pre_cadastro_pendente", False))):
                item_model.pre_cadastro_pendente = True
                item_model.pre_cadastro_origem = "nf"
                item_model.pre_cadastro_documento_item_id = document_item.id_documento_item
                pre_registration_count = 1
                db.session.commit()

        try:
            if document_item is not None:
                ledger_entry = finance_service.register_financial_entry(
                    codigo_item=document_item.codigo_item,
                    categoria_nome=document_item.item.categoria if document_item.item and document_item.item.categoria else "Sem categoria",
                    quantidade=float(document_item.quantidade or 0.0),
                    valor_unitario=float(document_item.valor_unitario) if document_item.valor_unitario not in (None, "") else None,
                    valor_total=float(document_item.valor_total) if document_item.valor_total not in (None, "") else None,
                    data_lancamento=documento.data_recebimento or documento.data_emissao or TimeService.now_db(),
                    fornecedor_id=documento.fornecedor_id,
                    entrada_id=document_item.entrada_id,
                    usuario_matricula=actor_id,
                    origem_valor=origem_valor,
                    tipo_documento=documento.tipo_documento,
                    numero_documento=documento.numero_documento,
                    chave_acesso=documento.chave_acesso,
                    data_emissao_documento=documento.data_emissao,
                    data_recebimento_documento=documento.data_recebimento,
                    comprovacao_status=comprovacao_status,
                    observacao=document_item.observacao or documento.observacao,
                    unidade_quantidade=document_item.unidade_quantidade,
                    quantidade_base=document_item.quantidade_base,
                    valor_unitario_base=document_item.valor_unitario_base,
                    unidade_preco=document_item.unidade_preco,
                    fator_preco_base=document_item.fator_preco_base,
                )
        except Exception as exc:
            logger.exception("Erro ao sincronizar financeiro do documento mobile")
            warnings.append(f"Documento salvo, mas o financeiro não foi sincronizado automaticamente: {str(exc)}")

        try:
            if documento is not None and documento.movimenta_estoque and document_item is not None and not pre_registration_count:
                stock_process_result = finance_service.process_stock_document_entries(
                    documento.id_documento,
                    usuario_matricula=actor_id,
                    only_pending=True,
                    item_ids=[document_item.id_documento_item],
                )
        except Exception as exc:
            logger.exception("Erro ao processar estoque do documento mobile")
            warnings.append(f"Documento salvo, mas houve erro ao integrar o estoque: {str(exc)}")

        # Última compra no item (NF, chave, datas e preço), como faz Documentos Fiscais do site. Até
        # 25/11/2026 a entrada pelo app não gravava e o cartão Financeiro ficava na NF anterior.
        try:
            from ..services.item_ultima_compra import record_item_last_purchase

            if document_item is not None and documento is not None:
                if record_item_last_purchase(db.session.get(Item, document_item.codigo_item), documento, document_item, actor=actor_id):
                    db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception("Falha ao gravar a última compra do item %s (documento mobile)", codigo)

        try:
            inventory_service.clear_runtime_cache("list_items")
            inventory_service.clear_runtime_cache("list_notas_fiscais:")
            inventory_service.clear_runtime_cache(f"get_nota_fiscal:{nota}")
            finance_service.clear_runtime_cache("get_stock_value_report:")
            finance_service.clear_runtime_cache("list_stock_documents:")
            finance_service.clear_runtime_cache(f"get_stock_document_by_number:{nota}")
        except Exception:
            pass

        current_item_snapshot = inventory_service.get_item(codigo) or {}
        try:
            from ..services.notification_router import NotificationRouterService

            current_balance = None
            try:
                current_balance = float(current_item_snapshot.get("saldo") or 0.0)
            except Exception:
                current_balance = None

            if item_criado_na_nf:
                NotificationRouterService.route_item_created(
                    codigo,
                    entrada_inicial={
                        "numero_documento": getattr(documento, "numero_documento", nota),
                        "tipo_documento": getattr(documento, "tipo_documento", tipo_documento),
                        "quantidade": float(quantidade),
                        "origem": "documento_fiscal_mobile",
                    },
                )
            elif (
                current_balance is not None
                and previous_balance is not None
                and current_balance > previous_balance
            ):
                NotificationRouterService.route_stock_entry(
                    codigo,
                    prev_balance=previous_balance,
                    quantity_delta=current_balance - previous_balance,
                    document_number=getattr(documento, "numero_documento", nota),
                    document_type=getattr(documento, "tipo_documento", tipo_documento),
                    actor_name=getattr(current_user, "nome", None),
                    actor_matricula=actor_id,
                    source_label="documento fiscal mobile",
                )
        except Exception:
            logger.exception("Falha ao rotear notificacao de entrada documental mobile para %s", codigo)

        message = "Documento fiscal registrado no mobile."
        if not documento.movimenta_estoque:
            message = "Documento registrado apenas no financeiro. O estoque não foi movimentado por opção do lançamento."
        elif pre_registration_count:
            message = "Documento registrado. O item novo ficou em pre-cadastro antes de entrar no estoque."
        elif stock_process_result and stock_process_result.get("processed"):
            processed_count = int(stock_process_result.get("processed") or 0)
            message = f"Documento registrado. {processed_count} item(ns) foram incorporados ao estoque e já estão disponíveis para liberação."

        return jsonify({
            "success": True,
            "message": message,
            "warnings": warnings,
            "data": {
                "documento_id": getattr(documento, "id_documento", None),
                "documento_item_id": getattr(document_item, "id_documento_item", None),
                "numero_documento": getattr(documento, "numero_documento", nota),
                "tipo_documento": getattr(documento, "tipo_documento", tipo_documento),
                "movimenta_estoque": bool(getattr(documento, "movimenta_estoque", movimenta_estoque)),
                "financeiro_registrado": ledger_entry is not None,
                "estoque_processado": bool(stock_process_result and stock_process_result.get("processed")),
                "pre_cadastro_pendente": bool(pre_registration_count),
                "item_criado": item_criado_na_nf,
                "item": current_item_snapshot,
            },
        }), 200
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"success": False, "message": str(exc)}), 400
    except Exception as exc:
        db.session.rollback()
        logger.exception("Erro ao registrar documento fiscal mobile")
        return jsonify({"success": False, "message": f"Erro ao registrar documento fiscal: {str(exc)}"}), 500


@blueprint.get("/app/atualizacao")
def mobile_app_update():
    """Tem versão nova do app? (atualização sozinha, 23/11/2026). Sem login: o app pergunta ao abrir."""
    from ..services import app_release_service

    current_code = request.args.get("code", default=0, type=int) or 0
    latest = app_release_service.latest_release()
    if latest is None:
        return jsonify({"success": True, "disponivel": False}), 200
    return jsonify({
        "success": True,
        "disponivel": latest["version_code"] > current_code,
        "version_name": latest["version_name"],
        "version_code": latest["version_code"],
        "tamanho": latest["tamanho"],
        "sha256": latest["sha256"],
        "notas": latest["notas"],
        "url": f"/api/mobile/app/apk/{latest['version_code']}",
    }), 200


@blueprint.get("/app/apk/<int:version_code>")
def mobile_app_apk(version_code: int):
    from ..services import app_release_service

    path = app_release_service.release_file(version_code)
    if path is None:
        return jsonify({"success": False, "message": "Versão não encontrada."}), 404
    return send_file(
        path,
        mimetype="application/vnd.android.package-archive",
        as_attachment=True,
        download_name=path.name,
        conditional=True,
    )


def _unwrap_image_url(raw_value: str) -> str:
    """Link copiado do Google/Bing Imagens no celular: às vezes vem a página da busca com a imagem
    dentro (imgurl= / mediaurl=). Devolve o endereço da imagem."""
    from urllib.parse import parse_qs, urlparse

    text = (raw_value or "").strip()
    if text.lower().startswith("data:image/"):
        return text
    try:
        query = parse_qs(urlparse(text).query)
    except ValueError:
        return text
    for key in ("imgurl", "mediaurl"):
        if query.get(key):
            return query[key][0]
    return text


@blueprint.post("/itens/<path:codigo>/foto/url")
@mobile_login_required
def mobile_item_photo_from_url(codigo: str):
    """Foto do item pelo app (23/11/2026), como em Documentos Fiscais do site: a pessoa abre a busca
    de imagens com o nome e a marca, copia o link da imagem e cola; o servidor baixa, reduz e grava.
    Só administradores, como a mesma ação no site (/itens/<codigo>/foto/url)."""
    import base64

    if not _mobile_admin_only(g.mobile_user):
        return jsonify({"success": False, "message": "Só administradores trocam a foto do item."}), 403
    item = _find_item_by_barcode(codigo)
    if item is None:
        return jsonify({"success": False, "message": "Item não encontrado."}), 404

    data = request.get_json(silent=True) or {}
    image_url = _unwrap_image_url(str(data.get("url") or ""))
    if not image_url:
        return jsonify({"success": False, "message": "Cole o link da imagem."}), 400
    try:
        if image_url.lower().startswith("data:image/"):
            # "Copiar imagem" no Chrome do celular às vezes copia a imagem em base64 (data:image/...).
            encoded = image_url.split(",", 1)[1] if "," in image_url else ""
            photo_path = ItemFotoService._process_image_bytes(base64.b64decode(encoded), item.codigo_item)
        else:
            photo_path = ItemFotoService.download_foto_from_url(image_url, item.codigo_item)
    except (ValueError, base64.binascii.Error) as exc:
        return jsonify({"success": False, "message": str(exc) or "Imagem inválida."}), 400

    previous = item.foto_path
    if previous and previous != photo_path:
        ItemFotoService.deletar_foto(previous)
    item.foto_path = photo_path
    item.ultima_edicao_em = TimeService.now_db()  # a base dos celulares recebe a foto nova
    db.session.commit()
    return jsonify({
        "success": True,
        "foto_url": operation_visual_payload_service._build_photo_url(stock_count_service.photo_static_path(item)),
    }), 200


@blueprint.get("/tema")
def mobile_theme():
    """Cores da Aparência para o app. Sem login: a abertura e a tela de entrada também usam."""
    from ..models import EmpresaConfig
    from ..services import theme_service

    config = EmpresaConfig.query.order_by(EmpresaConfig.id).first()
    response = jsonify({"success": True, "tema": theme_service.app_palette(config)})
    response.headers["Cache-Control"] = "no-store"
    return response, 200


@blueprint.get("/health")
def health_check():
    """Verifica se API está funcionando."""
    return jsonify({
        "status": "ok",
        "message": "API Mobile funcionando",
        "version": "1.0.0"
    }), 200


@blueprint.get("/usuarios")
@token_required
def listar_usuarios_mobile(current_user: Usuario):
    """Lista todos os usuários cadastrados para autocomplete (nome + matrícula)."""
    try:
        usuarios = Usuario.ativos().order_by(Usuario.nome).all()
        resultado = [
            {
                "matricula": u.matricula,
                "nome": u.nome,
                "cargo": getattr(u, "cargo", None),
                "setor": u.setor,
            }
            for u in usuarios
        ]
        return jsonify({
            "success": True,
            "data": resultado,
        }), 200
    except Exception as e:
        logger.exception("Erro ao listar usuários")
        return jsonify({
            "success": False,
            "message": f"Erro ao listar usuários: {str(e)}",
        }), 500


@blueprint.get("/estoque")
@mobile_login_required
def listar_estoque():
    """Lista todos os itens do estoque com busca opcional."""
    search = request.args.get("search", "").strip()
    
    query = Item.query
    
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (Item.descricao.ilike(search_term)) |
            (Item.codigo_item.ilike(search_term)) |
            (Item.marca.ilike(search_term)) |
            (Item.categoria.ilike(search_term))
        )
    
    # O app pede a lista inteira a cada sincronização. Item a item eram ~20 mil consultas e
    # ~28 s (o app desistia em 10 s e pedia de novo, entupindo o servidor): em lote, ~1 s.
    items = query.options(selectinload(Item.product_units)).order_by(Item.descricao).all()

    with balance_provider.prefetched_balances(items):
        payload = [_serialize_mobile_stock_item(item) for item in items]
    return jsonify(payload), 200


# --- Base do app sempre igual à do servidor (21/11/2026) -----------------------------------
# O app guarda o estoque inteiro no celular e, a cada 15 s, pergunta "o que mudou?". Sem
# mudança, a resposta custa 7 consultas de máximo/contagem (milissegundos). Com mudança, só os
# itens tocados descem. O cursor é opaco para o app: marcadores do banco em base64.
# 2 (07/12/2026): a "unidade" de cada item passou a ser a do saldo (Metro no rolo); a versão nova faz cada celular
# baixar a base inteira uma vez, senão os itens já guardados seguiriam com "Rolo"/"Unidade".
_STOCK_CURSOR_VERSION = 2
# Margem contra corridas de commit (um id menor gravado depois de um maior, um updated_at
# anterior ao último visto): reenviar alguns itens a mais não faz mal, perder um faz.
_STOCK_CURSOR_ID_OVERLAP = 5
_STOCK_CURSOR_TIME_OVERLAP = timedelta(seconds=10)


def _stock_change_markers() -> dict[str, Any]:
    def max_of(column):
        return db.session.query(sa_func.max(column)).scalar()

    def iso(value):
        return value.isoformat() if isinstance(value, datetime) else None

    return {
        "ver": _STOCK_CURSOR_VERSION,
        "n": int(db.session.query(sa_func.count(Item.codigo_item)).scalar() or 0),
        "e": int(max_of(Entrada.id_entrada) or 0),
        "s": int(max_of(Saida.id_saida) or 0),
        "v": int(max_of(InventarioEvento.id_evento) or 0),
        "m": int(max_of(StockMovement.id) or 0),
        "b": iso(max_of(StockBalance.updated_at)),
        "u": iso(max_of(Item.ultima_edicao_em)),
    }


def _encode_stock_cursor(markers: dict[str, Any]) -> str:
    import base64
    import json

    raw = json.dumps(markers, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_stock_cursor(value: str | None) -> dict[str, Any] | None:
    import base64
    import json

    text = (value or "").strip()
    if not text:
        return None
    try:
        decoded = json.loads(base64.urlsafe_b64decode(text.encode("ascii")).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(decoded, dict) or decoded.get("ver") != _STOCK_CURSOR_VERSION:
        return None
    return decoded


def _parse_cursor_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _changed_item_codes(previous: dict[str, Any], current: dict[str, Any]) -> set[str]:
    codes: set[str] = set()

    def ids_after(column, item_column, key):
        last_seen = int(previous.get(key) or 0)
        if int(current.get(key) or 0) <= last_seen:
            return
        start = max(0, last_seen - _STOCK_CURSOR_ID_OVERLAP)
        rows = db.session.query(item_column).filter(column > start, item_column.isnot(None)).distinct().all()
        codes.update(str(row[0]) for row in rows if row[0])

    def touched_after(column, item_column, key):
        last_seen = _parse_cursor_time(previous.get(key))
        now_seen = _parse_cursor_time(current.get(key))
        if now_seen is None or (last_seen is not None and now_seen <= last_seen):
            return
        query = db.session.query(item_column).filter(column.isnot(None))
        if last_seen is not None:
            query = query.filter(column > last_seen - _STOCK_CURSOR_TIME_OVERLAP)
        rows = query.filter(item_column.isnot(None)).distinct().all()
        codes.update(str(row[0]) for row in rows if row[0])

    ids_after(Entrada.id_entrada, Entrada.codigo_item, "e")
    ids_after(Saida.id_saida, Saida.codigo_item, "s")
    ids_after(InventarioEvento.id_evento, InventarioEvento.codigo_item, "v")
    ids_after(StockMovement.id, StockMovement.product_id, "m")
    touched_after(StockBalance.updated_at, StockBalance.product_id, "b")
    touched_after(Item.ultima_edicao_em, Item.codigo_item, "u")
    return codes


@blueprint.get("/estoque/mudancas")
@mobile_login_required
def estoque_mudancas():
    """O que mudou no estoque desde o cursor do app (sem cursor ou com itens novos/apagados: tudo)."""
    current = _stock_change_markers()
    cursor_in = request.args.get("cursor")
    previous = _decode_stock_cursor(cursor_in)
    cursor_out = _encode_stock_cursor(current)

    if previous is None or int(previous.get("n") or -1) != current["n"]:
        items = Item.query.options(selectinload(Item.product_units)).order_by(Item.descricao).all()
        full = True
    else:
        codes = _changed_item_codes(previous, current)
        if not codes:
            return jsonify({"success": True, "full": False, "cursor": cursor_out, "items": [], "total_itens": current["n"]}), 200
        items = Item.query.options(selectinload(Item.product_units)).filter(Item.codigo_item.in_(codes)).all()
        full = False

    with balance_provider.prefetched_balances(items):
        payload = [_serialize_mobile_stock_item(item) for item in items]
    return jsonify({
        "success": True,
        "full": full,
        "cursor": cursor_out,
        "items": payload,
        "total_itens": current["n"],
    }), 200


@blueprint.get("/estoque/resumo")
@mobile_login_required
def resumo_estoque_mobile():
    """Retorna totais do estoque para KPI mobile."""
    try:
        total_itens = Item.query.count()
        total_quantidade = inventory_service.total_quantity()
        categorias_raw = db.session.query(Item.categoria).distinct().all()
        categorias = { (c[0] or "Sem categoria") for c in categorias_raw }
        total_categorias = len(categorias)

        return jsonify({
            "success": True,
            "data": {
                "total_itens": int(total_itens),
                "total_quantidade": int(total_quantidade),
                "total_categorias": int(total_categorias),
            }
        }), 200
    except Exception:
        logger.exception("Erro ao obter resumo do estoque mobile")
        return jsonify({"success": False, "message": "Erro ao obter resumo do estoque"}), 500


@blueprint.get("/estoque/barcode/<codigo>")
@mobile_login_required
def buscar_por_barcode(codigo: str):
    """Busca item por código de barras."""
    item = _find_item_by_barcode(codigo)
    
    if not item:
        return jsonify({"message": "Item não encontrado"}), 404

    return jsonify(_serialize_mobile_stock_item(item)), 200


@blueprint.post("/estoque")
@mobile_login_required
def criar_item_estoque():
    """Cria novo item no estoque."""
    return jsonify({
        "error": "Cadastro de itens foi removido do app mobile. Utilize a tela web de Documentos Fiscais para entrada de estoque.",
        "feature": "mobile_item_maintenance_disabled",
    }), 410


@blueprint.put("/estoque/<codigo>")
@blueprint.post("/estoque/<codigo>")
@mobile_login_required
def atualizar_item_estoque(codigo: str):
    """Atualiza dados de um item do estoque (edição via app).

    Permitido apenas para Administrador ou Gerente.
    Campos aceitos: descricao, categoria, marca, unidade, localizacao, nota_fiscal, foto.
    """
    return jsonify({
        "error": "Edição de itens foi removida do app mobile. Utilize a interface web administrativa.",
        "feature": "mobile_item_maintenance_disabled",
    }), 410


@blueprint.put("/estoque/<codigo>/saldo")
@blueprint.post("/estoque/<codigo>/saldo")
@mobile_login_required
def atualizar_saldo_item_estoque(codigo: str):
    """Atualiza o saldo do item (ajuste) via app.

    Permitido apenas para Administrador ou Gerente.
    Espera JSON: {"saldo": <int>}.
    """
    return jsonify({
        "error": "Ajuste de saldo foi removido do app mobile. Utilize Documentos Fiscais para entradas e os fluxos operacionais para saídas/devoluções.",
        "feature": "mobile_item_maintenance_disabled",
    }), 410


@blueprint.delete("/estoque/<codigo>")
@blueprint.post("/estoque/<codigo>/delete")
@mobile_login_required
def excluir_item_estoque(codigo: str):
    """Exclui um item do estoque via app.

    Permitido apenas para Administrador ou Gerente.
    Bloqueia exclusão se houver movimentações (Entrada/Saída) ou eventos de inventário.
    """
    return jsonify({
        "error": "Exclusão de itens foi removida do app mobile. Utilize a interface web administrativa.",
        "feature": "mobile_item_maintenance_disabled",
    }), 410


@blueprint.get("/reports/history")
@mobile_login_required
def mobile_reports_history():
    """Lista todos os relatórios PDF disponíveis para download.
    
    Query params:
        - date_from: data início (YYYY-MM-DD)
        - date_to: data fim (YYYY-MM-DD)
        - type: tipo de relatório (saidas, estoque, mensal, all)
        - format: formato (pdf, all)
    """
    current_user = g.mobile_user
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    
    from pathlib import Path
    from datetime import datetime
    
    reports_dir = Path(current_app.instance_path) / "reports"
    
    if not reports_dir.exists():
        return jsonify({"success": True, "reports": [], "count": 0}), 200
    
    # Obter filtros
    filters = {
        "date_from": request.args.get("date_from"),
        "date_to": request.args.get("date_to"),
        "type": request.args.get("type", "all"),
        "format": "pdf",
    }
    
    reports = []
    
    # Listar arquivos
    for item in reports_dir.iterdir():
        if item.is_file() and item.suffix.lower() == ".pdf":
            # Extrair informações do nome do arquivo
            filename = item.name
            parts = filename.split("_")
            
            info = {
                "filename": filename,
                "type": "unknown",
                "scope": "all",
                "format": item.suffix[1:].upper(),
                "size_mb": round(item.stat().st_size / (1024 * 1024), 2),
            }
            
            # Identificar tipo
            if filename.startswith("saidas_dia"):
                info["type"] = "saidas"
                if len(parts) >= 4 and parts[2] in ["all", "materials", "tools"]:
                    info["scope"] = parts[2]
                    timestamp_part = parts[3].split(".")[0]
                elif len(parts) >= 3:
                    timestamp_part = parts[2].split(".")[0]
                else:
                    timestamp_part = None
                    
                if timestamp_part:
                    try:
                        dt = datetime.strptime(timestamp_part, "%Y%m%d_%H%M%S")
                        info["date"] = dt.isoformat()
                        info["date_formatted"] = dt.strftime("%d/%m/%Y %H:%M")
                    except ValueError:
                        info["date"] = datetime.fromtimestamp(item.stat().st_mtime).isoformat()
                        info["date_formatted"] = datetime.fromtimestamp(item.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
            
            elif filename.startswith("estoque_baixo"):
                info["type"] = "estoque"
                if len(parts) >= 3:
                    timestamp_part = parts[2].split(".")[0]
                    try:
                        dt = datetime.strptime(timestamp_part, "%Y%m%d_%H%M%S")
                        info["date"] = dt.isoformat()
                        info["date_formatted"] = dt.strftime("%d/%m/%Y %H:%M")
                    except ValueError:
                        info["date"] = datetime.fromtimestamp(item.stat().st_mtime).isoformat()
                        info["date_formatted"] = datetime.fromtimestamp(item.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
            
            elif filename.startswith("monthly"):
                info["type"] = "mensal"
                if len(parts) >= 5:
                    info["scope"] = parts[1]
                    try:
                        year = int(parts[2])
                        month = int(parts[3])
                        info["month"] = f"{month:02d}/{year}"
                    except (ValueError, IndexError):
                        pass
                    
                    timestamp_part = parts[4].split(".")[0]
                    try:
                        dt = datetime.strptime(timestamp_part, "%Y%m%d_%H%M%S")
                        info["date"] = dt.isoformat()
                        info["date_formatted"] = dt.strftime("%d/%m/%Y %H:%M")
                    except ValueError:
                        info["date"] = datetime.fromtimestamp(item.stat().st_mtime).isoformat()
                        info["date_formatted"] = datetime.fromtimestamp(item.stat().st_mtime).strftime("%d/%m/%Y %H:%M")

            elif filename.startswith("relatorio_consumo"):
                info["type"] = "consumo"
                if len(parts) >= 5:
                    info["scope"] = parts[2]
                    info["scope_value"] = parts[3]
                    timestamp_part = parts[4].split(".")[0]
                    try:
                        dt = datetime.strptime(timestamp_part, "%Y%m%d_%H%M%S")
                        info["date"] = dt.isoformat()
                        info["date_formatted"] = dt.strftime("%d/%m/%Y %H:%M")
                    except ValueError:
                        info["date"] = datetime.fromtimestamp(item.stat().st_mtime).isoformat()
                        info["date_formatted"] = datetime.fromtimestamp(item.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
            
            # Se não conseguiu extrair data, usar data de modificação
            if "date" not in info:
                dt = datetime.fromtimestamp(item.stat().st_mtime)
                info["date"] = dt.isoformat()
                info["date_formatted"] = dt.strftime("%d/%m/%Y %H:%M")
            
            # Aplicar filtros
            if filters["type"] != "all" and info["type"] != filters["type"]:
                continue
            
            if filters["format"] != "all" and info["format"].lower() != filters["format"].lower():
                continue
            
            if filters["date_from"]:
                try:
                    date_from = datetime.fromisoformat(filters["date_from"])
                    report_date = datetime.fromisoformat(info["date"])
                    if report_date < date_from:
                        continue
                except ValueError:
                    pass
            
            if filters["date_to"]:
                try:
                    date_to = datetime.fromisoformat(filters["date_to"])
                    date_to = date_to.replace(hour=23, minute=59, second=59)
                    report_date = datetime.fromisoformat(info["date"])
                    if report_date > date_to:
                        continue
                except ValueError:
                    pass
            
            reports.append(info)
    
    # Ordenar por data (mais recente primeiro)
    reports.sort(key=lambda x: x.get("date", ""), reverse=True)
    
    return jsonify({
        "success": True,
        "reports": reports,
        "count": len(reports),
    }), 200


@blueprint.get("/reports/download/<path:filename>")
@mobile_login_required
def mobile_reports_download(filename: str):
    """Baixa um relatório específico pelo nome do arquivo.
    
    Args:
        filename: Nome do arquivo (validado para evitar path traversal)
    """
    current_user = g.mobile_user
    if not _mobile_admin_only(current_user):
        return jsonify({"success": False, "message": "Acesso negado"}), 403
    
    # Validar nome do arquivo para evitar path traversal
    if ".." in filename or "/" in filename or "\\" in filename:
        return jsonify({"success": False, "message": "Nome de arquivo inválido"}), 400
    
    reports_dir = Path(current_app.instance_path) / "reports"
    file_path = reports_dir / filename
    
    if not file_path.exists() or not file_path.is_file():
        return jsonify({"success": False, "message": "Relatório não encontrado"}), 404
    
    ext = file_path.suffix.lower()
    if ext != ".pdf":
        return jsonify({"success": False, "message": "Somente relatórios PDF estão disponíveis"}), 404
    
    return send_file(
        file_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


# ---------- Ler NF pelo app (2.9.0, 02/12/2026) ----------
# Pedido do usuário: "que a conferência do apk possa ler, identificar e cadastrar NF via chave de acesso ... pegar o pdf
# no android e enviar para LER NF e o LER NF já rode e confira e retorne os itens contidos na NF e pelo APK mesmo após o
# cadastro dos itens ... em pré-cadastrados colocar a foto. pois no celular não consigo colocar o link da imagem".
# Quem usa: administrador ou "Pode alterar o estoque" (resposta dele). O motor é o do Ler NF do site; ver
# services/nf_mobile.py.
def _nf_negado(user):
    from ..services.nf_mobile import pode_ler_nf

    if pode_ler_nf(user):
        return None
    return jsonify({"success": False, "message": "Só administrador ou quem pode alterar o estoque."}), 403


def _nf_leitura_do_app(reading_id: int):
    from ..models import NFLeitura

    reading = db.session.get(NFLeitura, reading_id)
    if reading is None or reading.status == "descartada":
        return None
    return reading


@blueprint.post("/nf/chave")
@token_required
def mobile_nf_chave(current_user: Usuario):
    """Chave lida na conferência (código de barras do DANFE ou QR da NFC-e): quem emitiu, número e se já consta."""
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from ..services import nf_mobile

    try:
        dados = nf_mobile.identificar_chave((request.get_json(silent=True) or {}).get("chave"))
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro)}), 400
    return jsonify({"success": True, "data": dados}), 200


@blueprint.post("/nf/ler")
@token_required
def mobile_nf_ler(current_user: Usuario):
    """PDF ou foto da NF (escolhido no celular, digitalizado ou compartilhado para o GALINT) entra no Ler NF."""
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from ..services import nf_leitura_service

    arquivo = request.files.get("arquivo")
    if arquivo is None or not getattr(arquivo, "filename", ""):
        return jsonify({"success": False, "message": "Falta o PDF ou a foto da NF."}), 400
    repetidos: list[str] = []
    try:
        criadas = nf_leitura_service.enviar_arquivos([arquivo], usuario=current_user.matricula, repetidos=repetidos)
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro)}), 400
    return jsonify({"success": True, "data": {"leituras": [reading.id for reading in criadas], "avisos": repetidos}}), 200


@blueprint.get("/nf/leituras/<int:reading_id>")
@token_required
def mobile_nf_leitura(current_user: Usuario, reading_id: int):
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from ..services import nf_mobile

    reading = _nf_leitura_do_app(reading_id)
    if reading is None:
        return jsonify({"success": False, "message": "Leitura não encontrada."}), 404
    return jsonify({"success": True, "data": nf_mobile.leitura_para_o_app(reading)}), 200


@blueprint.post("/nf/leituras/<int:reading_id>/lancar")
@token_required
def mobile_nf_lancar(current_user: Usuario, reading_id: int):
    """Itens conferidos no app: os novos vão para o pré-cadastro, os do GALINT entram no estoque (como no site)."""
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from ..services import nf_mobile

    reading = _nf_leitura_do_app(reading_id)
    if reading is None:
        return jsonify({"success": False, "message": "Leitura não encontrada."}), 404
    try:
        feito = nf_mobile.lancar_pelo_app(reading, request.get_json(silent=True) or {},
                                          usuario=current_user.matricula, usuario_nome=current_user.nome)
    except ValueError as erro:
        db.session.rollback()
        return jsonify({"success": False, "message": str(erro)}), 400
    return jsonify({"success": True, "data": feito}), 200


@blueprint.post("/nf/leituras/<int:reading_id>/descartar")
@token_required
def mobile_nf_descartar(current_user: Usuario, reading_id: int):
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from ..services import nf_leitura_service

    reading = _nf_leitura_do_app(reading_id)
    if reading is None:
        return jsonify({"success": True}), 200
    try:
        nf_leitura_service.descartar(reading)
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro)}), 400
    return jsonify({"success": True}), 200


# ---------- Uploads NFs pelo app (09/12/2026) ----------
# Pedido do usuário: "coloca o upload NFs no apk!". A mesma fila e o mesmo envio da página Uploads NFs do site
# (views/nf_leitura.py): só PDF, um por pedido (o app mostra a tartaruga subindo cada um). Quem pode: administrador,
# "Pode alterar o estoque" ou "Pode enviar NF"; conferir continua com quem lê NF (Ler NF do app).
def _pode_enviar_nf_no_app(user) -> bool:
    from ..services.nf_mobile import pode_enviar_nf

    return pode_enviar_nf(user)


@blueprint.get("/nf/uploads")
@token_required
def mobile_nf_uploads(current_user: Usuario):
    from ..services import nf_mobile

    if not nf_mobile.pode_enviar_nf(current_user):
        return jsonify({"success": False, "message": "Sem permissão para enviar NF."}), 403
    itens = nf_mobile.uploads_para_o_app()
    return jsonify({
        "success": True,
        "data": {
            "itens": itens,
            "pode_conferir": nf_mobile.pode_ler_nf(current_user),
            "pendentes": sum(1 for item in itens if item["status"] != "arquivada"),
        },
    }), 200


@blueprint.post("/nf/uploads")
@token_required
def mobile_nf_upload(current_user: Usuario):
    from pathlib import Path

    from ..services import nf_leitura_service, nf_mobile, nf_ocr

    if not nf_mobile.pode_enviar_nf(current_user):
        return jsonify({"success": False, "message": "Sem permissão para enviar NF."}), 403
    arquivo = request.files.get("arquivo")
    nome = str(getattr(arquivo, "filename", "") or "").strip()
    if arquivo is None or not nome:
        return jsonify({"success": False, "message": "Escolha o PDF da NF."}), 400
    if Path(nome).suffix.lower() not in nf_ocr.PDF_SUFFIXES or arquivo.stream.read(5) != b"%PDF-":
        return jsonify({"success": False, "message": "Só PDF."}), 400
    arquivo.stream.seek(0)
    repetidos: list[str] = []
    try:
        criadas = nf_leitura_service.enviar_arquivos([arquivo], usuario=current_user.matricula, repetidos=repetidos)
    except ValueError as erro:
        return jsonify({"success": False, "repetida": bool(repetidos), "message": str(erro)}), (409 if repetidos else 400)
    return jsonify({"success": True, "data": {"leituras": [reading.id for reading in criadas], "avisos": repetidos}}), 200


# ---------- Foto de item que não abriu no app (09/12/2026) ----------
# Pedido do usuário: "o apk está com um problema, as fotos dos itens não estão aparecendo, e esses itens tem imagem".
# No servidor as fotos chegam inteiras (rede e domínio, conferido em 09/12); a causa no celular não ficou provada. O app
# 2.9.9 (components/FotoItem.js) tenta de novo sem cache e pelo outro endereço, e o que nem assim abriu vem para cá com o
# motivo do Android: fica em instance/fotos_app_falhas.jsonl (uma linha por falha, o arquivo gira em 512 KB).
FOTOS_FALHAS_ARQUIVO = "fotos_app_falhas.jsonl"
FOTOS_FALHAS_LIMITE = 512 * 1024


@blueprint.post("/foto-falhou")
@token_required
def mobile_foto_falhou(current_user: Usuario):
    import json as _json
    from pathlib import Path

    dados = request.get_json(silent=True) or {}
    linha = {
        "quando": TimeService.now_local().strftime("%d/%m/%Y %H:%M:%S"),
        "matricula": current_user.matricula,
        "url": str(dados.get("url") or "")[:500],
        "erro": str(dados.get("erro") or "")[:300],
        "tentativas": dados.get("tentativas") if isinstance(dados.get("tentativas"), int) else None,
        "base": str(dados.get("base") or "")[:200],
        "ip": request.headers.get("CF-Connecting-IP") or request.remote_addr,
    }
    if not linha["url"]:
        return jsonify({"success": False, "message": "Sem endereço."}), 400
    arquivo = Path(current_app.instance_path) / FOTOS_FALHAS_ARQUIVO
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if arquivo.exists() and arquivo.stat().st_size > FOTOS_FALHAS_LIMITE:
            arquivo.replace(arquivo.with_suffix(".jsonl.1"))
        with arquivo.open("a", encoding="utf-8") as saida:
            saida.write(_json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        current_app.logger.warning("foto do app falhou (sem gravar): %s", linha)
    return jsonify({"success": True}), 200


@blueprint.get("/pre-cadastrados")
@token_required
def mobile_pre_cadastrados(current_user: Usuario):
    """Itens no pré-cadastro, por NF, com a foto (o app tira ou escolhe a foto de cada um). ?codigos=a,b filtra."""
    negado = _nf_negado(current_user)
    if negado:
        return negado
    from .inventory import _build_all_pre_registered_documents_payload

    filtro = {parte.strip() for parte in str(request.args.get("codigos") or "").split(",") if parte.strip()}
    documentos = []
    for documento in _build_all_pre_registered_documents_payload():
        itens = [item for item in documento.get("items") or [] if not filtro or item.get("codigo") in filtro]
        if itens:
            documentos.append((documento, itens))
    codigos = [item["codigo"] for _documento, itens in documentos for item in itens]
    modelos = {item.codigo_item: item for item in Item.query.filter(Item.codigo_item.in_(codigos)).all()} if codigos else {}
    saida = []
    for documento, itens in documentos:
        linhas = []
        for item in itens:
            modelo = modelos.get(item["codigo"])
            foto_path = stock_count_service.photo_static_path(modelo) if modelo is not None else None
            linhas.append({
                "codigo": item["codigo"],
                "descricao": item.get("descricao") or item["codigo"],
                "quantidade": item.get("quantidade_documento_display") or "",
                "foto_url": operation_visual_payload_service._build_photo_url(foto_path) if foto_path else None,
            })
        saida.append({
            "numero": documento.get("numero_documento"),
            "tipo": documento.get("tipo_documento_label") or "",
            "fornecedor": documento.get("fornecedor_nome") or "",
            "data": documento.get("data_recebimento") or documento.get("data_emissao"),
            "itens": linhas,
        })
    return jsonify({"success": True, "data": saida}), 200


@blueprint.post("/itens/<path:codigo>/foto")
@token_required
def mobile_item_foto(current_user: Usuario, codigo: str):
    """Foto do item tirada ou escolhida no celular (pré-cadastrados, 2.9.0): "no celular não consigo colocar o link
    da imagem do item". Mesma gravação da foto por link (reduz e grava em static/uploads)."""
    negado = _nf_negado(current_user)
    if negado:
        return negado
    item = _find_item_by_barcode(codigo)
    if item is None:
        return jsonify({"success": False, "message": "Item não encontrado."}), 404
    foto = request.files.get("foto")
    dados = foto.read() if foto is not None else b""
    if not dados:
        return jsonify({"success": False, "message": "Falta a foto."}), 400
    if len(dados) > 20 * 1024 * 1024:
        return jsonify({"success": False, "message": "Foto maior que 20 MB."}), 400
    try:
        photo_path = ItemFotoService._process_image_bytes(dados, item.codigo_item)
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro) or "Imagem inválida."}), 400
    previous = item.foto_path
    if previous and previous != photo_path:
        ItemFotoService.deletar_foto(previous)
    item.foto_path = photo_path
    item.ultima_edicao_em = TimeService.now_db()  # a base dos celulares recebe a foto nova
    db.session.commit()
    return jsonify({
        "success": True,
        "foto_url": operation_visual_payload_service._build_photo_url(stock_count_service.photo_static_path(item)),
    }), 200


# ---------- Os números da foto quando o código de barras não sai (17/12/2026) ----------
# Pedido do usuário, com o print do app: "Nenhum código lido" numa NF com o código de barras cortado e a chave
# de acesso legível logo abaixo — "se estivesse ligado e reconhecido os números e feito a pesquisa para
# identificar por OCR não teríamos tantos problemas". O Tesseract já está no servidor (Ler NF); o app manda a
# foto e recebe a chave da NF e/ou o código do item.
@blueprint.post("/codigo/foto")
@token_required
def mobile_codigo_por_foto(current_user: Usuario):
    from ..services import codigo_por_foto, nf_ocr

    foto = request.files.get("foto")
    dados = foto.read() if foto is not None else b""
    if not dados:
        return jsonify({"success": False, "message": "FALTA A FOTO."}), 400
    # "chave" na tela de Entrada de NF, "codigo" na tela de estoque: assim a leitura para no que interessa e a
    # resposta não demora à toa no celular.
    alvo = (request.form.get("alvo") or "tudo").strip().lower()
    if alvo not in {"chave", "codigo", "tudo"}:
        alvo = "tudo"
    try:
        lido = codigo_por_foto.ler_codigos(dados, alvo=alvo)
    except nf_ocr.OcrUnavailableError as erro:
        return jsonify({"success": False, "message": str(erro)}), 503
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro)}), 400
    except Exception:
        current_app.logger.exception("falha ao ler os números da foto")
        return jsonify({"success": False, "message": "NÃO FOI POSSÍVEL LER A FOTO."}), 500

    chave = lido.get("chave")
    codigos = lido.get("codigos") or []
    # O código do item só serve se existir no estoque: a foto de uma NF tem vários números com cara de EAN.
    encontrado = None
    for codigo in codigos:
        item = _find_item_by_barcode(codigo)
        if item is not None:
            encontrado = {"codigo": item.codigo_item, "descricao": item.descricao}
            break
    if not chave and encontrado is None:
        return jsonify({
            "success": False,
            "message": "NÃO DEU PARA LER OS NÚMEROS. APROXIME E SEGURE FIRME." if not codigos
            else "OS NÚMEROS LIDOS NÃO SÃO DE NENHUM ITEM NEM DE NF.",
        }), 404
    return jsonify({
        "success": True,
        "data": {"chave": chave, "codigo": (encontrado or {}).get("codigo"),
                 "descricao": (encontrado or {}).get("descricao"), "candidatos": codigos[:5]},
    }), 200


# ---------- Cartão em imagem para o WhatsApp (app 2.9.1, 02/12/2026) ----------
# Pedido do usuário: "gerar uma imagem, tipo png ou jpeg e compartilhar ela para o whatsapp ... e não texto"; até 4
# itens com foto, acima disso só a lista. O desenho é services/cartao_movimento.py (o mesmo do site e dos Avisos).
@blueprint.post("/cartao")
@token_required
def mobile_cartao(current_user: Usuario):
    from ..services import cartao_movimento

    try:
        nome = cartao_movimento.guardar(request.get_json(silent=True) or {})
    except ValueError as erro:
        return jsonify({"success": False, "message": str(erro)}), 400
    # O módulo nativo baixa a imagem sem o token: o nome (32 hex aleatórios) é a senha, e o arquivo some em 2 dias.
    return jsonify({"success": True, "url": f"/api/mobile/cartao/{nome}.png"}), 200


@blueprint.get("/cartao/<nome>.png")
def mobile_cartao_imagem(nome: str):
    from ..services import cartao_movimento

    arquivo = cartao_movimento.caminho(nome)
    if arquivo is None:
        return jsonify({"success": False, "message": "Cartão não encontrado."}), 404
    return send_file(arquivo, mimetype="image/png", max_age=3600)


# ---------- Retirada assistida (22/12/2026, services/retirada_assistida.py) ----------
# O app grava a lista da Retirada a cada mudança e pergunta a cada 1,5 s se o site mexeu nela; o site usa as rotas
# irmãs em /assistida (views/retirada_assistida.py). Respostas sem cache: a versão muda a cada segundo.


def _assistida_resposta(dados: dict[str, Any], status: int = 200):
    resposta = jsonify(dados)
    resposta.status_code = status
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


@blueprint.get("/assistida")
@token_required
def assistida_estado(current_user: Usuario):
    from ..services import retirada_assistida

    desde_raw = request.args.get("desde")
    desde = int(desde_raw) if desde_raw and desde_raw.isdigit() else None
    return _assistida_resposta(retirada_assistida.ler(current_user.matricula, desde))


@blueprint.post("/assistida")
@token_required
def assistida_gravar(current_user: Usuario):
    from ..services import retirada_assistida

    corpo = request.get_json(silent=True) or {}
    try:
        dados = retirada_assistida.gravar(current_user.matricula, origem="app", autor=corpo.get("autor"),
                                          estado=corpo.get("estado"), base=corpo.get("base"), motivo=corpo.get("motivo"))
    except retirada_assistida.Recusada as erro:
        return _assistida_resposta({"success": False, "message": erro.mensagem, "registro": erro.registro}, erro.status)
    return _assistida_resposta(dados)


@blueprint.post("/assistida/travar")
@token_required
def assistida_travar(current_user: Usuario):
    from ..services import retirada_assistida

    corpo = request.get_json(silent=True) or {}
    try:
        dados = retirada_assistida.travar(current_user.matricula, origem="app", autor=corpo.get("autor"))
    except retirada_assistida.Recusada as erro:
        return _assistida_resposta({"success": False, "message": erro.mensagem, "registro": erro.registro}, erro.status)
    return _assistida_resposta(dados)


@blueprint.post("/assistida/soltar")
@token_required
def assistida_soltar(current_user: Usuario):
    from ..services import retirada_assistida

    corpo = request.get_json(silent=True) or {}
    return _assistida_resposta(retirada_assistida.soltar(current_user.matricula, autor=corpo.get("autor")))
