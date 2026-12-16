"""Monta a tela de conferência manual: documento à esquerda, quesitos à direita.

python -m auditor.leitura sorteio.json --politicas pasta --coleta saida/coleta --resultados resultados/coleta --saida pasta

A página não mostra o resultado do programa: quem confere responde sem ser influenciado.
As respostas ficam no navegador e saem em JSON ou CSV.
"""

import argparse
import json
import shutil
import sys
from html import escape
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from .coletor import Site
from .normalizador import Situacao
from .relatorio import CATEGORIAS, descrever_validade

MODELO = Path(__file__).parents[2] / "dados" / "leitura.html"
QUESITOS = Path(__file__).parents[2] / "dados" / "quesitos-manuais.json"

MANTIDAS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "table", "tbody", "thead", "tr", "td", "th",
            "strong", "b", "em", "i", "blockquote", "dl", "dt", "dd"}
DESCARTADAS = {"script", "style", "noscript", "template", "svg", "iframe", "select", "input", "textarea", "img"}
BLOCOS = {"div", "section", "article", "main", "footer", "header", "nav", "aside", "form", "details", "summary"}


def limpar(html: str, endereco: str) -> str:
    """Só texto e estrutura, sem scripts nem imagens. Inclui o que estava em abas fechadas."""
    pagina = BeautifulSoup(html, "html.parser")
    return _limpar(pagina.body or pagina, endereco)


def _limpar(tag: Tag, endereco: str) -> str:
    partes = []
    for filho in tag.children:
        if type(filho) is NavigableString:
            partes.append(escape(str(filho)))
        elif not isinstance(filho, Tag) or filho.name in DESCARTADAS:
            continue
        elif _menu(filho):
            # Recolhido, mas à mão: um menu pode ter o único link para um documento.
            partes.append(f'<details class="menu"><summary>menu do site</summary>{_links(filho, endereco)}</details>')
        else:
            partes.append(_elemento(filho, endereco))
    return "".join(partes)


def _links(tag: Tag, endereco: str) -> str:
    links = {a.get_text(" ", strip=True): a for a in tag.find_all("a", href=True)}
    return "".join(f"<p>{_link(a, endereco)}</p>" for texto, a in links.items() if texto)


def _elemento(tag: Tag, endereco: str) -> str:
    if tag.name == "br":
        return "<br>"
    if tag.name == "a" and tag.get("href"):
        return _link(tag, endereco)
    dentro = _limpar(tag, endereco)
    if not dentro.strip():
        return " "
    if tag.name in MANTIDAS:
        return f"<{tag.name}>{dentro}</{tag.name}>"
    return f"<div>{dentro}</div>" if tag.name in BLOCOS else dentro


def _link(a: Tag, endereco: str) -> str:
    texto = escape(a.get_text(" ", strip=True))
    url = urljoin(endereco, a["href"])
    if not texto or not url.startswith(("http://", "https://", "mailto:")):
        return f"{texto} "
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{texto}</a> '


def _menu(tag: Tag) -> bool:
    if tag.name not in BLOCOS | {"ul"}:
        return False
    links = tag.find_all("a")
    texto = len(tag.get_text(" ", strip=True))
    return len(links) >= 6 and sum(len(a.get_text(" ", strip=True)) for a in links) > 0.8 * texto


def montar_site(nome: str, politicas: Path, coleta: Path, resultados: Path, arquivos: Path) -> dict:
    pasta = Site("", nome, "", False).pasta
    registro = json.loads((politicas / pasta / "registro.json").read_text(encoding="utf-8"))
    documentos, textos = [], {}
    for d in registro["documentos"]:
        documento = {"titulo": d["texto_do_link"], "url": d["url"], "html": "", "pdf": None, "nota": ""}
        arquivo = politicas / pasta / d["arquivo"] if d["arquivo"] else None
        if arquivo is None:
            documento["nota"] = f"Não foi salvo ({d['situacao']}). Abra o original."
        elif arquivo.suffix == ".pdf":
            documento["pdf"] = f"arquivos/{pasta}-{arquivo.name}"
            shutil.copy(arquivo, arquivos / f"{pasta}-{arquivo.name}")
        else:
            visivel = arquivo.with_suffix(".txt").read_text(encoding="utf-8")
            if visivel in textos:
                documento["nota"] = f"Igual ao documento {textos[visivel]}."
            textos.setdefault(visivel, len(documentos) + 1)
            documento["html"] = limpar(arquivo.read_text(encoding="utf-8"), d.get("url_final") or d["url"])
        documentos.append(documento)

    captura = coleta / pasta / "output" / "screenshot-top.png"
    if captura.exists():
        shutil.copy(captura, arquivos / f"{pasta}.png")
    dados = json.loads((resultados / f"{pasta}.json").read_text(encoding="utf-8"))
    return {
        "nome": nome,
        "url": registro["url_inicial"],
        "salvo_em": registro["inicio"],
        "avisos": registro["avisos"],
        "documentos": documentos,
        "captura": f"arquivos/{pasta}.png" if captura.exists() else None,
        "cookies": [
            {"nome": c["nome"], "dominio": c["dominio"], "finalidade": CATEGORIAS[c["categoria"]][0],
             "validade": descrever_validade(c)}
            for c in dados["cookies"] if c["situacao"] == Situacao.GRAVADO
        ],
        "terceiros": next(i["evidencias"] for i in dados["itens"] if i["id"] == "A7"),
    }


def montar_pagina(sites: list[dict], semente: int) -> str:
    dados = {"semente": semente, "quesitos": json.loads(QUESITOS.read_text(encoding="utf-8")), "sites": sites}
    # Um "<" vindo do site poderia encerrar o script da página.
    texto = json.dumps(dados, ensure_ascii=False).replace("<", "\\u003c")
    return MODELO.read_text(encoding="utf-8").replace("/*DADOS*/null", texto)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="auditor.leitura")
    p.add_argument("sorteio", type=Path)
    for nome in ("politicas", "coleta", "resultados", "saida"):
        p.add_argument(f"--{nome}", type=Path, required=True)
    args = p.parse_args()

    sorteio = json.loads(args.sorteio.read_text(encoding="utf-8"))
    arquivos = args.saida / "arquivos"
    arquivos.mkdir(parents=True, exist_ok=True)
    sites = [montar_site(n, args.politicas, args.coleta, args.resultados, arquivos) for n in sorteio["sorteados"]]
    pagina = args.saida / "conferencia.html"
    pagina.write_text(montar_pagina(sites, sorteio["semente"]), encoding="utf-8", newline="\n")
    print(pagina)
    return 0


if __name__ == "__main__":
    sys.exit(main())
