"""PostgreSQL 16 embarcado no GALINT (21/12/2026), no mesmo jeito do MariaDB do PDV do MultiPlus+.

Por quê: para o GALINT servir a qualquer empresa, a instalação não pode depender de um PostgreSQL instalado à parte
(serviço do Windows, senha de administrador, instalador). O próprio GALINT leva os programas do banco
(infra/postgres-embarcado/16/pgsql, fora do git, conferidos pelo manifesto.json da mesma pasta) e:

- na primeira partida cria a pasta de dados (initdb) com senha sorteada, o usuário "galint" e o banco "galint";
- liga o banco (pg_ctl) numa porta só dele (5433), que só aceita conexão do próprio computador;
- se o banco já estiver ligado, só reaproveita (o GALINT roda em dois processos, 5000 e 5010);
- não desliga sozinho ao sair, para um processo não derrubar o banco do outro. Desligar é `parar`.

Os dados ficam no disco interno (%LOCALAPPDATA%\\GALINT\\banco) e nunca numa pasta sincronizada (OneDrive e
parecidas): o PostgreSQL corrompe se o disco some ou se outro programa mexe nos arquivos com ele ligado. O D: do
GALINT é um HD USB que já caiu (17/11/2026).

Liga-se com GALINT_BANCO_EMBARCADO=1. Sem isso nada muda: o GALINT usa o banco do .env (GALINT_DATABASE_URI).
Com a marca, as três variáveis do banco do processo passam a apontar só para o embarcado, então o banco do .env
não é usado nem por engano.

Linha de comando:
    python -m galint_flask.banco_embarcado preparar [--zip ARQUIVO]   (baixa ou usa o zip oficial e confere)
    python -m galint_flask.banco_embarcado ligar | parar | estado
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, MutableMapping
from urllib.parse import quote

RAIZ_DO_PROJETO = Path(__file__).resolve().parent.parent
PASTA_INFRA = RAIZ_DO_PROJETO / "infra" / "postgres-embarcado"
MANIFESTO = PASTA_INFRA / "manifesto.json"

CHAVES_DO_BANCO = ("GALINT_DATABASE_URI", "DATABASE_URL", "SQLALCHEMY_DATABASE_URI")
PORTA_PADRAO = 5433
IDIOMA_PADRAO = "Portuguese_Brazil.1252"  # o mesmo do galint_db de produção (UTF8, provedor libc)
SUPERUSUARIO = "postgres"
_IDENTIFICADOR = re.compile(r"^[a-z_][a-z0-9_]*$")
_PASTAS_SINCRONIZADAS = ("onedrive", "dropbox", "google drive", "googledrive", "icloud")
_SEM_JANELA = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: o banco não morre quando a janela fecha
_LOG_MAXIMO = 10 * 1024 * 1024


class BancoEmbarcadoErro(RuntimeError):
    """Falha ao preparar, ligar ou desligar o banco embarcado (mensagem pronta para mostrar)."""


def ativado(env: MutableMapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return (env.get("GALINT_BANCO_EMBARCADO") or "").strip().lower() in {"1", "true", "sim", "yes", "on"}


def _pasta_base_padrao(env: MutableMapping[str, str]) -> Path:
    local = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "GALINT" / "banco"


@dataclass(frozen=True)
class ConfigBancoEmbarcado:
    pasta_programas: Path  # a pasta pgsql do zip (com bin, lib e share)
    pasta_base: Path  # dados, log e credenciais
    porta: int = PORTA_PADRAO
    nome_banco: str = "galint"
    usuario: str = "galint"
    idioma: str = IDIOMA_PADRAO

    @classmethod
    def do_ambiente(cls, env: MutableMapping[str, str] | None = None) -> "ConfigBancoEmbarcado":
        env = os.environ if env is None else env
        programas = env.get("GALINT_PG_EMBARCADO_PROGRAMAS") or str(PASTA_INFRA / "16" / "pgsql")
        base = env.get("GALINT_PG_EMBARCADO_PASTA") or str(_pasta_base_padrao(env))
        porta = int(env.get("GALINT_PG_EMBARCADO_PORTA") or PORTA_PADRAO)
        idioma = env.get("GALINT_PG_EMBARCADO_IDIOMA") or IDIOMA_PADRAO
        return cls(pasta_programas=Path(programas), pasta_base=Path(base), porta=porta, idioma=idioma)

    @property
    def dados(self) -> Path:
        return self.pasta_base / "dados"

    @property
    def pasta_log(self) -> Path:
        return self.pasta_base / "log"

    @property
    def credenciais(self) -> Path:
        return self.pasta_base / "credenciais.json"

    def programa(self, nome: str) -> Path:
        return self.pasta_programas / "bin" / (nome + (".exe" if os.name == "nt" else ""))


def conferir_pasta_de_dados(pasta: Path) -> None:
    """Recusa pasta sincronizada e disco removível (o PostgreSQL corrompe se o disco some com ele ligado)."""
    caminho = str(pasta.resolve()).lower()
    for nome in _PASTAS_SINCRONIZADAS:
        if nome in caminho:
            raise BancoEmbarcadoErro(
                f"A pasta do banco não pode ficar numa pasta sincronizada ({pasta}). Use uma pasta do disco interno."
            )
    if os.name == "nt":
        import ctypes

        unidade = pasta.resolve().anchor
        if unidade and ctypes.windll.kernel32.GetDriveTypeW(unidade) == 2:  # DRIVE_REMOVABLE
            raise BancoEmbarcadoErro(f"A pasta do banco não pode ficar em disco removível ({unidade}).")


class BancoEmbarcado:
    def __init__(
        self,
        config: ConfigBancoEmbarcado,
        *,
        executar: Callable[..., Any] = subprocess.run,
        conectar: Callable[..., Any] | None = None,
    ) -> None:
        for nome in (config.nome_banco, config.usuario):
            if not _IDENTIFICADOR.match(nome):
                raise BancoEmbarcadoErro(f"Nome inválido para o banco embarcado: {nome!r}")
        self.config = config
        self._executar = executar
        self._conectar = conectar

    # ------------------------------------------------------------------ estado

    def instalado(self) -> bool:
        return self.config.programa("pg_ctl").exists() and self.config.programa("initdb").exists()

    def inicializado(self) -> bool:
        return (self.config.dados / "PG_VERSION").exists()

    def ligado(self) -> bool:
        if not self.inicializado():
            return False
        return self._pg_ctl("status", "-D", str(self.config.dados)) == 0

    def estado(self) -> dict[str, Any]:
        return {
            "instalado": self.instalado(),
            "inicializado": self.inicializado(),
            "ligado": self.ligado() if self.instalado() else False,
            "porta": self.config.porta,
            "pasta": str(self.config.pasta_base),
        }

    def url(self) -> str:
        cred = self._ler_credenciais()
        return (
            f"postgresql://{self.config.usuario}:{quote(cred['senha'], safe='')}"
            f"@127.0.0.1:{self.config.porta}/{self.config.nome_banco}"
        )

    # ------------------------------------------------------------------ ações

    def ligar(self) -> str:
        """Cria na primeira vez, liga se estiver desligado e devolve a URL do banco do GALINT."""
        if not self.instalado():
            raise BancoEmbarcadoErro(
                f"Os programas do banco não estão em {self.config.pasta_programas}. "
                "Rode: python -m galint_flask.banco_embarcado preparar"
            )
        conferir_pasta_de_dados(self.config.pasta_base)
        self.config.pasta_log.mkdir(parents=True, exist_ok=True)
        if not self.inicializado():
            self._inicializar()
        if not self.ligado():
            self._conferir_porta_livre()
            self._girar_log()
            codigo = self._pg_ctl(
                "start",
                "-D", str(self.config.dados),
                "-l", str(self.config.pasta_log / "postgres.log"),
                "-w", "-t", "60",
                "-o", f"-p {self.config.porta} -c listen_addresses=127.0.0.1",
            )
            if codigo != 0:
                raise BancoEmbarcadoErro("O banco embarcado não ligou. " + self._fim_do_log())
        self._garantir_usuario_e_banco()
        return self.url()

    def parar(self) -> bool:
        if not self.instalado() or not self.ligado():
            return False
        codigo = self._pg_ctl("stop", "-D", str(self.config.dados), "-m", "fast", "-w", "-t", "60")
        if codigo != 0:
            raise BancoEmbarcadoErro("O banco embarcado não desligou. " + self._fim_do_log())
        return True

    # ------------------------------------------------------------------ partes

    def _inicializar(self) -> None:
        if self.config.dados.exists() and any(self.config.dados.iterdir()):
            raise BancoEmbarcadoErro(f"A pasta {self.config.dados} já tem arquivos e não é um banco. Nada foi mexido.")
        cred = self._ler_credenciais(criar=True)
        senha_inicial = self.config.pasta_base / ".senha-inicial.tmp"
        senha_inicial.write_text(cred["senha_superusuario"], encoding="utf-8")
        try:
            resultado = self._rodar(
                self.config.programa("initdb"),
                "-D", str(self.config.dados),
                "-U", SUPERUSUARIO,
                f"--pwfile={senha_inicial}",
                "-A", "scram-sha-256",
                "-E", "UTF8",
                f"--locale={self.config.idioma}",
            )
        finally:
            senha_inicial.unlink(missing_ok=True)
        if resultado != 0:
            raise BancoEmbarcadoErro("Não foi possível criar a pasta do banco. " + self._fim_do_log("pg_ctl.log"))

    def _garantir_usuario_e_banco(self) -> None:
        cred = self._ler_credenciais()
        conectar = self._conectar
        if conectar is None:
            import psycopg2

            conectar = psycopg2.connect
        from psycopg2 import sql

        conexao = conectar(
            host="127.0.0.1", port=self.config.porta, user=SUPERUSUARIO, password=cred["senha_superusuario"],
            dbname="postgres", connect_timeout=10,
        )
        try:
            conexao.autocommit = True
            cur = conexao.cursor()
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (self.config.usuario,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(sql.Identifier(self.config.usuario)),
                    (cred["senha"],),
                )
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (self.config.nome_banco,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0").format(
                        sql.Identifier(self.config.nome_banco), sql.Identifier(self.config.usuario)
                    )
                )
        finally:
            conexao.close()

    def _ler_credenciais(self, *, criar: bool = False) -> dict[str, str]:
        arquivo = self.config.credenciais
        if arquivo.exists():
            return json.loads(arquivo.read_text(encoding="utf-8"))
        if not criar:
            raise BancoEmbarcadoErro(f"Faltam as credenciais do banco embarcado ({arquivo}).")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        cred = {
            "superusuario": SUPERUSUARIO,
            "senha_superusuario": secrets.token_urlsafe(24),
            "usuario": self.config.usuario,
            "senha": secrets.token_urlsafe(24),
        }
        arquivo.write_text(json.dumps(cred, indent=2), encoding="utf-8")
        return cred

    def _conferir_porta_livre(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", self.config.porta)) == 0:
                raise BancoEmbarcadoErro(
                    f"A porta {self.config.porta} já está em uso por outro programa. "
                    "Escolha outra em GALINT_PG_EMBARCADO_PORTA."
                )

    def _girar_log(self) -> None:
        log = self.config.pasta_log / "postgres.log"
        if log.exists() and log.stat().st_size > _LOG_MAXIMO:
            log.replace(log.with_suffix(".log.anterior"))

    def _pg_ctl(self, *args: str) -> int:
        return self._rodar(self.config.programa("pg_ctl"), *args)

    def _rodar(self, programa: Path, *args: str) -> int:
        # A saída vai para arquivo, não para pipe: o postgres que o pg_ctl deixa ligado herdaria o pipe e
        # prenderia esta chamada até o banco desligar.
        self.config.pasta_log.mkdir(parents=True, exist_ok=True)
        with open(self.config.pasta_log / "pg_ctl.log", "a", encoding="utf-8", errors="replace") as saida:
            saida.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {programa.name} {' '.join(args[:1])}\n")
            saida.flush()
            resultado = self._executar(
                [str(programa), *args], stdin=subprocess.DEVNULL, stdout=saida, stderr=saida,
                creationflags=_SEM_JANELA,
            )
        return int(getattr(resultado, "returncode", resultado))

    def _fim_do_log(self, nome: str = "postgres.log") -> str:
        arquivo = self.config.pasta_log / nome
        if not arquivo.exists():
            return ""
        linhas = arquivo.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        return " | ".join(linhas[-5:])


def aplicar_no_ambiente(env: MutableMapping[str, str] | None = None) -> str | None:
    """Com GALINT_BANCO_EMBARCADO=1: liga o banco embarcado e faz o processo usar só ele."""
    env = os.environ if env is None else env
    if not ativado(env):
        return None
    url = BancoEmbarcado(ConfigBancoEmbarcado.do_ambiente(env)).ligar()
    for chave in CHAVES_DO_BANCO:
        env[chave] = url
    return url


# ---------------------------------------------------------------------- preparar (zip oficial)


def ler_manifesto(caminho: Path = MANIFESTO) -> dict[str, Any]:
    return json.loads(caminho.read_text(encoding="utf-8"))


def _sha256(arquivo: Path) -> str:
    h = hashlib.sha256()
    with open(arquivo, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def conferir_zip(arquivo: Path, manifesto: dict[str, Any]) -> None:
    tamanho = arquivo.stat().st_size
    if tamanho != int(manifesto["tamanho_bytes"]):
        raise BancoEmbarcadoErro(f"O zip tem {tamanho} bytes; o manifesto espera {manifesto['tamanho_bytes']}.")
    if _sha256(arquivo) != manifesto["sha256"].lower():
        raise BancoEmbarcadoErro("A assinatura SHA-256 do zip não confere com o manifesto. Nada foi extraído.")


def extrair(arquivo: Path, destino: Path, pastas: list[str]) -> int:
    """Extrai só as pastas pedidas (bin, lib e share), sem deixar nenhum arquivo sair do destino."""
    destino = destino.resolve()
    prefixos = tuple(p.rstrip("/") + "/" for p in pastas)
    total = 0
    with zipfile.ZipFile(arquivo) as zf:
        for item in zf.infolist():
            nome = item.filename.replace("\\", "/")
            if not nome.startswith(prefixos) or nome.endswith("/"):
                continue
            alvo = (destino / nome).resolve()
            if destino not in alvo.parents:
                raise BancoEmbarcadoErro(f"Caminho suspeito dentro do zip: {item.filename}")
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(item) as origem, open(alvo, "wb") as saida:
                while bloco := origem.read(1024 * 1024):
                    saida.write(bloco)
            total += 1
    return total


def preparar(zip_local: Path | None = None, destino: Path | None = None) -> Path:
    manifesto = ler_manifesto()
    destino = destino or (PASTA_INFRA / manifesto["versao_principal"])
    if zip_local is None:
        import urllib.request

        pasta_temp = Path(tempfile.mkdtemp(prefix="galint-pg-"))
        zip_local = pasta_temp / manifesto["arquivo"]
        with urllib.request.urlopen(manifesto["url"], timeout=60) as resposta, open(zip_local, "wb") as saida:
            while bloco := resposta.read(1024 * 1024):
                saida.write(bloco)
    conferir_zip(zip_local, manifesto)
    extrair(zip_local, destino, manifesto["pastas"])
    return destino / "pgsql"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    comando = args[0] if args else "estado"
    try:
        if comando == "preparar":
            zip_local = Path(args[args.index("--zip") + 1]) if "--zip" in args else None
            print("Programas do banco em", preparar(zip_local))
            return 0
        banco = BancoEmbarcado(ConfigBancoEmbarcado.do_ambiente())
        if comando == "ligar":
            banco.ligar()
            print(f"Banco embarcado ligado na porta {banco.config.porta}.")
        elif comando == "parar":
            print("Banco embarcado desligado." if banco.parar() else "O banco embarcado já estava desligado.")
        elif comando == "estado":
            print(json.dumps(banco.estado(), ensure_ascii=False, indent=2))
        else:
            print("Uso: python -m galint_flask.banco_embarcado preparar [--zip ARQUIVO] | ligar | parar | estado")
            return 2
    except BancoEmbarcadoErro as erro:
        print(erro, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
