"""Previsão do tempo da Zona Oeste do Rio, para o cartão do relógio no painel.

17/12/2026, pedido do usuário com o print do cartão "Agora" (o espaço entre o relógio e o calendário estava
vazio): previsão do tempo da região onde o almoxarifado trabalha — Recreio, Barra da Tijuca, Campo Grande e as
Vargens. São bairros com tempo diferente no mesmo dia (Campo Grande fica longe do mar e esquenta mais), por isso
o cartão mostra os quatro, e não um "Rio de Janeiro" que não vale para nenhum deles.

Quem consulta é o servidor, uma vez a cada 20 minutos para todo mundo: o painel fica aberto o dia inteiro em
várias telas, e cada uma perguntando por conta própria entupiria o GALINT (foi o que já aconteceu com a
conferência no app, 21/11/2026). Sem internet, o cartão simplesmente não mostra o tempo — nenhum aviso técnico.

Dados: Open-Meteo (https://open-meteo.com), de graça e sem cadastro, com crédito no cartão como a licença pede.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import requests

from ..utils.time_service import TimeService

logger = logging.getLogger(__name__)

ENDERECO = "https://api.open-meteo.com/v1/forecast"
FUSO = "America/Sao_Paulo"
SEGUNDOS_DE_ESPERA = 8
MINUTOS_DE_VALIDADE = 20
CREDITO = "Open-Meteo"


@dataclass(frozen=True)
class Local:
    nome: str
    latitude: float
    longitude: float


# A ordem é a do cartão: o primeiro é o que aparece grande.
LOCAIS: tuple[Local, ...] = (
    Local("RECREIO", -23.0100, -43.4650),
    Local("BARRA DA TIJUCA", -23.0000, -43.3650),
    Local("CAMPO GRANDE", -22.9050, -43.5556),
    Local("VARGENS", -22.9870, -43.4750),
)

# Código do tempo (padrão WMO, o mesmo que o Open-Meteo devolve) → o que escrever e o desenho.
_TEMPO: dict[int, tuple[str, str]] = {
    0: ("CÉU LIMPO", "☀️"),
    1: ("SOL ENTRE NUVENS", "🌤️"),
    2: ("PARCIALMENTE NUBLADO", "⛅"),
    3: ("NUBLADO", "☁️"),
    45: ("NEVOEIRO", "🌫️"),
    48: ("NEVOEIRO", "🌫️"),
    51: ("GAROA", "🌦️"),
    53: ("GAROA", "🌦️"),
    55: ("GAROA FORTE", "🌧️"),
    56: ("GAROA GELADA", "🌧️"),
    57: ("GAROA GELADA", "🌧️"),
    61: ("CHUVA FRACA", "🌦️"),
    63: ("CHUVA", "🌧️"),
    65: ("CHUVA FORTE", "🌧️"),
    66: ("CHUVA GELADA", "🌧️"),
    67: ("CHUVA GELADA", "🌧️"),
    71: ("NEVE", "🌨️"),
    73: ("NEVE", "🌨️"),
    75: ("NEVE FORTE", "🌨️"),
    77: ("NEVE", "🌨️"),
    80: ("PANCADAS", "🌦️"),
    81: ("PANCADAS FORTES", "🌧️"),
    82: ("PANCADAS MUITO FORTES", "⛈️"),
    85: ("PANCADAS DE NEVE", "🌨️"),
    86: ("PANCADAS DE NEVE", "🌨️"),
    95: ("TEMPESTADE", "⛈️"),
    96: ("TEMPESTADE COM GRANIZO", "⛈️"),
    99: ("TEMPESTADE COM GRANIZO", "⛈️"),
}
# De noite o mesmo código não é "sol entre nuvens".
_NOITE: dict[int, str] = {0: "🌙", 1: "🌙", 2: "☁️"}

_trava = threading.Lock()
_guardado: dict[str, Any] | None = None
_valido_ate: datetime | None = None


def descrever(codigo: object, *, de_dia: bool = True) -> tuple[str, str]:
    """Texto e desenho de um código de tempo. Código desconhecido não inventa condição."""
    try:
        chave = int(codigo)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ("", "🌡️")
    texto, icone = _TEMPO.get(chave, ("", "🌡️"))
    if not de_dia:
        icone = _NOITE.get(chave, icone)
    return (texto, icone)


def _inteiro(valor: object) -> int | None:
    try:
        return int(round(float(valor)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _primeiro(lista: object) -> Any:
    return lista[0] if isinstance(lista, list) and lista else None


def montar(blocos: list[dict[str, Any]]) -> dict[str, Any]:
    """Resposta do Open-Meteo → o que o cartão mostra. Um local sem leitura fica de fora."""
    locais: list[dict[str, Any]] = []
    hora = ""
    for local, bloco in zip(LOCAIS, blocos):
        agora = (bloco or {}).get("current") or {}
        dia = (bloco or {}).get("daily") or {}
        temperatura = _inteiro(agora.get("temperature_2m"))
        if temperatura is None:
            continue
        de_dia = bool(agora.get("is_day", 1))
        condicao, icone = descrever(agora.get("weather_code"), de_dia=de_dia)
        locais.append(
            {
                "nome": local.nome,
                "temperatura": temperatura,
                "sensacao": _inteiro(agora.get("apparent_temperature")),
                "condicao": condicao,
                "icone": icone,
                "maxima": _inteiro(_primeiro(dia.get("temperature_2m_max"))),
                "minima": _inteiro(_primeiro(dia.get("temperature_2m_min"))),
                "chuva": _inteiro(_primeiro(dia.get("precipitation_probability_max"))),
                "vento": _inteiro(agora.get("wind_speed_10m")),
                "umidade": _inteiro(agora.get("relative_humidity_2m")),
            }
        )
        hora = hora or str(agora.get("time") or "")[11:16]

    if not locais:
        return {}
    return {"locais": locais, "hora": hora, "credito": CREDITO}


def _consultar_open_meteo() -> dict[str, Any]:
    resposta = requests.get(
        ENDERECO,
        params={
            "latitude": ",".join(f"{local.latitude}" for local in LOCAIS),
            "longitude": ",".join(f"{local.longitude}" for local in LOCAIS),
            "current": "temperature_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,relative_humidity_2m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": FUSO,
            "forecast_days": 1,
        },
        timeout=SEGUNDOS_DE_ESPERA,
    )
    resposta.raise_for_status()
    dados = resposta.json()
    # Com uma coordenada só o Open-Meteo devolve um objeto; com várias, uma lista.
    return montar(dados if isinstance(dados, list) else [dados])


def previsao(*, forcar: bool = False) -> dict[str, Any]:
    """O tempo da região, guardado por 20 minutos. Sem internet, devolve vazio e o cartão não mostra nada."""
    global _guardado, _valido_ate

    agora = TimeService.now_local()
    with _trava:
        if not forcar and _guardado and _valido_ate and agora < _valido_ate:
            return _guardado

    try:
        resultado = _consultar_open_meteo()
    except Exception as erro:  # rede fora, serviço fora, resposta estranha: o painel não pode cair por isso
        logger.info("Previsão do tempo indisponível: %s", erro)
        with _trava:
            # Guarda o que já tinha: tempo de 20 minutos atrás é melhor que espaço vazio, e evita insistir
            # numa rede que está fora.
            _valido_ate = agora + timedelta(minutes=5)
            return _guardado or {}

    with _trava:
        _guardado = resultado
        _valido_ate = agora + timedelta(minutes=MINUTOS_DE_VALIDADE)
    return resultado


def esquecer() -> None:
    """Joga fora o que está guardado (testes e religamento)."""
    global _guardado, _valido_ate
    with _trava:
        _guardado = None
        _valido_ate = None
