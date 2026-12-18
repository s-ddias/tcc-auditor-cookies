"""Abre a página fictícia neste computador, para ver o bloqueio funcionar.

python -m auditor.demonstracao [--porta 8000]
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bloqueio import DADOS, Bloqueio, gerar_bloqueio, trecho_do_banner

TERCEIROS = ["www.googletagmanager.com", "www.youtube.com", "clima.empresa-ficticia.example"]


def montar_pagina() -> tuple[str, Bloqueio]:
    # O banner só precisa saber quais categorias a auditoria encontrou.
    itens = [{"id": i, "evidencias": ["página fictícia"]} for i in ("A2", "A3", "A4")]
    bloqueio = gerar_bloqueio(["desempenho", "publicidade"], TERCEIROS)
    modelo = (DADOS / "pagina-ficticia.html").read_text(encoding="utf-8")
    pagina = modelo.replace("@@BLOQUEIO@@", bloqueio.html).replace(
        "@@BANNER@@", trecho_do_banner({"cookies": [], "itens": itens})
    )
    return pagina, bloqueio


def criar_servidor(porta: int, pagina: str) -> ThreadingHTTPServer:
    class Pagina(BaseHTTPRequestHandler):
        def do_GET(self):
            achou = self.path == "/"
            self.send_response(200 if achou else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(pagina.encode() if achou else b"")

        def log_message(self, *_):
            pass

    return ThreadingHTTPServer(("127.0.0.1", porta), Pagina)  # só este computador acessa


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--porta", type=int, default=8000)
    porta = p.parse_args().porta
    pagina, bloqueio = montar_pagina()
    if not bloqueio.completo:
        print("Código INCOMPLETO. Falta classificar:", ", ".join(bloqueio.pendentes))
    print(f"Abra http://127.0.0.1:{porta}/ no navegador. Para encerrar: Ctrl+C.")
    try:
        criar_servidor(porta, pagina).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
