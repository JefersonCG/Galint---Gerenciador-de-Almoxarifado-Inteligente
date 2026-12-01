"""Entrar no GALINT pelo navegador com o app, por QR (01/12/2026).

Pedido do usuário: "quero que o GALINT faça login via web igual ao Pipocas, por QR Code" (pipoca/acesso_celular.py).
Escolha dele: pelo endereço publicado (galint-almoxarifado.com.br) só entra pelo QR; na rede local, QR ou matrícula e
senha.

- A tela de login mostra o QR e um número. No app, "💻 Entrar no computador" lê o QR; a pessoa toca no mesmo número
  entre três (contra o golpe de mandar o QR de outra tela) e confirma com a digital do celular; o navegador que mostrou
  o QR entra com o usuário do app.
- O QR vale 2 minutos e uma vez. O código vai para o banco só como hash, e o navegador guarda um segredo próprio na
  sessão: o QR fotografado por outra pessoa não abre o GALINT no navegador dela.
- Diferença do Pipocas: lá a digital assina um desafio com a chave do celular cadastrado; aqui o app pede a digital
  (ou a senha do celular) antes de confirmar, e o servidor confere o token do app (quem está logado nele).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from ..extensions import db
from ..models import QrLogin, Usuario
from ..utils.time_service import TimeService

VALIDADE = timedelta(minutes=2)
PREFIXO = "GALINT-ENTRAR:"


class QrInvalido(Exception):
    def __init__(self, codigo: str, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.codigo, self.mensagem, self.status = codigo, mensagem, status


def _hash(valor: str) -> str:
    return hashlib.sha256(str(valor or "").encode("utf-8")).hexdigest()


def _numero_novo() -> int:
    return 10 + secrets.randbelow(90)


def navegador_legivel(user_agent: str | None) -> str:
    """"Edge no Windows", "Chrome no Android"..., para o app mostrar qual computador vai entrar."""
    ua = str(user_agent or "")
    nome = next((n for chave, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                    ("Safari/", "Safari")) if chave in ua), "Navegador")
    sistema = next((s for chave, s in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                       ("Mac OS", "Mac"), ("Linux", "Linux")) if chave in ua), "")
    return f"{nome} no {sistema}" if sistema else nome


def novo_qr(navegador: str, ip: str):
    """O QR da tela de login: devolve (registro, texto do QR, segredo do navegador)."""
    agora = TimeService.now_db()
    QrLogin.query.filter(QrLogin.expires_at < agora - timedelta(hours=1)).delete(synchronize_session=False)
    codigo, segredo = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    registro = QrLogin(codigo_hash=_hash(codigo), segredo_hash=_hash(segredo), numero=_numero_novo(), status="aguardando",
                       navegador=(navegador or "")[:160], ip=(ip or "")[:64], created_at=agora, expires_at=agora + VALIDADE)
    db.session.add(registro)
    db.session.commit()
    return registro, PREFIXO + codigo, segredo


def do_navegador(registro_id, segredo) -> QrLogin | None:
    """O QR deste navegador (o segredo da sessão confere), ou None."""
    if type(registro_id) is not int:
        return None
    registro = db.session.get(QrLogin, registro_id)
    if registro is None or not hmac.compare_digest(registro.segredo_hash, _hash(segredo)):
        return None
    if registro.status in ("aguardando", "lido") and registro.expires_at < TimeService.now_db():
        registro.status = "vencido"
        db.session.commit()
    return registro


def entrar(registro: QrLogin | None) -> Usuario | None:
    """O navegador entra: o QR aprovado vira usado (uma vez só) e devolve o usuário, ou None."""
    if registro is None or registro.status != "aprovado" or not registro.matricula:
        return None
    if registro.expires_at < TimeService.now_db() - timedelta(minutes=1):
        return None
    usuario = db.session.get(Usuario, registro.matricula)
    if usuario is None:
        return None
    registro.status, registro.used_at = "usado", TimeService.now_db()
    db.session.commit()
    return usuario


def _pelo_texto(texto) -> QrLogin | None:
    codigo = str(texto or "").strip()
    if codigo.startswith(PREFIXO):
        codigo = codigo[len(PREFIXO):]
    if not codigo or len(codigo) > 64:
        return None
    return QrLogin.query.filter_by(codigo_hash=_hash(codigo)).first()


def ler_qr(texto, usuario: Usuario) -> dict:
    """O app leu o QR: o pedido fica com esta pessoa, e o app recebe o computador e três números (um é o da tela)."""
    registro = _pelo_texto(texto)
    if registro is None:
        raise QrInvalido("qr_invalido", "Este QR não é de entrada no GALINT. Abra o login no computador e leia de novo.")
    if registro.expires_at < TimeService.now_db() or registro.status not in ("aguardando", "lido"):
        raise QrInvalido("qr_vencido", "Este QR já venceu ou já foi usado. Atualize a tela de login do computador.")
    if registro.status == "lido" and registro.lido_por != usuario.matricula:
        raise QrInvalido("qr_em_uso", "Outro celular já leu este QR. Atualize a tela de login do computador.", 409)
    registro.status, registro.lido_por = "lido", usuario.matricula
    db.session.commit()
    opcoes = {registro.numero}
    while len(opcoes) < 3:
        opcoes.add(_numero_novo())
    opcoes = sorted(opcoes, key=lambda _n: secrets.randbelow(1000))
    return {"computador": registro.navegador or "Navegador", "ip": registro.ip or "", "opcoes": opcoes,
            "expira_em": registro.expires_at.isoformat()}


def confirmar_qr(texto, usuario: Usuario, numero) -> QrLogin:
    """O número que a pessoa tocou (depois da digital no app): confere e libera o navegador. Errar o número cancela
    este QR (o computador mostra um novo)."""
    registro = _pelo_texto(texto)
    if registro is None or registro.status != "lido" or registro.lido_por != usuario.matricula:
        raise QrInvalido("qr_invalido", "Leia o QR do computador de novo.")
    if registro.expires_at < TimeService.now_db():
        registro.status = "vencido"
        db.session.commit()
        raise QrInvalido("qr_vencido", "Este QR venceu. Atualize a tela de login do computador e leia de novo.")
    if type(numero) is not int or numero != registro.numero:
        registro.status = "recusado"
        db.session.commit()
        raise QrInvalido("numero_errado", "O número não confere com o da tela do computador. Por segurança, este QR foi "
                         "cancelado: o computador mostra um novo.", 403)
    registro.status, registro.matricula, registro.approved_at = "aprovado", usuario.matricula, TimeService.now_db()
    db.session.commit()
    return registro
