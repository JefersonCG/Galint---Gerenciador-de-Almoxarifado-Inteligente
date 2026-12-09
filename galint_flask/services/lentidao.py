"""Registro das requisições lentas (09/12/2026).

Pedido do usuário: "o galint está muito lento para acessar as paginas mesmo sendo o localhost. verifica o que está
ocorrendo com os carregamentos das paginas". O waitress da porta 5000 escreve a saída em NUL (toggle/GalintControle.ps1),
então não havia como saber qual página demorou nem quando.

Toda requisição que leva 2 s ou mais vira uma linha JSON em instance/logs/lentas.jsonl: quando, porta, método, caminho
(sem a query, que pode ter o que foi buscado), status, segundos, quantas requisições estavam em andamento neste processo
quando ela começou ("juntas") e quantas threads o processo tinha. Acima de 1 MB o arquivo vira lentas.jsonl.1. Medido
por fora do Flask (envolve o wsgi_app), então conta os before_request também. Falha ao gravar não atrapalha a página.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

LIMITE_SEGUNDOS = 2.0
MAXIMO_BYTES = 1024 * 1024
_TRAVA = threading.Lock()
_em_andamento = 0


class Medidor:
    def __init__(self, wsgi_app, arquivo: Path) -> None:
        self.wsgi_app = wsgi_app
        self.arquivo = Path(arquivo)

    def __call__(self, environ, start_response):
        global _em_andamento
        inicio = time.perf_counter()
        status: dict[str, str] = {}

        def _start_response(texto, cabecalhos, exc_info=None):
            status["codigo"] = str(texto).split(" ", 1)[0]
            return start_response(texto, cabecalhos, exc_info)

        with _TRAVA:
            _em_andamento += 1
            juntas = _em_andamento
        try:
            return self.wsgi_app(environ, _start_response)
        finally:
            with _TRAVA:
                _em_andamento -= 1
            segundos = time.perf_counter() - inicio
            if segundos >= LIMITE_SEGUNDOS:
                self._gravar(environ, status.get("codigo", ""), segundos, juntas)

    def _gravar(self, environ, codigo: str, segundos: float, juntas: int) -> None:
        try:
            linha = {
                "em": datetime.now().isoformat(timespec="seconds"),
                "porta": environ.get("SERVER_PORT", ""),
                "metodo": environ.get("REQUEST_METHOD", ""),
                "caminho": environ.get("PATH_INFO", ""),
                "status": codigo,
                "segundos": round(segundos, 2),
                "juntas": juntas,
                "threads": threading.active_count(),
            }
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            with _TRAVA:
                if self.arquivo.is_file() and self.arquivo.stat().st_size > MAXIMO_BYTES:
                    self.arquivo.replace(self.arquivo.with_name(self.arquivo.name + ".1"))
                with self.arquivo.open("a", encoding="utf-8") as saida:
                    saida.write(json.dumps(linha, ensure_ascii=False) + "\n")
        except Exception:  # noqa: BLE001 - o registro nunca derruba a página
            pass


def registrar(app) -> None:
    app.wsgi_app = Medidor(app.wsgi_app, Path(app.instance_path) / "logs" / "lentas.jsonl")
