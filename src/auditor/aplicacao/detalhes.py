"""O que a visita mostra além do que a pesquisa usa: para que serviu cada endereço, o formato do que
ficou guardado no navegador e o que o próprio site diz do órgão, do encarregado e dos cookies.

Entra em campos separados do resultado: as conclusões da auditoria não mudam.
"""

import json
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

from ..coletor import ColetaCancelada
from ..rascunho import chave_do_cookie
from ..servicos import A_PREFERENCIA, UM_CODIGO, usos, vistos
from .ajustes import tacito_no_aviso
from .busca import EMAIL, baixar_pagina, leitor, procurar
from .politica_publicada import ler_politica

MAXIMO_DE_EMPRESAS = 4
UM_CONJUNTO = "Um conjunto de informações"
# O que um campo costuma guardar, pelo nome dele
ELEMENTOS = tuple((elemento, re.compile(rf"\b(?:{padrao})\b")) for elemento, padrao in (
    ("nome", r"(?:full|first|last|user) ?name|nome completo|sobrenome"), ("e-mail", r"e ?mail"), ("CPF", r"cpf"),
    ("telefone", r"phone|telefone|celular"), ("endereço IP", r"ip"),
    ("localização", r"lat|lon|lng|latitude|longitude|geo|geolocation|location|cidade|city|region|country"),
    ("código do visitante", r"(?:visitor|user|client|device|session|anonymous|distinct) ?id|uuid|uid|guid"),
    ("páginas visitadas", r"url|referrer|referer|landing ?page"), ("idioma", r"lang|language|locale|idioma"),
    ("data e hora", r"date|time|timestamp|created|updated|expires?|expiry|ts"),
    ("aparelho", r"browser|device|platform|screen|user agent"),
))


def detalhar(dados: dict, pasta: Path, cancelar: threading.Event, baixar: Callable[[str, str], str] | None = None) -> dict:
    """pasta: onde o coletor gravou a visita."""
    inspecao = json.loads((pasta / "inspection.json").read_text(encoding="utf-8"))
    html = pasta / "source.html"
    links = [
        (" ".join((link.get("inner_text") or "").split())[:120], link["href"])
        for grupo in ("firstParty", "thirdParty") for link in (inspecao.get("links") or {}).get(grupo) or [] if link.get("href")
    ]
    agente = (inspecao.get("browser") or {}).get("user_agent") or "Mozilla/5.0"
    dados = dados | {"enderecos": usos(_pedidos(pasta / "requests.har"))}
    inicio = html.read_text(encoding="utf-8", errors="replace") if html.exists() else ""
    with nullcontext(baixar) if baixar else leitor(cancelar) as ler:
        do_site = procurar(inicio, links, inspecao["destinationUri"], agente, cancelar, ler)
    return dados | {
        "apresentacoes": apresentar_empresas(dados, agente, cancelar, baixar or baixar_pagina),
        "conteudos": _conteudos(inspecao),
        "politica_publicada": ler_politica(do_site.pop("paginas"), dados),
        "consentimento_tacito": tacito_no_aviso(inicio),
        "do_site": do_site,
    }


def _pedidos(har: Path) -> list[tuple[str, str]]:
    if not har.exists():
        return []
    try:
        entradas = json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]
    except (json.JSONDecodeError, KeyError):
        return []
    return [(e["request"]["url"], e.get("_resourceType") or "") for e in entradas]


def _conteudos(inspecao: dict) -> dict[str, str]:
    """Só o formato: o valor é lido aqui e descartado. Vem da visita da ferramenta, não de uma pessoa."""
    cookies = {
        chave_do_cookie({"nome": c["name"], "dominio": c["domain"].lower()}): formato(c.get("value"))
        for c in inspecao["cookies"]
    }
    local = {
        f"armazenamento:{chave}": formato(item.get("value") if isinstance(item, dict) else item)
        for itens in inspecao["localStorage"].values() for chave, item in itens.items()
    }
    return {chave: frase for chave, frase in (cookies | local).items() if frase}


