"""Primeiro acesso de uma empresa nova (21/12/2026, Etapa 1 de levar o GALINT a qualquer empresa).

Erro que originou: com o banco vazio (banco embarcado, banco_embarcado.py) ninguém conseguia entrar. O único caminho era
a conta "Administrador" (0000000000000) que o login recriava sozinho com uma senha fixa escrita no código: qualquer
pessoa que lesse o código entrava como administrador de qualquer instalação. O login deixou de recriar essa conta; a
empresa nova cria o próprio administrador aqui.

Regras:
- só vale enquanto a tabela de usuários estiver vazia (nem cadastro excluído conta como vazio);
- nunca pelo endereço publicado na internet e só de um computador da rede local;
- empresa primeiro, administrador depois: se o cadastro falhar, a tela continua valendo para tentar de novo;
- depois do primeiro administrador a tela some para sempre (404). Quem já tem dados nunca a vê.
"""
from __future__ import annotations

import ipaddress
import threading

from flask import current_app, request

from ..extensions import db
from ..models import Usuario
from .config_service import ConfigService
from .nfe_distribution_service import _valid_cnpj
from .users import UserPayload, user_service

SENHA_MINIMA = 8
_TRAVA = threading.Lock()


class PrimeiroAcessoErro(ValueError):
    """Dado recusado na tela de primeiro acesso (mensagem pronta para mostrar)."""


def _da_rede_local() -> bool:
    try:
        endereco = ipaddress.ip_address((request.remote_addr or "").strip())
    except ValueError:
        return False
    return endereco.is_loopback or endereco.is_private


def liberado() -> bool:
    if current_app.config.get("GALINT_PUBLICO"):
        return False
    if not _da_rede_local():
        return False
    return db.session.query(Usuario.matricula).limit(1).first() is None


def _texto(valor: str | None) -> str:
    return " ".join((valor or "").split()).upper()


def criar(*, empresa: str, cnpj: str, nome: str, senha: str, confirmacao: str) -> Usuario:
    empresa, nome = _texto(empresa), _texto(nome)
    digitos = "".join(c for c in (cnpj or "") if c.isdigit())
    if not empresa:
        raise PrimeiroAcessoErro("INFORME O NOME DA EMPRESA.")
    if len(empresa) > 200:
        raise PrimeiroAcessoErro("NOME DA EMPRESA MUITO LONGO.")
    if digitos and not _valid_cnpj(digitos):
        raise PrimeiroAcessoErro("CNPJ INVÁLIDO.")
    if not nome:
        raise PrimeiroAcessoErro("INFORME O NOME DO ADMINISTRADOR.")
    if len(senha or "") < SENHA_MINIMA:
        raise PrimeiroAcessoErro(f"A SENHA PRECISA DE {SENHA_MINIMA} CARACTERES OU MAIS.")
    if senha != confirmacao:
        raise PrimeiroAcessoErro("AS SENHAS NÃO CONFEREM.")

    with _TRAVA:
        if db.session.query(Usuario.matricula).limit(1).first() is not None:
            raise PrimeiroAcessoErro("O PRIMEIRO ACESSO JÁ FOI FEITO.")
        cnpj_formatado = (
            f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}" if digitos else None
        )
        ConfigService.update_empresa_config({"nome_empresa": empresa, "nome_fantasia": empresa, "cnpj": cnpj_formatado})
        matricula = user_service.create_user(
            UserPayload(
                matricula=None,
                nome=nome,
                setor="ALMOXARIFADO",
                cargo="ADMINISTRADOR",
                senha=senha,
                is_admin=True,
                is_standard=True,
                pode_ajustar_estoque=True,
            )
        )
        ConfigService.marcar_setup_completo()
    return db.session.get(Usuario, matricula)
