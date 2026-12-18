"""O robô é testado em páginas inventadas, servidas neste computador."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from auditor.normalizador import FiltroEasyPrivacy
from auditor.regras import SINAIS
from auditor.robo import Ferramentas, avaliar_c1, avaliar_opcoes, examinar

GA = "https://www.google-analytics.com/analytics.js"
CARREGAR_GA = f"const s = document.createElement('script'); s.src = '{GA}'; document.head.append(s);"
ENVIAR_GA = "fetch('https://www.google-analytics.com/g/collect?v=2', {mode: 'no-cors'});"
BANNER = """<!doctype html><meta charset="utf-8"><h1>Prefeitura</h1><p>Serviços</p>
<div id="aviso" style="position:fixed;bottom:0;left:0;right:0;background:#eee">Usamos cookies neste site.
 <div class="btn-group"><button onclick="escolher('sim')">Aceitar tudo</button>
 <button onclick="escolher('nao')">Recusar tudo</button></div>
 <button onclick="document.getElementById('painel').hidden = false">Configurar</button>
 <div id="painel" hidden>
  <div><label><input type="checkbox" checked disabled> Necessários</label><p>Mantêm a sessão.</p></div>
  <div><label><input type="checkbox" MARCADA> Desempenho</label><p>Contam as visitas.</p></div>
 </div>
</div>
<script>
function escolher(x) { document.cookie = 'escolha=' + x; document.getElementById('aviso').remove(); }
const escolha = (document.cookie.match(/escolha=(\\w+)/) || [])[1];
if (escolha) document.getElementById('aviso').remove();
SCRIPT
</script>"""
PAGINAS = {
    # Respeita a recusa: só mede depois do "sim".
    "/bom": BANNER.replace("MARCADA", "").replace("SCRIPT", f"if (escolha === 'sim') {{ {CARREGAR_GA} }}"),
    # Ignora a recusa e traz a categoria ligada.
    "/ruim": BANNER.replace("MARCADA", "checked").replace("SCRIPT", f"document.cookie = '_ga=1'; {CARREGAR_GA} {ENVIAR_GA}"),
    "/so-script": BANNER.replace("MARCADA", "").replace("SCRIPT", CARREGAR_GA),
    "/so-aceitar": "<!doctype html><meta charset=utf-8><p>Usamos cookies. <button>Aceitar</button></p>",
    "/muro": BANNER.replace("bottom:0;left:0;right:0", "inset:0").replace("MARCADA", "").replace("SCRIPT", ""),
}


@pytest.fixture(scope="module")
def servidor():
    class Pagina(BaseHTTPRequestHandler):
        def do_GET(self):
            corpo = PAGINAS.get(self.path)
            self.send_response(200 if corpo else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((corpo or "").encode())

        def log_message(self, *_):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.fixture(scope="module")
def ferramentas():
    sync_api = pytest.importorskip("playwright.sync_api")
    chrome = sorted(Path.home().glob(".cache/puppeteer/chrome/*/*/chrome.exe"))
    if not chrome:
        pytest.skip("Chrome do WEC não encontrado")
    with sync_api.sync_playwright() as p:
        navegador = p.chromium.launch(executable_path=str(chrome[-1]))

        def novo_contexto():
            contexto = navegador.new_context()
            # Nada sai do computador: o endereço do Google recebe uma resposta vazia.
            contexto.route(re.compile("^https://"), lambda r: r.fulfill(body=""))
            return contexto

        categoria = {"_ga": "desempenho", "escolha": "necessario"}
        yield Ferramentas(
            novo_contexto, FiltroEasyPrivacy(), lambda nome, _: categoria.get(nome),
            json.loads(SINAIS.read_text(encoding="utf-8")), espera_ms=300,
        )
        navegador.close()


def rodar(servidor, caminho, tmp_path, ferramentas):
    registro = examinar(servidor + caminho, tmp_path, ferramentas)
    return registro, {i["id"]: i for i in registro["itens"]}


def test_site_que_respeita_a_recusa(servidor, tmp_path, ferramentas):
    registro, itens = rodar(servidor, "/bom", tmp_path, ferramentas)
    assert registro["cliques"] == ["configurar: Configurar", "recusar: Recusar tudo"]
    assert {i: itens[i]["conclusao"] for i in ("B6", "B7", "B8", "C1", "C2")} == dict.fromkeys(("B6", "B7", "B8", "C1", "C2"), "conforme")
    assert "Contam as visitas" in " ".join(itens["B5"]["evidencias"])
    assert (tmp_path / "4-recarregado.png").exists()


def test_site_que_ignora_a_recusa(servidor, tmp_path, ferramentas):
    _, itens = rodar(servidor, "/ruim", tmp_path, ferramentas)
    assert itens["B7"]["conclusao"] == "nao_conforme" and itens["B7"]["evidencias"] == ["Desempenho"]
    assert itens["C1"]["conclusao"] == "nao_conforme" and itens["C1"]["evidencias"] == ["_ga (127.0.0.1): já existia"]
    assert itens["C2"]["conclusao"] == "nao_conforme" and GA in itens["C2"]["evidencias"]


def test_so_carregar_o_script_e_atencao(servidor, tmp_path, ferramentas):
    _, itens = rodar(servidor, "/so-script", tmp_path, ferramentas)
    assert itens["C2"]["conclusao"] == "atencao" and itens["C2"]["evidencias"] == [GA]


def test_sem_botao_de_recusar_nao_clica_em_nada(servidor, tmp_path, ferramentas):
    registro, itens = rodar(servidor, "/so-aceitar", tmp_path, ferramentas)
    assert registro["cliques"] == []
    assert itens["B7"]["conclusao"] == itens["C1"]["conclusao"] == itens["C2"]["conclusao"] == "nao_verificado"


def test_banner_que_cobre_a_pagina(servidor, tmp_path, ferramentas):
    _, itens = rodar(servidor, "/muro", tmp_path, ferramentas)
    assert itens["B8"]["conclusao"] == "atencao"


def test_nao_necessarios_nao_e_confundido_com_necessarios():
    opcoes = [{"nome": "Cookies não necessários", "texto": "", "marcada": True, "travada": False}]
    assert {i["id"]: i["conclusao"] for i in avaliar_opcoes(opcoes)}["B7"] == "nao_conforme"


def test_cookie_sem_categoria_fica_para_uma_pessoa():
    cookie = {"nome": "x", "dominio": "c.sp.gov.br", "categoria": None}
    assert avaliar_c1([], [cookie])["conclusao"] == "atencao"
