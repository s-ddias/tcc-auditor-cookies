"""Diz para que serve um cookie e que empresa está por trás de um endereço.

Consulta dados/fornecedores.json, em que cada entrada tem a fonte. Serve só aos
textos da política: não muda a classificação nem as conclusões do checklist.
"""

import json
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

FORNECEDORES = Path(__file__).parents[2] / "dados" / "fornecedores.json"


@cache
def _base() -> dict:
    return json.loads(FORNECEDORES.read_text(encoding="utf-8"))


def buscar_cookie(cookie: dict) -> dict | None:
    """Compara o nome e, em nomes pouco específicos, também quem criou o cookie.

    Olha a origem além do domínio: o Clarity, por exemplo, grava no domínio do site.
    """
    hosts = (urlsplit(cookie["origem"] or "").hostname or "", cookie["dominio"])
    for entrada in _base()["cookies"]:
        if fnmatchcase(cookie["nome"], entrada["nome"]) and (
            entrada["origem"] is None or any(_pertence(h, entrada["origem"]) for h in hosts)
        ):
            return entrada
    return None


def buscar_dominio(host: str) -> dict | None:
    """Fica com a entrada mais específica: fonts.gstatic.com antes de gstatic.com."""
    achados = [d for d in _base()["dominios"] if _pertence(host, d)]
    return _base()["dominios"][max(achados, key=len)] if achados else None


def buscar_prazos(cookies: list[dict], hosts: list[str]) -> list[dict]:
    """Serviços usados no site cujo prazo de guarda, ou onde encontrá-lo, é conhecido."""
    nomes = [c["nome"] for c in cookies]
    return [
        entrada for entrada in _base()["guarda"]
        if any(fnmatchcase(n, padrao) for n in nomes for padrao in entrada["cookies"])
        or any(_pertence(h, d) for h in hosts for d in entrada["dominios"])
    ]


def _pertence(host: str, dominio: str) -> bool:
    return host == dominio or host.endswith("." + dominio)
