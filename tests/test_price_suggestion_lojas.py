"""Preço de reposição pelas lojas (08/12/2026).

Erro que originou: no modal "Buscar preço de reposição" as quatro fontes falhavam (MercadoLivre em vermelho,
MercadoLivre Web, Telhanorte e BuscaWeb com 0). A API do Mercado Livre passou a exigir token (403), a lista do Mercado
Livre e o DuckDuckGo respondem com bloqueio de robô, e a rota antiga da Telhanorte só achava o nome exato. As fontes
agora são a busca pública (VTEX) de cinco lojas. Sem internet: requests.get é trocado por respostas montadas aqui.
"""

from __future__ import annotations

import pytest

from galint_flask.services import price_suggestion_service as modulo
from galint_flask.services.price_suggestion_service import PriceSuggestionService, _nucleo, _palavras, _pontos


class _Resposta:
    def __init__(self, data, status=200):
        self._data = data
        self.status_code = status

    def json(self):
        return self._data


def _produto(nome, preco, link="/produto/p"):
    return {
        "productName": nome,
        "link": link,
        "items": [{"sellers": [{"sellerName": "Loja", "commertialOffer": {"Price": preco, "AvailableQuantity": 10}}]}],
    }


def _nucleo_de(texto):
    return _nucleo(_palavras(texto))


def test_parecido_aceita_lamina_e_recusa_outras_coisas():
    nucleo = _nucleo_de("LÂMINA DE ESTILHETE 18mm FERTAK TOOLS")
    assert _pontos(nucleo, "Lâmina Para Estilete 18x100mm 10 Peças") >= 3
    assert _pontos(nucleo, "Lâmina para estilete 18mm com 10 peças KS06R Starrett") >= 3
    assert _pontos(nucleo, "Fita crepe Sleeve 18mm x 50 metros Norton") is None
    assert _pontos(nucleo, "Estilete Largo Starrett KUS045-S com Lâmina de 18mm") is None


def test_medida_do_item_e_obrigatoria():
    nucleo = _nucleo_de("LUMINARIA LED 300W")
    assert _pontos(nucleo, "Luminária Led Tulum 10W 3000K Branca GMH") is None
    assert _pontos(nucleo, "Refletor LED 300W Bivolt IP65") is None  # não é luminária
    assert _pontos(nucleo, "Luminária LED Pública 300 W IP66") == 3
    assert _pontos(_nucleo_de("FITA ISOLANTE SCOTCH 20M"), "Fita Isolante Scoth 33+ 19mm 20 Metros 3M") == 4
    assert _pontos(_nucleo_de("CABO FLEXIVEL 2,5MM"), "Cabo Flexível 2.5mm 100M 750V Azul") == 3


def test_busca_nas_lojas_sem_mercado_livre_sem_token(monkeypatch):
    for chave in ("MERCADO_LIVRE_ACCESS_TOKEN", "MERCADOLIVRE_ACCESS_TOKEN", "MELI_ACCESS_TOKEN", "ML_ACCESS_TOKEN"):
        monkeypatch.delenv(chave, raising=False)
    pedidos = []

    def falso_get(url, params=None, headers=None, timeout=None):
        assert "mercadolibre" not in url and "duckduckgo" not in url and "mercadolivre" not in url
        host = url.split("/")[2]
        pedidos.append((host, params["query"]))
        if host == "www.amoedo.com.br":
            # a busca da loja exige todas as palavras: o nome inteiro com a marca não acha nada, o curto acha
            if params["query"] == "LÂMINA ESTILHETE 18mm":
                return _Resposta({"products": [_produto("Lâmina para Estilete 18mm 10 un Vonder", 7.0)]})
            return _Resposta({"products": []})
        if host == "www.casaevideo.com.br":
            return _Resposta({"products": [
                _produto("Lâmina Para Estilete 18x100mm 10 Peças Fertak 4207", 5.9, "/lamina-fertak/p"),
                _produto("Fita crepe 18mm x 50m", 4.9),
            ]})
        if host == "www.obramax.com.br":
            return _Resposta({"products": [_produto("Lâmina para Estilete 18mm com 10 Lâminas Sparta", 3.89)]})
        if host == "www.telhanorte.com.br":
            return _Resposta({"error": "x"}, status=503)
        return _Resposta({"products": [_produto("Estilete Largo com Lâmina de 18mm", 31.9)]})

    monkeypatch.setattr(modulo.requests, "get", falso_get)
    dados = PriceSuggestionService().get_replacement_suggestions(
        query="LÂMINA DE ESTILHETE 18mm FERTAK TOOLS", uf="RJ", limit=20
    )

    chips = {p["name"]: p for p in dados["providers"]}
    assert list(chips) == ["Amoedo", "Casa&Video", "Obramax", "Telhanorte", "Tumelero"]
    assert chips["Amoedo"]["count"] == 1 and chips["Casa&Video"]["count"] == 1 and chips["Obramax"]["count"] == 1
    assert chips["Telhanorte"]["ok"] is False and "503" in chips["Telhanorte"]["error"]
    assert chips["Tumelero"]["count"] == 0
    assert ("www.amoedo.com.br", "LÂMINA ESTILHETE 18mm") in pedidos

    titulos = [s["title"] for s in dados["suggestions"]]
    assert "Fita crepe 18mm x 50m" not in titulos
    # lojas do RJ primeiro
    assert [s["source"] for s in dados["suggestions"]][:2] == ["Amoedo", "Casa&Video"]
    assert dados["suggestions"][1]["url"] == "https://www.casaevideo.com.br/lamina-fertak/p"
    assert dados["stats"]["count"] == 3 and dados["stats"]["median"] == pytest.approx(5.9)


def test_sem_resultado_fica_guardado_so_5_minutos(monkeypatch):
    monkeypatch.setattr(modulo.requests, "get", lambda *a, **k: _Resposta({"products": []}))
    servico = PriceSuggestionService()
    servico.get_replacement_suggestions(query="LUMINARIA LED 300W", uf="RJ", limit=20)
    validade = next(iter(servico._cache.values()))[0]
    assert validade - modulo.time.time() <= 300 + 1
