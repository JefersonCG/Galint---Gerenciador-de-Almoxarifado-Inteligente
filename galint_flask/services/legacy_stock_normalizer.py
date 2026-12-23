from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any
import unicodedata

from ..models import Entrada, InventarioEvento, Item, Saida

_PAIR_RE = re.compile(r"de\s+([0-9]+(?:\.[0-9]+)?)\s+para\s+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_PACKAGING_UNIT_CODES = {"lata", "balde", "bombona", "caixa", "pacote", "fardo", "rolo", "saco", "litro"}
_TOOLKIT_PIECES_RE = re.compile(r"\b[0-9]+(?:\.[0-9]+)?\s*pecas?\b", re.IGNORECASE)
_UNIT_HINT_RE = re.compile(
    r"UNIDADE\s*=\s*([A-ZÇÃÕÁÉÍÓÚ_ ]+)|\b(LITRO|LITROS|KG|KILO|QUILO|METRO|METROS|UNIDADE|UNIDADES|PAR|PARES)\b",
    re.IGNORECASE,
)
_TEXT_MEASURE_RE = re.compile(
    r"\b([0-9]+(?:[.,][0-9]+)?)\s*(ml|mililitro|mililitros|l|lt|lts|litro|litros|g|gr|grama|gramas|kg|quilo|quilos|kilo|kilos|m|mt|mts|metro|metros)\b",
    re.IGNORECASE,
)
_ROLL_DIMENSION_HEAD_RE = re.compile(
    r"\b([0-9]+(?:[.,][0-9]+)?)\s*[x×]\s*[0-9]+(?:[.,][0-9]+)?\s*mm\b",
    re.IGNORECASE,
)
_ROLL_DIMENSION_TAIL_RE = re.compile(
    r"[x×]\s*([0-9]+(?:[.,][0-9]+)?)\s*(m|mt|mts|metro|metros)\b",
    re.IGNORECASE,
)
_MOVEMENT_KIND_ORDER = {"entrada": 0, "saida": 1, "evento": 2}
_TOLERANCE = 1e-6

# Saída em embalagem lida como unidade base (08/12/2026). Pedido do usuário, com os prints da FITA ISOLANTE SCOTCH 20M:
# "o apk diz que temos 31 rolos + 16 metros mais nas nf diz diferente e as saídas diz outra coisa... verifica
# detalhadamente... para não mais ocorrer!" (a fita estava zerada na prateleira).
# Erro: a linha de `saidas` guarda só o número digitado (1 = 1 rolo), sem a unidade. Item com unidades configuradas
# (product_units) não passa por uses_packaging_legacy_normalization, então o saldo antigo lia "1" como 1 metro, enquanto
# o motor tirava 20 m. Desde 21/08 saíram 323 m da fita e a tela baixou 19 m. Afetava os itens que ainda leem o saldo
# antigo (stock_balances.read_model_ready = False).
# Agora o espelhamento no razão marca o movimento com a tabela da linha antiga (LINHA_ANTIGA) e o saldo antigo usa a
# quantidade convertida pelo motor para essa linha. Só vale para o que foi gravado com a marca: o passado não muda
# (os ajustes antigos foram lançados como diferença sobre o saldo da época; mexer neles dobraria correções).
LINHA_ANTIGA = "linha_antiga"
_MARCA_LINHA_ANTIGA_DESDE = datetime(2026, 12, 7)
_FRACIONADA_RE = re.compile(r"FRACIONAD", re.IGNORECASE)


def quantidades_convertidas_pelo_motor(product_ids: list[str]) -> dict[str, dict[tuple[str, int], float]]:
    """{produto: {("saidas"|"entradas", id da linha): quantidade na unidade base}} dos movimentos marcados."""
    from ..extensions import db
    from ..models import StockMovement

    ids = sorted({str(pid or "").strip() for pid in product_ids if str(pid or "").strip()})
    if not ids:
        return {}
    resultado: dict[str, dict[tuple[str, int], float]] = {}
    for inicio in range(0, len(ids), 500):
        linhas = (
            db.session.query(
                StockMovement.product_id,
                StockMovement.reference_id,
                StockMovement.quantity_base,
                StockMovement.metadata_json,
            )
            .filter(
                StockMovement.product_id.in_(ids[inicio:inicio + 500]),
                StockMovement.created_at >= _MARCA_LINHA_ANTIGA_DESDE,
                StockMovement.movement_type.in_(("saida", "entrada", "devolucao")),
            )
            .order_by(StockMovement.id.asc())
            .all()
        )
        for product_id, reference_id, quantity_base, metadata in linhas:
            tabela = (metadata or {}).get(LINHA_ANTIGA) if isinstance(metadata, dict) else None
            referencia = str(reference_id or "").strip()
            if tabela not in {"saidas", "entradas"} or not referencia.isdigit():
                continue
            resultado.setdefault(product_id, {}).setdefault((tabela, int(referencia)), abs(float(quantity_base or 0.0)))
    return resultado


def quantidades_base_das_saidas(saidas: list[Saida]) -> dict[int, float]:
    """{id_saida: quantidade na unidade base} — a conta de valor e de devolução de cada saída (22/12/2026).

    A linha de `saidas` guarda só o número digitado (1 ROLO = "1"); o motor grava a quantidade convertida e, desde
    07/12/2026, marca o movimento com a linha de origem (quantidades_convertidas_pelo_motor). Com a marca, vale a do
    motor; sem ela, o número da linha (como era). Pedido do usuário ao ver a devolução da ARRUELA 1/4 do SAMUEL com
    "5904" e saber que a conta errada também passava pelos valores: "esses calculos tem que ser corrigidos. em todo o
    sistema". Conferido no banco (só leitura): das 407 saídas marcadas até 22/12, 2 diferem do número digitado — a FITA
    ISOLANTE de 1 ROLO (20 M) e a CAIXA DE CABO DE REDE de 1 ROLO (305 M), que entravam 20 e 305 vezes menores no
    valor do dia, no extrato do colaborador e no relatório por escopo.
    """
    lista = [saida for saida in saidas if saida is not None]
    if not lista:
        return {}
    try:
        do_motor = quantidades_convertidas_pelo_motor([str(saida.codigo_item or "") for saida in lista])
    except Exception:  # noqa: BLE001 - sem o motor, o número da linha
        do_motor = {}
    resultado: dict[int, float] = {}
    for saida in lista:
        ident = int(saida.id_saida or 0)
        valor = do_motor.get(str(saida.codigo_item or "").strip(), {}).get(("saidas", ident))
        if valor is None:
            try:
                valor = abs(float(saida.quantidade or 0.0))
            except (TypeError, ValueError):
                valor = 0.0
        resultado[ident] = float(valor)
    return resultado


def _observacao_em_unidade_base(exit_row: Saida) -> bool:
    """Saída fracionada ou com a unidade base escrita na observação ("RETIRADA FRACIONADA: 2 M")."""
    observacao = (getattr(exit_row, "observacao", None) or "").strip()
    if not observacao:
        return False
    if _FRACIONADA_RE.search(observacao):
        return True
    hint_match = _UNIT_HINT_RE.search(observacao)
    if not hint_match:
        return False
    hint = (hint_match.group(1) or hint_match.group(2) or "").strip().lower()
    return any(token in hint for token in ("litro", "litr", "quilo", "kilo", "kg", "metro", "unidade", "par"))
_TOOLKIT_KEYWORDS = ("jogo", "kit", "conjunto")
_SINGLE_PIECE_PACKAGED_KEYWORDS = ("lampada", "luminaria", "painel", "refletor", "iluminacao")
_LIQUID_KEYWORDS = (
    "tinta",
    "resina",
    "verniz",
    "solvente",
    "thinner",
    "selador",
    "impermeabilizante",
    "esmalte",
    "alcool",
    "algicida",
    "clarificante",
    "desinfetante",
    "creolina",
    "limpa",
    "facilitador",
    "ferrugem",
    "endurecedor",
    "aditivo",
    "acetinado",
    "cola",
    "fosco",
    "seda",
    "toque",
    "vedalit",
    "oleosidade",
)
_WEIGHT_KEYWORDS = ("massa", "argamassa", "rejunte", "rejuntamento", "cimento", "gesso", "cloro", "manta", "quartzo", "ecopoxi")


@dataclass(slots=True, frozen=True)
class NormalizedLegacyMovement:
    movement_type: str
    quantity_base: float
    unit_base: str
    reference_type: str
    reference_id: str
    created_at: datetime | None
    metadata: dict[str, Any]


def _read_field(source: Any, field_name: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(field_name, default)
    return getattr(source, field_name, default)


def is_packaging_unit_code(unit_code: str | None) -> bool:
    return (unit_code or "").strip().lower() in _PACKAGING_UNIT_CODES


def _normalize_search_text(value: str | None) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    return " ".join(ascii_only.strip().lower().split())


def _build_packaging_lookup_text(item: Item) -> str:
    return " ".join(
        part for part in (
            _normalize_search_text(getattr(item, "descricao", None)),
            _normalize_search_text(getattr(item, "categoria", None)),
            _normalize_search_text(getattr(item, "marca", None)),
            _normalize_search_text(getattr(item, "unidade", None)),
            _normalize_search_text(getattr(item, "tipo_embalagem_novo", None)),
        )
        if part
    ).strip()


def _extract_measure_from_text(text: str) -> tuple[float, str] | None:
    if not text:
        return None
    roll_dimension_head_match = _ROLL_DIMENSION_HEAD_RE.search(text)
    if roll_dimension_head_match:
        raw_value = (roll_dimension_head_match.group(1) or "").replace(",", ".")
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            return value, "m"

    roll_dimension_match = _ROLL_DIMENSION_TAIL_RE.search(text)
    if roll_dimension_match:
        raw_value = (roll_dimension_match.group(1) or "").replace(",", ".")
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            return value, "m"

    match = _TEXT_MEASURE_RE.search(text)
    if not match:
        return None
    raw_value = (match.group(1) or "").replace(",", ".")
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    raw_unit = str(match.group(2) or "").strip().lower()
    if raw_unit in {"ml", "mililitro", "mililitros"}:
        return value / 1000.0, "l"
    if raw_unit in {"g", "gr", "grama", "gramas"}:
        return value / 1000.0, "kg"
    unit = _normalize_simple_unit(raw_unit)
    if not unit:
        return None
    return value, unit


def _text_prefers_liquid_measure(text: str) -> bool:
    return bool(text and any(keyword in text for keyword in _LIQUID_KEYWORDS))


def _text_prefers_weight_measure(text: str) -> bool:
    return bool(text and any(keyword in text for keyword in _WEIGHT_KEYWORDS))


def _accept_text_measure(*, unit: str, package_type: str, lookup_text: str) -> bool:
    if unit == "l":
        return package_type in {"lata", "balde", "bombona", "litro"} or _text_prefers_liquid_measure(lookup_text)
    if unit == "kg":
        if package_type in {"caixa", "fardo"}:
            return False
        return package_type in {"lata", "balde", "bombona", "saco"} or _text_prefers_weight_measure(lookup_text)
    if unit == "m":
        return package_type == "rolo"
    return False


def _accept_untyped_text_measure(*, unit: str, lookup_text: str) -> bool:
    if unit == "l":
        return _text_prefers_liquid_measure(lookup_text)
    if unit == "kg":
        return _text_prefers_weight_measure(lookup_text)
    return False


def _looks_like_single_piece_packaged_item(text: str) -> bool:
    return bool(text and any(keyword in text for keyword in _SINGLE_PIECE_PACKAGED_KEYWORDS))


def _resolve_grandeza_reference_unit(*, item: Item, package_type: str, lookup_text: str) -> str:
    parsed_measure = _extract_measure_from_text(lookup_text)
    if package_type == "rolo":
        return "m"
    if package_type in {"caixa", "fardo"}:
        return "un"
    if package_type == "pacote":
        if parsed_measure is not None and _accept_text_measure(unit=parsed_measure[1], package_type=package_type, lookup_text=lookup_text):
            return parsed_measure[1]
        if _text_prefers_weight_measure(lookup_text):
            return "kg"
        return "un"
    if package_type == "saco":
        if parsed_measure is not None and _accept_text_measure(unit=parsed_measure[1], package_type=package_type, lookup_text=lookup_text):
            return parsed_measure[1]
        return "kg"
    if package_type in {"lata", "balde", "bombona", "litro"}:
        if parsed_measure is not None and _accept_text_measure(unit=parsed_measure[1], package_type=package_type, lookup_text=lookup_text):
            return parsed_measure[1]
        if _text_prefers_liquid_measure(lookup_text):
            return "l"
        return "kg"
    return "kg"


def infer_packaging_measure(item: Item) -> tuple[float, str] | None:
    """Conteúdo de UMA embalagem do item: (quantidade, unidade base), pelos campos do cadastro.

    23/12/2026, ordem do usuário: "quando coloco 18Kg ou 18L é só referencia. não é pra multiplicar nada por conta da
    descrição do produto." Erro que originou: o TECHPLUS TOP 1000 18KG (cadastro em Unidade, sem embalagem) ganhou
    grandeza 18 pelo nome ao salvar e a NF de 5 unidades entrou como 90 kg. Desde então: item sem embalagem não tem
    conteúdo (cada unidade é uma unidade), e a medida escrita na descrição não é lida como tamanho de embalagem.
    """
    tipo_emb = (getattr(item, "tipo_embalagem_novo", None) or "").strip().lower()
    unidade_raw = (getattr(item, "unidade", None) or "").strip().lower()
    if not tipo_emb:
        sem_embalagem = _normalize_simple_unit(unidade_raw)
        return (1.0, sem_embalagem) if sem_embalagem and sem_embalagem != "un" else None
    lookup_text = _build_packaging_lookup_text(item)

    litros_por = _as_positive_float(getattr(item, "litros_por_embalagem", None))
    if litros_por > 0:
        return litros_por, "l"

    grandeza_ref = _as_positive_float(getattr(item, "grandeza_referencia", None))
    if grandeza_ref > 0:
        return grandeza_ref, _resolve_grandeza_reference_unit(item=item, package_type=tipo_emb, lookup_text=lookup_text)

    product_units = _read_field(item, "product_units", []) or []
    base_unit = next(
        (
            unit
            for unit in product_units
            if _read_field(unit, "is_base", False) and _read_field(unit, "active", False)
        ),
        None,
    )
    if base_unit and _read_field(base_unit, "unit_code", None):
        normalized = _normalize_simple_unit(_read_field(base_unit, "unit_code", None))
        if normalized:
            factor = _as_positive_float(getattr(item, "unidades_por_embalagem", None))
            if factor > 0:
                return factor, normalized

    gravada = _conversao_gravada(item, tipo_emb)
    if gravada is not None and not _as_positive_float(getattr(item, "unidades_por_embalagem", None)):
        return gravada

    unidades_por = _as_positive_float(getattr(item, "unidades_por_embalagem", None))
    mapped_unit = _normalize_simple_unit(unidade_raw)

    if tipo_emb == "litro":
        return ((unidades_por or 1.0), "l")

    if tipo_emb == "rolo" and unidades_por > 0:
        return unidades_por, "m"

    if tipo_emb in {"caixa", "pacote"} and _looks_like_single_piece_packaged_item(lookup_text):
        return 1.0, "un"

    if unidades_por > 0:
        if mapped_unit and mapped_unit != "un":
            return unidades_por, mapped_unit
        if tipo_emb in {"lata", "balde", "bombona", "saco", "pacote"}:
            if _text_prefers_liquid_measure(lookup_text):
                return unidades_por, "l"
            if _text_prefers_weight_measure(lookup_text):
                return unidades_por, "kg"
        if tipo_emb in {"pacote", "caixa", "fardo", "saco"}:
            return unidades_por, "un"

    if mapped_unit and mapped_unit != "un":
        return 1.0, mapped_unit

    return None


def _is_tool(item: Item) -> bool:
    return "ferrament" in _normalize_search_text(_read_field(item, "categoria", None))


class _CadastroSemUnidadesConfiguradas:
    """O item como está no cadastro, sem as unidades configuradas (product_units), que podem ter ficado velhas."""

    __slots__ = ("_item",)

    def __init__(self, item: Any) -> None:
        self._item = item

    def __getattr__(self, nome: str) -> Any:
        if nome in {"product_units", "product_unit_conversions"}:
            return []
        return _read_field(self._item, nome, None)


def stale_generic_base_unit(item: Item) -> str | None:
    """Medida (l, kg, m) que deve substituir a base genérica "unidade" que ficou velha nas unidades configuradas.

    Pedido do usuário (07/12/2026): "verifica porque a tinta está dando como rolo de um lado e litro do outro! ... veja
    se há mais desses erros de embalagens". Erro que originou: o item nasceu em Unidade e depois ganhou embalagem com
    litros (TINTA PISO BRANCO, lata de 18 L); a base configurada continuou "unidade" e a sincronização do cadastro
    confiava nela. O razão já guardava litros (2 latas = 36), mas as telas mostravam 36 UNIDADES de um lado e litros
    do outro. Só troca com prova no cadastro: litros por embalagem, a medida escrita na descrição ou a grandeza de
    saco/balde/lata, e com o fator da embalagem conhecido (as quantidades já estão na medida).
    """
    base_rows = [
        row for row in (_read_field(item, "product_units", []) or [])
        if _read_field(row, "is_base", False) and _read_field(row, "active", False)
    ]
    if len(base_rows) != 1 or _normalize_simple_unit(_read_field(base_rows[0], "unit_code", None)) != "un":
        return None
    cadastro = _CadastroSemUnidadesConfiguradas(item)
    alvo = _normalize_simple_unit(resolve_canonical_unit(cadastro))
    if alvo not in {"l", "kg", "m"}:
        return None
    if float(resolve_packaging_factor(cadastro) or 0.0) <= 0:
        return None
    tipo_emb = (_read_field(item, "tipo_embalagem_novo", None) or "").strip().lower()
    if alvo == "l" and _as_positive_float(_read_field(item, "litros_por_embalagem", None)) > 0:
        return alvo
    medida_texto = _extract_measure_from_text(_normalize_search_text(_read_field(item, "descricao", None)))
    if medida_texto is not None and medida_texto[1] == alvo:
        return alvo
    if (
        alvo in {"kg", "l"}
        and tipo_emb in {"saco", "balde", "lata", "bombona"}
        and _as_positive_float(_read_field(item, "grandeza_referencia", None)) > 0
    ):
        return alvo
    return None


def is_legacy_liter_packaging_compatible(item: Item) -> bool:
    tipo_emb = (getattr(item, "tipo_embalagem_novo", None) or "").strip().lower()
    if tipo_emb != "litro":
        return False

    factor = float(resolve_packaging_factor(item) or 0.0)
    if factor <= 0 or factor > (1.0 + _TOLERANCE):
        return False

    canonical_unit = _normalize_simple_unit(resolve_canonical_unit(item))
    if canonical_unit != "l":
        return False

    lookup_text = _build_packaging_lookup_text(item)
    parsed_measure = _extract_measure_from_text(lookup_text)
    if parsed_measure is not None:
        return parsed_measure[1] == "l"

    return _text_prefers_liquid_measure(lookup_text)


def ignore_packaging_metadata_for_stock(item: Item) -> bool:
    packaging_markers = {
        _normalize_search_text(getattr(item, "tipo_embalagem_novo", None)),
        _normalize_search_text(getattr(item, "tipo_embalagem", None)),
        _normalize_search_text(getattr(item, "unidade", None)),
    }
    packaging_markers.discard("")
    if not packaging_markers.intersection({"pacote", "caixa", "fardo"}):
        return False

    categoria = _normalize_search_text(getattr(item, "categoria", None))
    if "ferrament" not in categoria:
        return False

    descricao = _normalize_search_text(getattr(item, "descricao", None))
    if not descricao:
        return False

    if any(keyword in descricao for keyword in _TOOLKIT_KEYWORDS):
        return True
    return bool(_TOOLKIT_PIECES_RE.search(descricao))


def has_active_unit_config(item: Item) -> bool:
    product_units = _read_field(item, "product_units", []) or []
    product_unit_conversions = _read_field(item, "product_unit_conversions", []) or []
    return any(
        _read_field(unit, "is_base", False) and _read_field(unit, "active", False)
        for unit in product_units
    ) or any(
        _read_field(conversion, "active", False) for conversion in product_unit_conversions
    )


def _conversao_gravada(item: Item, tipo_emb: str) -> tuple[float, str] | None:
    """(quantas unidades base cabem na embalagem, unidade base) pela conversão gravada (Unidades Dinâmicas) ativa.

    23/12/2026: o tamanho deixou de ser lido do nome; os rolos que só tinham o tamanho no nome (FITA ZEBRADA 70X200m,
    FITA CREPE ...X50M) seguem pela conversão rolo → metro que o cadastro já gravou.
    """
    if not tipo_emb:
        return None
    for conversao in _read_field(item, "product_unit_conversions", []) or []:
        if not _read_field(conversao, "active", False):
            continue
        if (_read_field(conversao, "from_unit", None) or "").strip().lower() != tipo_emb:
            continue
        fator = _as_positive_float(_read_field(conversao, "factor", None))
        destino = _normalize_simple_unit(_read_field(conversao, "to_unit", None))
        if fator > 0 and destino:
            return fator, destino
    return None


def _fator_das_conversoes_gravadas(item: Item, tipo_emb: str) -> float:
    gravada = _conversao_gravada(item, tipo_emb)
    return gravada[0] if gravada else 0.0


def resolve_packaging_factor(item: Item) -> float:
    tipo_emb = (_read_field(item, "tipo_embalagem_novo", None) or "").strip().lower()
    if not tipo_emb:
        # Sem embalagem, nada multiplica (23/12/2026): grandeza, litros ou medida no nome são só referência.
        return 0.0
    unidades_por = _as_positive_float(_read_field(item, "unidades_por_embalagem", None))
    litros_por = _as_positive_float(_read_field(item, "litros_por_embalagem", None))
    grandeza_ref = _as_positive_float(_read_field(item, "grandeza_referencia", None))

    if tipo_emb in {"pacote", "caixa", "fardo"} and unidades_por > 0:
        return unidades_por

    if tipo_emb == "rolo" and unidades_por > 0:
        return unidades_por

    if tipo_emb in {"lata", "balde", "bombona", "litro"}:
        if litros_por > 0:
            return litros_por
        if grandeza_ref > 0:
            return grandeza_ref
        if unidades_por > 0:
            return unidades_por

    if tipo_emb == "saco":
        if grandeza_ref > 0:
            return grandeza_ref
        if unidades_por > 0:
            return unidades_por

    if litros_por > 0:
        return litros_por
    if grandeza_ref > 0:
        return grandeza_ref
    gravado = _fator_das_conversoes_gravadas(item, tipo_emb)
    if gravado > 0:
        return gravado
    inferred_measure = infer_packaging_measure(item)
    if inferred_measure is not None and inferred_measure[0] > 0:
        return inferred_measure[0]
    if unidades_por > 0:
        return unidades_por
    return 0.0


def uses_packaging_legacy_normalization(item: Item) -> bool:
    factor = float(resolve_packaging_factor(item) or 0.0)
    if factor <= 0.0 or abs(factor - 1.0) <= _TOLERANCE:
        return False
    if has_active_unit_config(item) or ignore_packaging_metadata_for_stock(item):
        return False

    canonical_unit = _normalize_simple_unit(resolve_canonical_unit(item))
    if not canonical_unit or is_packaging_unit_code(canonical_unit):
        return False

    unidade_raw = (_read_field(item, "unidade", None) or "").strip().lower()
    unidade_normalized = _normalize_simple_unit(unidade_raw) or unidade_raw
    if unidade_normalized and unidade_normalized != canonical_unit:
        return True

    tipo_emb = (_read_field(item, "tipo_embalagem_novo", None) or "").strip().lower()
    if tipo_emb and tipo_emb != canonical_unit:
        return True

    return factor > 1.0


def resolve_canonical_unit(item: Item) -> str:
    product_units = _read_field(item, "product_units", []) or []
    base_unit = next(
        (
            unit
            for unit in product_units
            if _read_field(unit, "is_base", False) and _read_field(unit, "active", False)
        ),
        None,
    )
    if base_unit and _read_field(base_unit, "unit_code", None):
        normalized = _normalize_simple_unit(_read_field(base_unit, "unit_code", None))
        if normalized:
            return normalized
        unit_code_raw = (_read_field(base_unit, "unit_code", None) or "").strip().lower()
        if unit_code_raw and not is_packaging_unit_code(unit_code_raw):
            return unit_code_raw

    tipo_emb = (_read_field(item, "tipo_embalagem_novo", None) or "").strip().lower()
    unidade_raw = (_read_field(item, "unidade", None) or "").strip().lower()
    if not tipo_emb:
        # Sem embalagem, a unidade é a do cadastro (23/12/2026): a grandeza 18 do TECHPLUS fazia dele um item em kg.
        mapped_sem_embalagem = _normalize_simple_unit(unidade_raw)
        if mapped_sem_embalagem:
            return mapped_sem_embalagem
        return unidade_raw if unidade_raw and not is_packaging_unit_code(unidade_raw) else "un"

    inferred_measure = infer_packaging_measure(item)
    if inferred_measure is not None:
        return inferred_measure[1]

    litros_por = _as_positive_float(_read_field(item, "litros_por_embalagem", None))
    grandeza_ref = _as_positive_float(_read_field(item, "grandeza_referencia", None))
    unidades_por = _as_positive_float(_read_field(item, "unidades_por_embalagem", None))

    if litros_por > 0:
        return "l"

    if tipo_emb == "rolo" and unidades_por > 0:
        return "m"

    if grandeza_ref > 0:
        return "kg"

    if tipo_emb in {"pacote", "caixa", "fardo", "saco"} and unidades_por > 0:
        return "un"

    mapped_unit = _normalize_simple_unit(unidade_raw)
    if mapped_unit:
        return mapped_unit

    if unidade_raw and not is_packaging_unit_code(unidade_raw):
        return unidade_raw

    if tipo_emb == "rolo":
        return "m"
    if tipo_emb in {"pacote", "caixa", "fardo", "saco"}:
        return "un"
    return "un"


def resolve_packaging_quantity_and_unit(item: Item, quantity: float) -> tuple[float, str] | None:
    if not uses_packaging_legacy_normalization(item):
        return None

    factor = resolve_packaging_factor(item)
    if factor <= 0:
        return None

    return float(quantity) * factor, resolve_canonical_unit(item)


def build_normalized_legacy_movements(
    item: Item,
    *,
    entries: list[Entrada] | None = None,
    exits: list[Saida] | None = None,
    events: list[InventarioEvento] | None = None,
    quantidades_do_motor: dict[tuple[str, int], float] | None = None,
) -> list[NormalizedLegacyMovement]:
    if not item or not item.codigo_item:
        return []

    rows: list[tuple[str, datetime | None, int, Entrada | Saida | InventarioEvento]] = []
    for entry in entries if entries is not None else list(item.entradas):
        rows.append(("entrada", entry.data_entrada, int(entry.id_entrada), entry))
    for exit_row in exits if exits is not None else list(item.saidas):
        rows.append(("saida", exit_row.data_saida, int(exit_row.id_saida), exit_row))
    if events is None:
        events = list(
            InventarioEvento.query
            .filter_by(codigo_item=item.codigo_item)
            .order_by(InventarioEvento.data_evento.asc(), InventarioEvento.id_evento.asc())
            .all()
        )
    for event in events:
        rows.append(("evento", event.data_evento, int(event.id_evento), event))

    rows.sort(key=lambda row: (row[1] or datetime.min, _MOVEMENT_KIND_ORDER[row[0]], row[2]))
    if quantidades_do_motor is None:
        tem_linha_recente = any(
            kind in {"entrada", "saida"} and created_at is not None and created_at >= _MARCA_LINHA_ANTIGA_DESDE
            for kind, created_at, _sequence_id, _row in rows
        )
        quantidades_do_motor = (
            quantidades_convertidas_pelo_motor([item.codigo_item]).get(item.codigo_item, {})
            if tem_linha_recente
            else {}
        )
    unit_base = resolve_canonical_unit(item)
    normalized: list[NormalizedLegacyMovement] = []
    running_before = 0.0

    for kind, created_at, sequence_id, row in rows:
        if kind == "entrada":
            quantity_base = _normalize_entry_quantity(item, row, quantidades_do_motor.get(("entradas", sequence_id)))
            movement_type = "entrada"
            reference_type = "entrada"
            metadata = {
                "legacy_table": "entradas",
                "legacy_row_id": sequence_id,
                "legacy_quantity": float(getattr(row, "quantidade", 0) or 0),
                "matricula": row.matricula,
                "nota_fiscal": row.nota_fiscal,
            }
        elif kind == "saida":
            quantity_base = -_normalize_exit_quantity(item, row, quantidades_do_motor.get(("saidas", sequence_id)))
            movement_type = "saida"
            reference_type = "saida"
            metadata = {
                "legacy_table": "saidas",
                "legacy_row_id": sequence_id,
                "legacy_quantity": float(getattr(row, "quantidade", 0) or 0),
                "matricula": row.matricula,
                "observacao": row.observacao,
                "local_servico": row.local_servico,
                "tipo_custodia": getattr(row, "tipo_custodia", None),
            }
        else:
            quantity_base = _normalize_event_delta(item, row, running_before)
            movement_type = _classify_event_type(getattr(row, "tipo", None))
            reference_type = "inventario_evento"
            metadata = {
                "legacy_table": "inventario_eventos",
                "legacy_row_id": sequence_id,
                "legacy_quantity": float(getattr(row, "quantidade", 0) or 0),
                "legacy_event_type": row.tipo,
                "matricula": row.matricula,
                "descricao": row.descricao,
            }

        if abs(quantity_base) <= _TOLERANCE:
            continue

        if uses_packaging_legacy_normalization(item):
            metadata["normalized_from_packaging"] = True
            metadata["packaging_factor"] = resolve_packaging_factor(item)
            metadata["canonical_unit"] = unit_base

        normalized.append(
            NormalizedLegacyMovement(
                movement_type=movement_type,
                quantity_base=float(quantity_base),
                unit_base=unit_base,
                reference_type=reference_type,
                reference_id=str(sequence_id),
                created_at=created_at,
                metadata=metadata,
            )
        )
        running_before += float(quantity_base)

    return normalized


def _normalize_entry_quantity(item: Item, entry: Entrada, quantidade_do_motor: float | None = None) -> float:
    if quantidade_do_motor is not None:
        return float(quantidade_do_motor)
    raw_quantity = float(entry.quantidade or 0)
    resolved = resolve_packaging_quantity_and_unit(item, raw_quantity)
    if resolved is None:
        return raw_quantity
    return resolved[0]


def _normalize_exit_quantity(item: Item, exit_row: Saida, quantidade_do_motor: float | None = None) -> float:
    raw_quantity = float(exit_row.quantidade or 0)
    # A retirada fracionada já vem na unidade base: o app antigo (api_mobile_retirar, 26/11) mandou "2 M" ao motor
    # como 2 rolos; ali a linha antiga é que estava certa.
    if quantidade_do_motor is not None and not _observacao_em_unidade_base(exit_row):
        return float(quantidade_do_motor)
    if not uses_packaging_legacy_normalization(item):
        return raw_quantity

    litros = _as_positive_float(getattr(exit_row, "quantidade_retirada_em_litros", None))
    if litros > 0:
        return litros

    quilos = _as_positive_float(getattr(exit_row, "quantidade_retirada_em_quilos", None))
    if quilos > 0:
        return quilos

    observacao = (getattr(exit_row, "observacao", None) or "").strip()
    hint_match = _UNIT_HINT_RE.search(observacao)
    if hint_match:
        hint = (hint_match.group(1) or hint_match.group(2) or "").strip().lower()
        if any(token in hint for token in ("litro", "litr", "quilo", "kilo", "kg", "metro", "unidade", "par")):
            return raw_quantity

    factor = resolve_packaging_factor(item)
    if bool(getattr(exit_row, "usou_fracao", False)) and factor > 0:
        numerador = getattr(exit_row, "fracao_numerador", None)
        denominador = getattr(exit_row, "fracao_denominador", None)
        if numerador and denominador:
            return float(numerador) / float(denominador) * factor
        if abs(raw_quantity) < 1:
            return raw_quantity * factor

    return raw_quantity * factor


def _normalize_event_delta(item: Item, event: InventarioEvento, running_before: float) -> float:
    if str(getattr(event, "tipo", "") or "").strip().lower() == "devolucao_ferramenta_cancelada":
        return 0.0
    raw_quantity = float(event.quantidade or 0)
    descricao = (event.descricao or "").strip()
    if not descricao:
        return raw_quantity

    descricao_lower = descricao.lower()
    pairs = _PAIR_RE.findall(descricao)

    if uses_packaging_legacy_normalization(item) and "saldo em embalagens" in descricao_lower and pairs:
        target_balance = float(pairs[-1][1])
        return target_balance - float(running_before)

    if uses_packaging_legacy_normalization(item) and not pairs:
        return raw_quantity

    if uses_packaging_legacy_normalization(item) and abs(running_before) <= _TOLERANCE and pairs:
        if descricao_lower.startswith("saldo inicial configurado"):
            target_balance = float(pairs[-1][1]) * resolve_packaging_factor(item)
            return target_balance - float(running_before)

    return raw_quantity


def _normalize_simple_unit(unit_raw: str | None) -> str | None:
    value = (unit_raw or "").strip().lower()
    if not value:
        return None
    if value in {"par", "pares"}:
        return "par"
    if value in {"l", "lt", "lts", "litro", "litros"}:
        return "l"
    if value in {"kg", "quilo", "quilos", "kilo", "kilos"}:
        return "kg"
    if value in {"m", "mt", "mts", "metro", "metros"}:
        return "m"
    if value in {"un", "und", "unidade", "unidades"}:
        return "un"
    return None


def _as_positive_float(value: Any) -> float:
    try:
        normalized = float(value)
    except (TypeError, ValueError):
        return 0.0
    return normalized if normalized > 0 else 0.0


def _classify_event_type(event_type: str | None) -> str:
    raw = (event_type or "").strip().lower()
    if raw.startswith("devolucao"):
        return "devolucao"
    if "ajuste" in raw:
        return "ajuste"
    if raw in {"quebra_ferramenta", "reparo_ferramenta", "perda"}:
        return "ajuste"
    return "ajuste"