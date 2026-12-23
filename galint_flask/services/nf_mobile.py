"""Ler NF pelo app (2.9.0, 02/12/2026).

Pedido do usuário: "que a conferência do apk possa ler, identificar e cadastrar NF via chave de acesso ... bem
estruturado e de uso simples e preciso. quero também que o apk possa pegar o pdf no android e enviar para 'LER NF' e o
'LER NF' já rode e confira e retorne os itens contidos na NF e pelo APK mesmo após o cadastro dos itens e finalizado
possamos depois em pré-cadastrados colocar a foto". Respostas dele: etapas 1 e 2 (chave, PDF, foto e o scanner de
documento), sem certificado A1 por enquanto (os itens vêm do PDF/foto pelo Ler NF, não da SEFAZ), e pode usar quem é
administrador ou tem "Pode alterar o estoque".

O motor é o mesmo do Ler NF do site (services/nf_leitura_service.py e nf_ocr.py): aqui só o que o app precisa.
- identificar_chave: a chave (código de barras do DANFE, QR da NFC-e ou digitada) é conferida pelo dígito
  verificador; dela saem UF, mês, CNPJ do emitente, modelo, série e número. Diz se a NF já consta no GALINT e se já
  está no Ler NF.
- leitura_para_o_app: a leitura em JSON (cabeçalho, itens com as sugestões de item do GALINT), conferindo antes se a
  NF entrou por outro caminho (como faz a página Conferir do site).
- lancar_pelo_app: as linhas conferidas no app viram o mesmo lançamento do site (itens novos no pré-cadastro).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..models import DocumentoEntradaEstoque, FinanceLedgerEntry, NFLeitura
from . import nf_leitura_service as leitura
from . import nf_ocr
from .embalagem_na_nf import por_embalagem_na_descricao
from .nome_na_nf import nome_na_nf

_44_DIGITOS = re.compile(r"(?<!\d)(\d{44})(?!\d)")


def pode_ler_nf(user: Any) -> bool:
    """Administrador ou quem tem "Pode alterar o estoque" (resposta do usuário em 02/12/2026)."""
    if user is None:
        return False
    return bool(getattr(user, "is_admin", 0)) or bool(getattr(user, "pode_ajustar_estoque", 0))


def pode_enviar_nf(user: Any) -> bool:
    """Upload NFs pelo app (09/12/2026): quem lê NF e quem tem "Pode enviar NF" (o mesmo do Upload NF do site)."""
    return pode_ler_nf(user) or bool(getattr(user, "pode_enviar_nf", 0) if user is not None else 0)


# Uploads NFs pelo app (09/12/2026). Pedido do usuário: "coloca o upload NFs no apk!". A mesma fila da página Uploads
# NFs do site (views/nf_leitura.py): lendo, pronta para conferir, erro e repetida; a NF que já tínhamos (arquivo
# guardado) aparece por 7 dias dizendo qual é.
SITUACOES_UPLOAD = {
    "lendo": "LENDO",
    "lida": "PRONTA PARA CONFERIR",
    "erro": "ERRO",
    "duplicada": "JÁ CONSTA NO SISTEMA",
    "arquivada": "JÁ TEMOS",
}


def uploads_para_o_app(*, limite: int = 100, dias_ja_temos: int = 7) -> list[dict[str, Any]]:
    from datetime import timedelta

    from ..models import Usuario
    from ..utils.time_service import TimeService

    desde = TimeService.now_db() - timedelta(days=dias_ja_temos)
    readings = leitura.listar_leituras(limite, status=("lendo", "lida", "erro", "duplicada"), arquivadas_desde=desde)
    na_fila = sorted(reading.id for reading in readings if reading.status == "lendo")
    matriculas = {str(reading.criado_por) for reading in readings if reading.criado_por}
    nomes = {u.matricula: u.nome for u in Usuario.query.filter(Usuario.matricula.in_(matriculas)).all()} if matriculas else {}
    saida: list[dict[str, Any]] = []
    for reading in readings:
        resultado = leitura.load_result(reading) or {}
        ja_lancada = resultado.get("ja_lancada") or {}
        numero = str(reading.numero_documento or "").strip()
        saida.append({
            "id": reading.id,
            "status": reading.status,
            "situacao": SITUACOES_UPLOAD.get(reading.status, str(reading.status or "").upper()),
            "fila": (na_fila.index(reading.id) + 1) if reading.id in na_fila else None,
            "numero": numero or None,
            "modelo": (resultado.get("cabecalho") or {}).get("modelo"),
            "arquivo": reading.arquivo_nome,
            "fornecedor": reading.fornecedor_nome,
            "total": float(reading.valor_total) if reading.valor_total is not None else None,
            "itens": len(resultado.get("itens") or []) if reading.status in ("lida", "arquivada") else None,
            "ja_temos": (ja_lancada.get("numero") or numero or None) if (ja_lancada or reading.status == "arquivada") else None,
            "parecidas": [f"{str(doc.get('tipo') or '').upper()} {doc.get('numero') or ''}".strip() for doc in resultado.get("parecidas") or []],
            "mensagem": reading.mensagem if reading.status in ("erro", "duplicada") else None,
            "enviado_por": nomes.get(str(reading.criado_por or "")),
            "quando": reading.criado_em.strftime("%d/%m %H:%M") if reading.criado_em else "",
        })
    return saida


def extrair_chave(texto: Any) -> str | None:
    """A chave de 44 dígitos que vale (dígito verificador certo): do código de barras do DANFE (só a chave), do QR
    da NFC-e (endereço da SEFAZ com ?p=CHAVE|2|1|...) ou digitada com espaços e pontos."""
    bruto = str(texto or "")
    for candidata in _44_DIGITOS.findall(bruto):
        if nf_ocr.is_valid_access_key(candidata):
            return candidata
    digitos = re.sub(r"\D", "", bruto)
    if 44 <= len(digitos) <= 50:  # digitada com algum número a mais no começo ou no fim
        for inicio in range(len(digitos) - 43):
            janela = digitos[inicio:inicio + 44]
            if nf_ocr.is_valid_access_key(janela):
                return janela
    return None


def _cnpj_formatado(cnpj: str) -> str:
    d = re.sub(r"\D", "", cnpj or "")
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else d


def _data_iso(valor: Any) -> str | None:
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor)[:10] if valor else None


def identificar_chave(texto: Any) -> dict[str, Any]:
    chave = extrair_chave(texto)
    if chave is None:
        raise ValueError("Chave de acesso inválida: confira os 44 números.")
    info = nf_ocr.describe_access_key(chave)
    fornecedor = leitura._supplier_by_cnpj(info["cnpj_emitente"])
    info["cnpj"] = _cnpj_formatado(info["cnpj_emitente"])
    info["fornecedor"] = fornecedor.nome_exibicao() if fornecedor is not None else None

    documento = DocumentoEntradaEstoque.query.filter(DocumentoEntradaEstoque.chave_acesso == chave).first()
    if documento is None:
        documento = leitura._existing_document({"numero": info["numero"]}, fornecedor)
    if documento is not None:
        info["ja_consta"] = {
            "numero": documento.numero_documento,
            "tipo": (documento.tipo_documento or "nf").upper(),
            "data": _data_iso(documento.data_recebimento or documento.data_emissao),
            "tem_arquivo": leitura._documento_com_arquivo(chave) is not None,
        }
    else:
        lancamento = FinanceLedgerEntry.query.filter(FinanceLedgerEntry.chave_acesso == chave).first()
        if lancamento is not None:
            info["ja_consta"] = {
                "numero": lancamento.numero_documento or info["numero"],
                "tipo": (lancamento.tipo_documento or "nf").upper(),
                "data": _data_iso(lancamento.data_recebimento_documento or lancamento.data_emissao_documento),
                "tem_arquivo": False,
            }

    # Já no Ler NF (lendo ou esperando conferência): o app abre essa leitura em vez de pedir o arquivo de novo.
    info["leitura"] = None
    for reading in NFLeitura.query.filter(NFLeitura.status.in_(("lendo", "lida"))).order_by(NFLeitura.id.desc()).limit(80):
        if re.sub(r"\D", "", str((leitura.load_result(reading).get("cabecalho") or {}).get("chave") or "")) == chave:
            info["leitura"] = {"id": reading.id, "status": reading.status}
            break
    return info


def _numero(valor: Any) -> float | None:
    try:
        return float(valor) if valor not in (None, "") else None
    except (TypeError, ValueError):
        return None


def leitura_para_o_app(reading: NFLeitura) -> dict[str, Any]:
    if reading.status == "lida":
        leitura.verificar_nf_existente(reading)  # a NF pode ter entrado por outro caminho depois da leitura
    saida: dict[str, Any] = {
        "id": reading.id,
        "status": reading.status,
        "arquivo": reading.arquivo_nome,
        "mensagem": reading.mensagem or "",
    }
    if reading.status == "arquivada":
        saida["mensagem"] = f"NF {reading.numero_documento or ''} já está no GALINT: o arquivo ficou guardado como NF física.".replace("NF  ", "NF ")
    if reading.status == "lendo":
        fila = sorted(r.id for r in NFLeitura.query.filter(NFLeitura.status == "lendo").all())
        saida["fila"] = fila.index(reading.id) + 1 if reading.id in fila else 1
    if reading.status != "lida":
        return saida

    result = leitura.load_result(reading)
    header = leitura._header_with_file_number(result.get("cabecalho") or {}, reading.arquivo_nome)
    lancadas = set(result.get("lancamento", {}).get("linhas", []))
    saida["cabecalho"] = {
        "numero": str(header.get("numero") or ""),
        "serie": str(header.get("serie") or ""),
        "chave": re.sub(r"\D", "", str(header.get("chave") or "")),
        "cnpj": _cnpj_formatado(str(header.get("cnpj_emitente") or "")),
        "emitente": header.get("emitente") or ((result.get("fornecedor") or {}).get("nome")) or "",
        "data_emissao": _data_iso(header.get("data_emissao")),
        "valor_total": _numero(header.get("valor_total") or header.get("valor_produtos")),
    }
    itens = []
    for item in result.get("itens", []):
        n = int(item.get("n") or 0)
        descricao_nf = str(item.get("descricao") or "")
        itens.append({
            "n": n,
            "codigo_fornecedor": str(item.get("codigo") or ""),
            "descricao": nome_na_nf(descricao_nf) or descricao_nf,
            "descricao_nf": descricao_nf,
            "unidade": str(item.get("unidade") or ""),
            "quantidade": _numero(item.get("quantidade")),
            "valor_unitario": _numero(item.get("valor_unitario")),
            "valor_total": _numero(item.get("valor_total")),
            # "500PC", "C/100" (23/12/2026): o lançamento converte sozinho em item sem embalagem (nf_leitura_service).
            "por_embalagem": por_embalagem_na_descricao(descricao_nf),
            "acao": str(item.get("acao") or "novo"),
            "sugestoes": [
                {"codigo": s.get("codigo"), "descricao": s.get("descricao"), "marca": s.get("marca") or "",
                 "unidade": s.get("unidade") or "", "score": s.get("score")}
                for s in (item.get("sugestoes") or [])[:3]
            ],
            "lancado": n in lancadas,
        })
    saida["itens"] = itens
    return saida


def lancar_pelo_app(reading: NFLeitura, dados: dict[str, Any], *, usuario: str | None, usuario_nome: str | None) -> dict[str, Any]:
    """Mesmo lançamento da página Conferir do site. `dados`: cabeçalho conferido e uma linha por item
    ({n, incluir, acao: "novo" | código do item do GALINT, quantidade, valor_unitario, descricao})."""
    result = leitura.load_result(reading)
    cabecalho = (result.get("cabecalho") or {})

    def data(campo: str) -> date | None:
        try:
            return date.fromisoformat(str(dados.get(campo) or "")[:10]) if dados.get(campo) else None
        except ValueError:
            return None

    header = {
        "numero": str(dados.get("numero") or cabecalho.get("numero") or "").strip(),
        "chave": str(dados.get("chave") or cabecalho.get("chave") or "").strip(),
        "cnpj": str(dados.get("cnpj") or cabecalho.get("cnpj_emitente") or "").strip(),
        "fornecedor": str(dados.get("fornecedor") or cabecalho.get("emitente") or "").strip(),
        "data_emissao": data("data_emissao") or (date.fromisoformat(cabecalho["data_emissao"][:10]) if cabecalho.get("data_emissao") else None),
        "data_recebimento": data("data_recebimento") or date.today(),
    }
    enviadas = {int(linha.get("n") or 0): linha for linha in (dados.get("linhas") or []) if isinstance(linha, dict)}
    lines = []
    for item in result.get("itens", []):
        n = int(item.get("n") or 0)
        enviada = enviadas.get(n) or {}
        acao = str(enviada.get("acao") or "novo").strip()
        descricao_nf = item.get("descricao")
        lines.append({
            "n": n,
            "incluir": bool(enviada.get("incluir")),
            "acao": "novo" if acao == "novo" else "existente",
            "codigo_item": None if acao == "novo" else acao,
            "descricao": str(enviada.get("descricao") or "").strip() or nome_na_nf(descricao_nf) or descricao_nf,
            "descricao_nf": descricao_nf,
            "unidade_nf": item.get("unidade"),
            "quantidade": _numero(enviada.get("quantidade")) or 0,
            "valor_unitario": _numero(enviada.get("valor_unitario")),
            "codigo_fornecedor": item.get("codigo"),
            "movimento_existente": None,
        })
    feito = leitura.lancar_leitura(reading, header, lines, usuario=usuario, usuario_nome=usuario_nome)
    return {
        "numero": feito["numero"],
        "novos": list(feito["novos"]),
        "existentes": list(feito["existentes"]),
        "documentados": list(feito.get("documentados") or []),
        "avisos": list(feito["avisos"]),
    }