def _elementos(valor: object) -> str:
    """Diz que tipos de dado há dentro, pelo nome dos campos. O conteúdo não é guardado."""
    if not valor:
        return "Nada: veio vazio na visita."
    nomes = " | ".join(_nomes_dos_campos(valor))
    achados = [elemento for elemento, pista in ELEMENTOS if pista.search(nomes)]
    return f"{UM_CONJUNTO}: {', '.join(achados)}." if achados else UM_CONJUNTO + "."


def _nomes_dos_campos(valor: object) -> Iterator[str]:
    if isinstance(valor, dict):
        for nome, dentro in valor.items():
            # "visitorId" e "visitor_id" viram "visitor id"
            yield re.sub(r"[\W_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(nome))).strip().lower()
            yield from _nomes_dos_campos(dentro)
    elif isinstance(valor, list):
        for dentro in valor[:20]:
            yield from _nomes_dos_campos(dentro)


def _e_ip(texto: str) -> bool:
    try:
        return bool(ip_address(texto))
    except ValueError:
        return False


def apresentar_empresas(dados: dict, agente: str, cancelar: threading.Event, baixar: Callable[[str, str], str]) -> dict[str, str]:
    """Como se apresenta, na própria página inicial, a empresa de cada endereço fora do catálogo."""
    desconhecidos = [s for s in vistos(dados) if not s.conhecido]
    desconhecidos.sort(key=lambda s: s.sugestao is not None)  # primeiro os que alguém vai precisar responder
    achados = {}
    for s in desconhecidos[:MAXIMO_DE_EMPRESAS]:
        if cancelar.is_set():
            raise ColetaCancelada
        pagina = BeautifulSoup(baixar(f"https://{s.chave}/", agente), "html.parser")
        descricao = pagina.find("meta", attrs={"name": re.compile("^description$", re.I)})
        partes = (pagina.title.get_text() if pagina.title else "", descricao.get("content", "") if descricao else "")
        if texto := ". ".join(dict.fromkeys(x for p in partes if (x := " ".join(p.split()).strip(" .")))):
            achados[s.chave] = texto if len(texto) <= 220 else texto[:220].rsplit(" ", 1)[0] + "…"
    return achados


def formato(valor: object) -> str:
    """Descreve o tipo do conteúdo em uma frase. Vazio quando não dá para dizer."""
    if isinstance(valor, bool):
        return "Só um sim ou não."
    if isinstance(valor, (dict, list)):
        return _elementos(valor)
    if valor is None:
        return ""
    texto = unquote(str(valor)).strip().strip('"')
    if not texto or texto in ("null", "undefined"):
        return "Nada: veio vazio na visita."
    if texto[0] in "{[":
        try:
            return _elementos(json.loads(texto))
        except json.JSONDecodeError:
            return UM_CONJUNTO + "."
    if EMAIL.fullmatch(texto):
        return "Um e-mail."
    if re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d{2}", texto):
        return "Um número de CPF."
    if _e_ip(texto):
        return "Um endereço IP."
    if re.match(r"https?://", texto):
        return "Um endereço de página."
    if texto.lower() in ("true", "false", "0", "1", "yes", "no", "sim", "nao", "não", "y", "n", "ok"):
        return "Só um sim ou não."
    if re.fullmatch(r"1[5-9]\d{8}(?:\d{3})?|\d{4}-\d{2}-\d{2}(?:[T ].*)?", texto):
        return "Uma data e hora."
    if re.fullmatch(r"\d{1,6}", texto):
        return "Um número."
    if re.fullmatch(r"[A-Za-zÀ-ÿ]{2,12}(?:[-_][A-Za-z]{2,12})?", texto):
        return A_PREFERENCIA
    return UM_CODIGO if re.fullmatch(r"[^\s<>]{8,}", texto) else ""
