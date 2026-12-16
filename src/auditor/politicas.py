"""Salva as políticas de cookies e de privacidade dos sites da conferência manual.

python -m auditor.politicas amostra.csv sorteio.json --chrome chrome.exe --saida pasta

Abre a página inicial, procura os links de política e guarda cada página ou PDF.
Não clica em nada e confere o robots.txt de cada endereço antes de abrir.
"""

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from .coletor import ler_amostra
from .normalizador import dominio_registravel
from .robots import conferir_robots

# Quanto menor o número, mais provável que seja o documento procurado.
PISTAS = (
    (1, re.compile(r"politic\w*( \w+){0,3} cookies?\b|\bcookies? polic")),
    (2, re.compile(r"politic\w*( \w+){0,4} privacidade|privacy policy|nossas politicas|\bprivacidade\b")),
    (3, re.compile(r"\blgpd\b|protecao de dados|\bencarregado\b|termos? de uso")),
)
MAXIMO_POR_SITE = 5
ESPERA_MS = 6_000


def navegador_comum(p, chrome: Path):
    """O mesmo Chrome da coleta, apresentado como navegador comum (decisão de 15/12/2026)."""
    navegador = p.chromium.launch(executable_path=str(chrome), args=["--headless=new"], headless=True)
    versao = navegador.version.split(".")[0]
    agente = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{versao}.0.0.0 Safari/537.36"
    )
    return navegador, agente


def escolher_links(links: list[tuple[str, str]], pagina: str) -> list[tuple[str, str]]:
    """Links (texto, endereço) que parecem levar a uma política, do mais ao menos provável."""
    achados = {}
    site = dominio_registravel(urlsplit(pagina).hostname or "")
    for texto, href in links:
        url = urldefrag(urljoin(pagina, href))[0]
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or "/noticia" in partes.path and "politic" not in _simples(texto):
            continue
        if dominio_registravel(partes.hostname or "") != site or url.rstrip("/") == pagina.rstrip("/"):
            continue  # a política do Google, por exemplo, não é a do site
        alvo = f"{_simples(texto)} | {_simples(re.sub(r'[-_/.+]', ' ', unquote(partes.path + ' ' + partes.query)))}"
        nivel = next((n for n, pista in PISTAS if pista.search(alvo)), None)
        if nivel and (url not in achados or nivel < achados[url][0]):
            achados[url] = (nivel, texto)
    ordem = sorted(achados.items(), key=lambda x: x[1][0])
    return [(texto or url, url) for url, (_, texto) in ordem][:MAXIMO_POR_SITE]


def salvar_politicas(contexto, url: str, pasta: Path) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    registro = {"url_inicial": url, "inicio": _agora(), "documentos": [], "avisos": []}
    robots = conferir_robots(url)
    if not robots.permitido:
        registro["avisos"].append(f"Página inicial não aberta: {robots.detalhe}")
        return registro
    pagina = contexto.new_page()
    try:
        _abrir(pagina, url)
        fila = escolher_links(_links(pagina), pagina.url)
        vistos = {u for _, u in fila}
        for n, (texto, endereco) in enumerate(fila, 1):
            documento, novos = _salvar(contexto, pagina, endereco, texto, pasta, n)
            registro["documentos"].append(documento)
            # Às vezes o primeiro link é só um índice das políticas.
            for t, u in novos:
                if u not in vistos and len(fila) < MAXIMO_POR_SITE and any(x.search(_simples(t)) for _, x in PISTAS[:2]):
                    vistos.add(u)
                    fila.append((t, u))
        if not fila:
            registro["avisos"].append("Nenhum link de política na página inicial.")
    except Exception as erro:  # um site com problema não pode parar os outros
        registro["avisos"].append(f"{type(erro).__name__}: {str(erro).splitlines()[0]}")
    finally:
        pagina.close()
        registro["fim"] = _agora()
    return registro


def _salvar(contexto, pagina, url: str, texto: str, pasta: Path, n: int) -> tuple[dict, list]:
    documento = {"texto_do_link": texto, "url": url, "arquivo": None, "situacao": "salvo"}
    robots = conferir_robots(url)
    if not robots.permitido:
        return documento | {"situacao": f"não aberto: {robots.detalhe}"}, []
    try:
        if urlsplit(url).path.lower().endswith(".pdf"):
            resposta = contexto.request.get(url, timeout=60_000)
            corpo = resposta.body()
            if not corpo.startswith(b"%PDF"):
                return documento | {"situacao": f"não é um PDF (HTTP {resposta.status})"}, []
            arquivo = pasta / f"{n}.pdf"
            arquivo.write_bytes(corpo)
            return documento | {"arquivo": arquivo.name}, []
        status = _abrir(pagina, url)
        arquivo = pasta / f"{n}.html"
        arquivo.write_text(pagina.content(), encoding="utf-8")
        (pasta / f"{n}.txt").write_text(pagina.inner_text("body"), encoding="utf-8")
        pagina.screenshot(path=pasta / f"{n}.png", full_page=True)
        documento |= {"arquivo": arquivo.name, "url_final": pagina.url, "titulo": pagina.title(), "http": status}
        return documento, escolher_links(_links(pagina), pagina.url)
    except Exception as erro:
        return documento | {"situacao": f"falhou: {str(erro).splitlines()[0]}"}, []


def _abrir(pagina, url: str) -> int | None:
    resposta = pagina.goto(url, wait_until="domcontentloaded", timeout=60_000)
    pagina.wait_for_timeout(ESPERA_MS)  # banners e textos montados por script demoram
    return resposta.status if resposta else None


def _links(pagina) -> list[tuple[str, str]]:
    achados = []
    for quadro in pagina.frames:
        try:
            achados += quadro.eval_on_selector_all(
                "a[href]",
                "as => as.map(a => [(a.innerText || a.textContent || a.title || a.getAttribute('aria-label') || '')"
                ".trim().slice(0, 120), a.href])",
            )
        except Exception:  # quadro que sumiu durante a leitura
            continue
    return [tuple(x) for x in achados if isinstance(x[1], str)]


def _simples(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def _agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def main() -> int:
    from playwright.sync_api import sync_playwright

    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="auditor.politicas")
    p.add_argument("amostra", type=Path)
    p.add_argument("sorteio", type=Path)
    p.add_argument("--chrome", type=Path, required=True, help="chrome.exe usado pelo WEC")
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--municipio", action="append", help="só este sorteado (pode repetir)")
    args = p.parse_args()

    sorteados = json.loads(args.sorteio.read_text(encoding="utf-8"))["sorteados"]
    sites = {s.municipio: s for s in ler_amostra(args.amostra)}
    with sync_playwright() as pw:
        navegador, agente = navegador_comum(pw, args.chrome)
        for nome in args.municipio or sorteados:
            site = sites[nome]
            contexto = navegador.new_context(user_agent=agente, locale="pt-BR", viewport={"width": 1280, "height": 900})
            registro = {"municipio": nome} | salvar_politicas(contexto, site.url, args.saida / site.pasta)
            contexto.close()
            (args.saida / site.pasta / "registro.json").write_text(
                json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"{nome}: {len(registro['documentos'])} documento(s) {'; '.join(registro['avisos'])}")
            for d in registro["documentos"]:
                print(f"   {d['arquivo']} {d['texto_do_link'][:40]!r} {d['url']} {d['situacao']}")
        navegador.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
