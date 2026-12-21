"""Banco embarcado (21/12/2026): o GALINT liga o próprio PostgreSQL, como o MariaDB do PDV do MultiPlus+.

Garantias que estes testes seguram:
- sem GALINT_BANCO_EMBARCADO=1 nada muda (o banco do .env continua valendo);
- com a marca, as três variáveis do banco apontam só para o embarcado (o banco do .env não é usado nem por engano);
- a primeira partida cria a pasta com senha sorteada, porta própria e só conexão do próprio computador;
- se já estiver ligado, só reaproveita; pasta com arquivos estranhos não é mexida;
- pasta sincronizada (OneDrive) é recusada;
- o zip oficial só é extraído se o tamanho e o SHA-256 baterem com o manifesto, e só bin, lib e share.
O último teste liga um PostgreSQL de verdade numa pasta temporária e porta sorteada (pula sem os programas).
"""
from __future__ import annotations

import hashlib
import json
import socket
import zipfile
from pathlib import Path

import pytest

from galint_flask import banco_embarcado as be


PRODUCAO = "postgresql://postgres:x@localhost:5432/galint_db"


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _config(tmp_path: Path, **extra) -> be.ConfigBancoEmbarcado:
    programas = tmp_path / "pgsql"
    (programas / "bin").mkdir(parents=True)
    for nome in ("pg_ctl", "initdb"):
        be.ConfigBancoEmbarcado(programas, tmp_path).programa(nome).write_bytes(b"")
    extra.setdefault("porta", _porta_livre())  # porta sorteada: não depende de a 5433 estar livre neste PC
    return be.ConfigBancoEmbarcado(pasta_programas=programas, pasta_base=tmp_path / "banco", **extra)


class _PostgresDeMentira:
    """Faz o papel do initdb e do pg_ctl e registra o que foi pedido."""

    def __init__(self, config: be.ConfigBancoEmbarcado, *, ligado: bool = False) -> None:
        self.config = config
        self.ligado = ligado
        self.chamadas: list[list[str]] = []
        self.senha_lida: str | None = None

    def __call__(self, cmd, **kwargs):
        assert kwargs["stdout"] is not None and kwargs["stdout"] is kwargs["stderr"]  # nunca pipe
        self.chamadas.append(cmd)
        programa, *args = cmd
        if Path(programa).stem == "initdb":
            pwfile = next(a for a in args if a.startswith("--pwfile="))[len("--pwfile="):]
            self.senha_lida = Path(pwfile).read_text(encoding="utf-8")
            self.config.dados.mkdir(parents=True)
            (self.config.dados / "PG_VERSION").write_text("16")
            return 0
        acao = args[0]
        if acao == "status":
            return 0 if self.ligado else 3
        if acao == "start":
            self.ligado = True
            return 0
        if acao == "stop":
            self.ligado = False
            return 0
        raise AssertionError(cmd)


class _ConexaoDeMentira:
    def __init__(self) -> None:
        self.sql: list[str] = []
        self.autocommit = False
        self.kwargs = {}

    def cursor(self):
        return self

    def execute(self, comando, args=None):
        self.sql.append(comando if isinstance(comando, str) else repr(comando))

    def fetchone(self):
        return None

    def close(self):
        pass


def test_sem_a_marca_nada_muda():
    env = {"GALINT_DATABASE_URI": PRODUCAO, "DATABASE_URL": PRODUCAO}
    assert be.aplicar_no_ambiente(env) is None
    assert env == {"GALINT_DATABASE_URI": PRODUCAO, "DATABASE_URL": PRODUCAO}


def test_com_a_marca_o_banco_do_env_deixa_de_valer(monkeypatch):
    monkeypatch.setattr(be.BancoEmbarcado, "ligar", lambda self: "postgresql://galint:s@127.0.0.1:5433/galint")
    env = {
        "GALINT_BANCO_EMBARCADO": "1",
        "GALINT_DATABASE_URI": PRODUCAO,
        "DATABASE_URL": PRODUCAO,
        "SQLALCHEMY_DATABASE_URI": PRODUCAO,
        "LOCALAPPDATA": "C:/x",
    }
    be.aplicar_no_ambiente(env)
    for chave in be.CHAVES_DO_BANCO:
        assert env[chave] == "postgresql://galint:s@127.0.0.1:5433/galint"
    assert "galint_db" not in json.dumps(env) and ":5432" not in json.dumps(env)


