"""Serviço de sugestões de preço de reposição.

Sugere um preço de mercado quando o item não tem comprovante de compra. O fluxo é auditável: o sistema sugere, o
usuário confirma e só então o valor escolhido é salvo.

Fontes (08/12/2026, pedido do usuário: "verifique porque as APIs não estão operacionais... e corrija"):
- Lojas de material de construção com a busca pública da VTEX (`intelligent-search`, a mesma que o site da loja usa):
  Amoedo e Casa&Video (RJ), Obramax, Telhanorte e Tumelero, consultadas em paralelo.
- Mercado Livre pela API oficial, só com token configurado (MERCADO_LIVRE_ACCESS_TOKEN e afins).

O que estava quebrado em 08/12/2026 (testado deste PC):
- API do Mercado Livre sem token: 403 "forbidden" (o Mercado Livre fechou a busca anônima);
- página de lista do Mercado Livre: desvia para "account-verification" (bloqueio de robô);
- DuckDuckGo HTML: HTTP 202 com desafio (bloqueio de robô);
- Telhanorte pela rota `catalog_system/.../search/<nome inteiro>`: só acha o nome exato e devolvia `[]`.
Bloqueio de robô não é contornado: essas duas fontes saíram.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
import statistics
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

import requests


class PriceProviderUnavailable(RuntimeError):
    pass


def _normalize_uf(value: object) -> str | None:
    if not value:
        return None
    raw = str(value).strip().upper()
    if not raw:
        return None
    if len(raw) == 2 and raw.isalpha():
        return raw
    m = re.search(r"([A-Z]{2})$", raw)
    if m:
        return m.group(1)
    return None


def _dig(obj: dict[str, Any], *keys: str) -> Any:
    cur: Any = obj
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


@dataclass(frozen=True, slots=True)
class PriceSuggestion:
    source: str
    title: str
    price: float
    currency: str
    url: str | None
    uf: str | None
    uf_raw: str | None
    seller_name: str | None = None
    seller_identifier: str | None = None
    seller_cnpj: str | None = None
    seller_city: str | None = None
    seller_state: str | None = None
    seller_address: str | None = None
    seller_contact_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "title": self.title,
            "price": self.price,
            "currency": self.currency,
            "url": self.url,
            "uf": self.uf,
            "uf_raw": self.uf_raw,
            "seller_name": self.seller_name,
            "seller_identifier": self.seller_identifier,
            "seller_cnpj": self.seller_cnpj,
            "seller_city": self.seller_city,
            "seller_state": self.seller_state,
            "seller_address": self.seller_address,
            "seller_contact_url": self.seller_contact_url,
        }


# (nome na tela, endereço, UF da loja ou None quando atende vários estados)
LOJAS_VTEX: tuple[tuple[str, str, str | None], ...] = (
    ("Amoedo", "www.amoedo.com.br", "RJ"),
    ("Casa&Video", "www.casaevideo.com.br", "RJ"),
    ("Obramax", "www.obramax.com.br", None),
    ("Telhanorte", "www.telhanorte.com.br", None),
    ("Tumelero", "www.tumelero.com.br", "RS"),
)
_VTEX_BUSCA = "https://{host}/api/io/_v/api/intelligent-search/product_search/"
_VTEX_TIMEOUT = 7
_POR_LOJA = 6

_PALAVRAS_VAZIAS = {
    "a", "o", "e", "de", "da", "do", "das", "dos", "em", "na", "no", "ao", "para", "pra", "p", "com", "c", "sem",
    "x", "kit", "un", "und", "unid", "unidade", "unidades", "pc", "pcs", "peca", "pecas", "tipo", "ref",
}
_UNIDADES = {
    "metro": "m", "metros": "m", "mts": "m", "mt": "m", "milimetro": "mm", "milimetros": "mm", "centimetro": "cm",
    "centimetros": "cm", "litro": "l", "litros": "l", "lts": "l", "lt": "l", "quilo": "kg", "quilos": "kg",
    "kilo": "kg", "kilos": "kg", "kgs": "kg", "grama": "g", "gramas": "g", "polegada": "pol", "polegadas": "pol",
    "volts": "v", "watts": "w",
}


def _sem_acento(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in base if not unicodedata.combining(ch)).lower()


def _palavras(texto: str) -> list[str]:
    """Palavras comparáveis: sem acento, sem palavras vazias, medida junto do número ("20 metros" → "20m")."""
    t = _sem_acento(texto)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"(\d)\s*x\s*(\d)", r"\1 x \2", t)
    t = re.sub(
        r"(\d+(?:[.,/]\d+)?)\s*(" + "|".join(sorted(_UNIDADES, key=len, reverse=True)) + r")\b",
        lambda m: m.group(1) + _UNIDADES[m.group(2)],
        t,
    )
    t = re.sub(r"(\d+(?:[.,/]\d+)?)\s+(mm|cm|m|ml|l|kg|g|pol|v|w|kw|a|va|kva|mah|btus?|hp|cv)\b", r"\1\2", t)
    saida = []
    for palavra in re.findall(r"\d+(?:[.,/]\d+)*[a-z]*|[a-z]+", t):
        if palavra in _PALAVRAS_VAZIAS:
            continue
        if len(palavra) < 2 and not palavra.isdigit():
            continue
        saida.append(palavra)
    return saida


def _distancia_ate_1(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    curta, longa = (a, b) if len(a) < len(b) else (b, a)
    for i in range(len(longa)):
        if longa[:i] + longa[i + 1:] == curta:
            return True
    return False


def _bate(palavra: str, outra: str) -> bool:
    if palavra == outra:
        return True
    if palavra[:1].isdigit() or outra[:1].isdigit():
        # medida: "18mm" bate com "18mm" e com o número solto "18" ("18x100mm" → "18 x 100mm")
        numero = re.match(r"\d+(?:[.,/]\d+)?", palavra)
        return bool(numero and outra == numero.group(0) and palavra[:1].isdigit())
    if len(palavra) >= 4 and len(outra) >= 4 and (outra.startswith(palavra) or palavra.startswith(outra)):
        return True
    return len(palavra) >= 5 and len(outra) >= 5 and _distancia_ate_1(palavra, outra)


_MEDIDA = re.compile(r"^\d+(?:[./]\d+)?(?:mm|cm|m|ml|l|kg|g|pol|v|w|kw|a|va|kva|mah|btus?|hp|cv)$")


def _nucleo(palavras: list[str]) -> list[str]:
    """As 3 primeiras palavras do nome + todas as medidas: é o que o produto precisa ter para ser o mesmo item."""
    nomes = [p for p in palavras if not p[:1].isdigit()][:3]
    medidas = [p for p in palavras if _MEDIDA.match(p)]
    return nomes + [m for m in medidas if m not in nomes]


def _pontos(nucleo: list[str], titulo: str) -> int | None:
    """Quantas palavras do núcleo o título tem; None quando o título é de outra coisa:
    - a 1ª palavra do item precisa estar entre as 2 primeiras do título ("Estilete Largo com Lâmina 18mm" não é
      lâmina; "Mini Disjuntor" e "Fita Veda Rosca" passam);
    - item com medida exige a medida no título (LUMINÁRIA LED 300W não aceita a de 10 W)."""
    palavras = _palavras(titulo)
    if not nucleo or not palavras:
        return None
    if not any(_bate(nucleo[0], p) for p in palavras[:2]):
        return None
    medidas = [n for n in nucleo if _MEDIDA.match(n)]
    if medidas and not any(_bate(m, p) for m in medidas for p in palavras):
        return None
    return sum(1 for n in nucleo if any(_bate(n, p) for p in palavras))


def _consulta_curta(query: str) -> str:
    """As 3 primeiras palavras do nome, como estão escritas (a busca da loja exige todas: a marca do cadastro e
    palavras a mais zeram o resultado)."""
    palavras = [p for p in re.findall(r"[^\s]+", query or "") if _sem_acento(p).strip(".,;:-") not in _PALAVRAS_VAZIAS]
    return " ".join(palavras[:3])


class PriceSuggestionService:
    def __init__(self) -> None:
        self._cache: dict[tuple[str, str | None, int], tuple[float, dict[str, Any]]] = {}

    @staticmethod
    def _empty_payload(*, query: str, uf: str | None) -> dict[str, Any]:
        return {
            "query": query,
            "uf": uf,
            "suggestions": [],
            "stats": {"count": 0, "median": None, "min": None, "max": None},
            "providers": [],
        }

    @staticmethod
    def _request_headers() -> dict[str, str]:
        return {
            "User-Agent": "GALINT-precos-de-reposicao/1.0",
            "Accept": "application/json",
            "Accept-Language": "pt-BR,pt;q=0.9",
        }

    @staticmethod
    def _mercado_livre_access_token() -> str:
        for key in (
            "MERCADO_LIVRE_ACCESS_TOKEN",
            "MERCADOLIVRE_ACCESS_TOKEN",
            "MELI_ACCESS_TOKEN",
            "ML_ACCESS_TOKEN",
        ):
            value = os.getenv(key)
            if value and value.strip():
                return value.strip()
        return ""

    def get_replacement_suggestions(self, *, query: str, uf: str | None, limit: int = 20) -> dict[str, Any]:
        query_norm = (query or "").strip()
        if not query_norm:
            return self._empty_payload(query=query_norm, uf=_normalize_uf(uf))

        uf_norm = _normalize_uf(uf)
        limit_i = max(1, min(int(limit or 20), 50))
        cache_key = (query_norm.lower(), uf_norm, limit_i)
        now = time.time()
        cached = self._cache.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

        providers: list[dict[str, Any]] = []
        suggestions: list[PriceSuggestion] = []

        if self._mercado_livre_access_token():
            try:
                ml = self._fetch_mercado_livre(query=query_norm, uf=uf_norm, limit=limit_i)
                suggestions.extend(ml)
                providers.append({"name": "MercadoLivre", "ok": True, "count": len(ml)})
            except Exception as exc:
                providers.append({"name": "MercadoLivre", "ok": False, "error": str(exc)})

        por_loja, providers_lojas = self._fetch_lojas_vtex(query=query_norm)
        providers.extend(providers_lojas)
        suggestions = self._dedupe_suggestions([*suggestions, *self._intercalar(por_loja, uf_norm)])[:limit_i]

        prices = [s.price for s in suggestions if isinstance(s.price, (int, float)) and s.price > 0]
        stats = {
            "count": len(prices),
            "median": float(statistics.median(prices)) if prices else None,
            "min": float(min(prices)) if prices else None,
            "max": float(max(prices)) if prices else None,
        }

        payload = {
            "query": query_norm,
            "uf": uf_norm,
            "suggestions": [s.to_dict() for s in suggestions],
            "stats": stats,
            "providers": providers,
        }

        # Cache: 1 hora com resultado; 5 minutos sem (antes, uma falha das fontes ficava guardada por 1 hora).
        self._cache[cache_key] = (now + (3600 if suggestions else 300), payload)
        return payload

    def get_replacement_suggestions_batch(
        self,
        *,
        requests_payload: list[dict[str, Any]],
        uf: str | None,
        suggestion_limit: int = 10,
        max_workers: int = 4,
    ) -> dict[str, Any]:
        uf_norm = _normalize_uf(uf)
        limit_i = max(1, min(int(suggestion_limit or 10), 50))

        normalized_requests: list[dict[str, Any]] = []
        for entry in requests_payload or []:
            if not isinstance(entry, dict):
                continue
            query_norm = str(entry.get("query") or "").strip()
            if not query_norm:
                continue
            normalized_requests.append(
                {
                    "item_id": str(entry.get("item_id") or "").strip() or None,
                    "query": query_norm,
                }
            )

        if not normalized_requests:
            return {
                "uf": uf_norm,
                "items": [],
                "summary": {
                    "requested": 0,
                    "completed": 0,
                    "failed": 0,
                    "with_results": 0,
                },
            }

        results: list[dict[str, Any] | None] = [None] * len(normalized_requests)

        def _fetch(entry: dict[str, Any]) -> dict[str, Any]:
            payload = dict(self.get_replacement_suggestions(query=entry["query"], uf=uf_norm, limit=limit_i))
            payload["success"] = True
            payload["item_id"] = entry.get("item_id")
            return payload

        def _falha(entry: dict[str, Any], exc: Exception) -> dict[str, Any]:
            return {
                **self._empty_payload(query=entry["query"], uf=uf_norm),
                "success": False,
                "item_id": entry.get("item_id"),
                "error": str(exc),
                "providers": [{"name": "Lojas", "ok": False, "error": str(exc)}],
            }

        worker_count = max(1, min(int(max_workers or 4), len(normalized_requests), 8))

        if worker_count == 1:
            for index, entry in enumerate(normalized_requests):
                try:
                    results[index] = _fetch(entry)
                except Exception as exc:
                    results[index] = _falha(entry, exc)
        else:
            with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="price-batch") as executor:
                futures = {
                    executor.submit(_fetch, entry): index
                    for index, entry in enumerate(normalized_requests)
                }
                for future in as_completed(futures):
                    index = futures[future]
                    entry = normalized_requests[index]
                    try:
                        results[index] = future.result()
                    except Exception as exc:
                        results[index] = _falha(entry, exc)

        safe_results = [row for row in results if isinstance(row, dict)]
        failed = sum(1 for row in safe_results if not row.get("success"))
        with_results = sum(1 for row in safe_results if row.get("stats", {}).get("count"))
        return {
            "uf": uf_norm,
            "items": safe_results,
            "summary": {
                "requested": len(normalized_requests),
                "completed": len(safe_results),
                "failed": failed,
                "with_results": with_results,
            },
        }

    # ------------------------------------------------------------------ lojas (VTEX)

    def _fetch_lojas_vtex(self, *, query: str) -> tuple[dict[str, list[PriceSuggestion]], list[dict[str, Any]]]:
        """Busca nas lojas em paralelo. Devolve as sugestões por loja (já filtradas) e o chip de cada loja."""
        nucleo = _nucleo(_palavras(query))
        curta = _consulta_curta(query)
        por_loja: dict[str, list[PriceSuggestion]] = {}
        providers: dict[str, dict[str, Any]] = {}

        def _uma(loja: tuple[str, str, str | None]) -> tuple[str, list[PriceSuggestion]]:
            nome = loja[0]
            achados = self._buscar_na_loja(loja, query, nucleo)
            if len(achados) < 2 and curta and curta.lower() != query.lower():
                achados = self._dedupe_suggestions([*achados, *self._buscar_na_loja(loja, curta, nucleo)])
            return nome, achados

        with ThreadPoolExecutor(max_workers=len(LOJAS_VTEX), thread_name_prefix="price-lojas") as executor:
            futures = {executor.submit(_uma, loja): loja[0] for loja in LOJAS_VTEX}
            for future in as_completed(futures):
                nome = futures[future]
                try:
                    _, achados = future.result()
                    por_loja[nome] = achados
                    providers[nome] = {"name": nome, "ok": True, "count": len(achados)}
                except Exception as exc:
                    por_loja[nome] = []
                    providers[nome] = {"name": nome, "ok": False, "error": str(exc)}

        self._manter_os_mais_parecidos(por_loja, nucleo)
        for nome, achados in por_loja.items():
            if providers[nome].get("ok"):
                providers[nome]["count"] = len(achados)
        return por_loja, [providers[loja[0]] for loja in LOJAS_VTEX]

    def _buscar_na_loja(
        self, loja: tuple[str, str, str | None], consulta: str, nucleo: list[str]
    ) -> list[PriceSuggestion]:
        nome, host, uf_loja = loja
        try:
            resp = requests.get(
                _VTEX_BUSCA.format(host=host),
                params={"query": consulta, "count": 12, "locale": "pt-BR", "fuzzy": "auto"},
                headers=self._request_headers(),
                timeout=_VTEX_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise PriceProviderUnavailable(f"{nome} indisponível: {exc}") from exc
        if resp.status_code >= 400:
            raise PriceProviderUnavailable(f"{nome} respondeu HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise PriceProviderUnavailable(f"{nome} não respondeu JSON") from exc
        produtos = data.get("products") if isinstance(data, dict) else None
        achados: list[PriceSuggestion] = []
        for produto in produtos or []:
            if not isinstance(produto, dict):
                continue
            titulo = str(produto.get("productName") or "").strip()
            pontos = _pontos(nucleo, titulo)
            if pontos is None or pontos < min(2, len(nucleo)):
                continue
            preco, vendedor = self._preco_vtex(produto)
            if preco is None:
                continue
            link = str(produto.get("link") or "").strip()
            url = link if link.startswith("http") else (f"https://{host}{link}" if link else None)
            achados.append(
                PriceSuggestion(
                    source=nome,
                    title=titulo,
                    price=preco,
                    currency="BRL",
                    url=url,
                    uf=uf_loja,
                    uf_raw=uf_loja,
                    seller_name=vendedor or nome,
                    seller_identifier=host.replace("www.", ""),
                    seller_state=uf_loja,
                    seller_contact_url=url,
                )
            )
        return achados

    @staticmethod
    def _preco_vtex(produto: dict[str, Any]) -> tuple[float | None, str | None]:
        for item in produto.get("items") or []:
            if not isinstance(item, dict):
                continue
            for vendedor in item.get("sellers") or []:
                if not isinstance(vendedor, dict):
                    continue
                oferta = vendedor.get("commertialOffer") or {}
                try:
                    preco = float(oferta.get("Price") or 0)
                except (TypeError, ValueError):
                    continue
                if preco > 0:
                    return preco, (str(vendedor.get("sellerName") or "").strip() or None)
        try:
            baixo = float(_dig(produto, "priceRange", "sellingPrice", "lowPrice") or 0)
        except (TypeError, ValueError):
            baixo = 0.0
        return (baixo, None) if baixo > 0 else (None, None)

    @staticmethod
    def _manter_os_mais_parecidos(por_loja: dict[str, list[PriceSuggestion]], nucleo: list[str]) -> None:
        """Entre todas as lojas, fica a faixa dos mais parecidos (pontos máximos; a faixa de baixo só entra se a de
        cima tiver menos de 3): "Lâmina 9mm" não entra na mediana quando há "Lâmina 18mm"."""
        pontos = {id(s): (_pontos(nucleo, s.title) or 0) for lista in por_loja.values() for s in lista}
        if not pontos:
            return
        maximo = max(pontos.values())
        corte = maximo if sum(1 for p in pontos.values() if p >= maximo) >= 3 else maximo - 1
        corte = max(corte, min(2, len(nucleo)))
        for nome, lista in por_loja.items():
            mantidos = [s for s in lista if pontos[id(s)] >= corte]
            mantidos.sort(key=lambda s: -pontos[id(s)])
            por_loja[nome] = mantidos[:_POR_LOJA]

    @staticmethod
    def _intercalar(por_loja: dict[str, list[PriceSuggestion]], uf: str | None) -> list[PriceSuggestion]:
        """Uma de cada loja por vez, as lojas da UF pedida primeiro."""
        ordem = [loja[0] for loja in LOJAS_VTEX]
        if uf:
            ordem.sort(key=lambda nome: 0 if next((l[2] for l in LOJAS_VTEX if l[0] == nome), None) == uf else 1)
        filas = [list(por_loja.get(nome) or []) for nome in ordem]
        saida: list[PriceSuggestion] = []
        for i in range(max((len(f) for f in filas), default=0)):
            for fila in filas:
                if i < len(fila):
                    saida.append(fila[i])
        return saida

    # ------------------------------------------------------------------ Mercado Livre (só com token)

    def _fetch_mercado_livre(self, *, query: str, uf: str | None, limit: int) -> list[PriceSuggestion]:
        headers = self._request_headers()
        token = self._mercado_livre_access_token()
        if token:
            headers = {**headers, "Authorization": f"Bearer {token}"}
        try:
            url = "https://api.mercadolibre.com/sites/MLB/search"
            resp = requests.get(
                url,
                params={"q": query, "limit": limit},
                headers=headers,
                timeout=6,
            )
            if resp.status_code in {401, 403}:
                if token:
                    raise PriceProviderUnavailable("MercadoLivre recusou o token configurado.")
                raise PriceProviderUnavailable("MercadoLivre bloqueou consultas anonimas no momento.")
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            results = data.get("results") or []
            if not isinstance(results, list):
                return []
            parsed = self._parse_mercado_livre_api_results(results)
        except PriceProviderUnavailable:
            raise
        except requests.RequestException as exc:
            raise PriceProviderUnavailable(f"MercadoLivre indisponivel: {exc}") from exc

        if uf:
            matches = [s for s in parsed if s.uf == uf]
            if len(matches) >= 5:
                return matches[:limit]
        return parsed[:limit]

    def _dedupe_suggestions(self, suggestions: list[PriceSuggestion]) -> list[PriceSuggestion]:
        seen: set[tuple[str, str, int]] = set()
        deduped: list[PriceSuggestion] = []
        for suggestion in suggestions:
            key = (
                re.sub(r"\s+", " ", suggestion.title.lower()).strip(),
                str(suggestion.url or "").split("?", 1)[0].lower(),
                int(round(float(suggestion.price or 0) * 100)),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(suggestion)
        return deduped

    def _parse_mercado_livre_api_results(self, results: list[dict[str, Any]]) -> list[PriceSuggestion]:
        parsed: list[PriceSuggestion] = []
        for r in results:
            if not isinstance(r, dict):
                continue
            price = r.get("price")
            try:
                price_f = float(price)
            except (TypeError, ValueError):
                continue
            if price_f <= 0:
                continue

            title = str(r.get("title") or "").strip()
            permalink = r.get("permalink")
            url_item = str(permalink).strip() if permalink else None
            currency = str(r.get("currency_id") or "BRL").strip() or "BRL"

            uf_raw = (
                _dig(r, "seller_address", "state", "id")
                or _dig(r, "seller_address", "state_id")
                or _dig(r, "address", "state_id")
                or _dig(r, "address", "state", "id")
            )
            uf_item = _normalize_uf(uf_raw)
            seller_id = r.get("seller_id") or _dig(r, "seller", "id")
            seller_name = _dig(r, "seller", "nickname") or r.get("official_store_name")
            seller_city = _dig(r, "seller_address", "city", "name") or _dig(r, "address", "city_name")
            seller_state = (
                _dig(r, "seller_address", "state", "name")
                or _dig(r, "address", "state_name")
                or uf_item
            )
            parsed.append(
                PriceSuggestion(
                    source="Mercado Livre",
                    title=title or "(sem título)",
                    price=price_f,
                    currency=currency,
                    url=url_item,
                    uf=uf_item,
                    uf_raw=str(uf_raw) if uf_raw else None,
                    seller_name=str(seller_name).strip() if seller_name else None,
                    seller_identifier=str(seller_id).strip() if seller_id else None,
                    seller_city=str(seller_city).strip() if seller_city else None,
                    seller_state=str(seller_state).strip() if seller_state else None,
                    seller_contact_url=url_item,
                )
            )
        return parsed


price_suggestion_service = PriceSuggestionService()