def test_primeira_partida_cria_pasta_com_senha_sorteada_e_porta_propria(tmp_path):
    config = _config(tmp_path)
    falso = _PostgresDeMentira(config)
    conexao = _ConexaoDeMentira()

    def conectar(**kwargs):
        conexao.kwargs = kwargs
        return conexao

    url = be.BancoEmbarcado(config, executar=falso, conectar=conectar).ligar()

    initdb = next(c for c in falso.chamadas if Path(c[0]).stem == "initdb")
    assert "-A" in initdb and initdb[initdb.index("-A") + 1] == "scram-sha-256"
    assert "UTF8" in initdb and "--locale=Portuguese_Brazil.1252" in initdb
    assert not (config.pasta_base / ".senha-inicial.tmp").exists()  # a senha não fica largada no disco

    cred = json.loads(config.credenciais.read_text(encoding="utf-8"))
    assert falso.senha_lida == cred["senha_superusuario"]
    assert len(cred["senha"]) >= 20 and cred["senha"] != cred["senha_superusuario"]
    assert "changeme" not in json.dumps(cred)

    start = next(c for c in falso.chamadas if len(c) > 1 and c[1] == "start")
    assert start[start.index("-o") + 1] == f"-p {config.porta} -c listen_addresses=127.0.0.1"

    assert conexao.kwargs["host"] == "127.0.0.1" and conexao.kwargs["port"] == config.porta
    assert conexao.autocommit is True
    assert any("CREATE ROLE" in s for s in conexao.sql) and any("CREATE DATABASE" in s for s in conexao.sql)
    assert url.startswith("postgresql://galint:") and url.endswith(f"@127.0.0.1:{config.porta}/galint")


def test_porta_padrao_e_5433_e_os_dados_ficam_no_disco_interno():
    config = be.ConfigBancoEmbarcado.do_ambiente({"LOCALAPPDATA": "C:/Users/x/AppData/Local"})
    assert config.porta == 5433
    assert config.dados == Path("C:/Users/x/AppData/Local/GALINT/banco/dados")


def test_se_ja_esta_ligado_so_reaproveita(tmp_path):
    config = _config(tmp_path)
    be.BancoEmbarcado(config, executar=_PostgresDeMentira(config), conectar=lambda **k: _ConexaoDeMentira()).ligar()
    falso = _PostgresDeMentira(config, ligado=True)
    be.BancoEmbarcado(config, executar=falso, conectar=lambda **k: _ConexaoDeMentira()).ligar()
    acoes = [c[1] if len(c) > 1 else c[0] for c in falso.chamadas]
    assert acoes == ["status"]  # nem initdb nem start


def test_pasta_com_arquivos_estranhos_nao_e_mexida(tmp_path):
    config = _config(tmp_path)
    config.dados.mkdir(parents=True)
    (config.dados / "importante.txt").write_text("não apagar")
    with pytest.raises(be.BancoEmbarcadoErro, match="já tem arquivos"):
        be.BancoEmbarcado(config, executar=_PostgresDeMentira(config)).ligar()
    assert (config.dados / "importante.txt").read_text() == "não apagar"


def test_parar_desliga_com_calma(tmp_path):
    config = _config(tmp_path)
    falso = _PostgresDeMentira(config)
    banco = be.BancoEmbarcado(config, executar=falso, conectar=lambda **k: _ConexaoDeMentira())
    banco.ligar()
    assert banco.parar() is True
    stop = falso.chamadas[-1]
    assert stop[1] == "stop" and stop[stop.index("-m") + 1] == "fast"
    assert banco.parar() is False


def test_pasta_sincronizada_e_recusada(tmp_path):
    with pytest.raises(be.BancoEmbarcadoErro, match="sincronizada"):
        be.conferir_pasta_de_dados(tmp_path / "OneDrive" / "GALINT" / "banco")


def _zip(tmp_path: Path, arquivos: dict[str, bytes]) -> tuple[Path, dict]:
    caminho = tmp_path / "pg.zip"
    with zipfile.ZipFile(caminho, "w") as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    dados = caminho.read_bytes()
    manifesto = {
        "tamanho_bytes": len(dados),
        "sha256": hashlib.sha256(dados).hexdigest(),
        "pastas": ["pgsql/bin", "pgsql/lib", "pgsql/share"],
    }
    return caminho, manifesto


def test_zip_com_assinatura_diferente_nao_e_extraido(tmp_path):
    caminho, manifesto = _zip(tmp_path, {"pgsql/bin/postgres.exe": b"x"})
    manifesto["sha256"] = "0" * 64
    with pytest.raises(be.BancoEmbarcadoErro, match="SHA-256"):
        be.conferir_zip(caminho, manifesto)


def test_extrai_so_bin_lib_e_share(tmp_path):
    caminho, manifesto = _zip(
        tmp_path,
        {
            "pgsql/bin/postgres.exe": b"1",
            "pgsql/lib/plpgsql.dll": b"2",
            "pgsql/share/timezone/UTC": b"3",
            "pgsql/pgAdmin 4/app.exe": b"4",
            "pgsql/doc/manual.html": b"5",
        },
    )
    be.conferir_zip(caminho, manifesto)
    destino = tmp_path / "16"
    assert be.extrair(caminho, destino, manifesto["pastas"]) == 3
    assert (destino / "pgsql/bin/postgres.exe").exists()
    assert not (destino / "pgsql/pgAdmin 4").exists() and not (destino / "pgsql/doc").exists()


def test_manifesto_do_repositorio_aponta_o_zip_oficial():
    manifesto = be.ler_manifesto()
    assert manifesto["versao"] == "16.11" and manifesto["versao_principal"] == "16"
    assert manifesto["url"].startswith("https://get.enterprisedb.com/postgresql/")
    assert manifesto["url"].endswith("/" + manifesto["arquivo"])
    assert len(manifesto["sha256"]) == 64 and int(manifesto["tamanho_bytes"]) > 100_000_000


@pytest.mark.skipif(
    not be.ConfigBancoEmbarcado.do_ambiente({}).programa("pg_ctl").exists(),
    reason="programas do banco embarcado ausentes (python -m galint_flask.banco_embarcado preparar)",
)
def test_banco_embarcado_de_verdade(tmp_path):
    import psycopg2

    padrao = be.ConfigBancoEmbarcado.do_ambiente({})
    config = be.ConfigBancoEmbarcado(
        pasta_programas=padrao.pasta_programas, pasta_base=tmp_path / "banco", porta=_porta_livre()
    )
    banco = be.BancoEmbarcado(config)
    url = banco.ligar()
    try:
        assert banco.ligado()
        assert banco.ligar() == url  # segunda vez só reaproveita
        con = psycopg2.connect(url)
        try:
            cur = con.cursor()
            cur.execute("SELECT current_user, current_database(), inet_server_addr()::text, current_setting('port')")
            assert cur.fetchone() == ("galint", "galint", "127.0.0.1/32", str(config.porta))
            cur.execute("SELECT datcollate, pg_encoding_to_char(encoding) FROM pg_database WHERE datname = 'galint'")
            assert cur.fetchone() == ("Portuguese_Brazil.1252", "UTF8")
            cur.execute("CREATE TABLE teste (nome text)")
            cur.execute("INSERT INTO teste VALUES ('ÁGUA SANITÁRIA') RETURNING nome")
            assert cur.fetchone() == ("ÁGUA SANITÁRIA",)
        finally:
            con.rollback()
            con.close()
    finally:
        banco.parar()
    assert not banco.ligado()
