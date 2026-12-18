"""A busca no próprio site. Todas as páginas são inventadas e nenhuma é baixada."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from auditor.aplicacao import busca
from auditor.coletor import ColetaCancelada

SITE = "https://www.vilaficticia.example/"
INICIO = """<title>Prefeitura Municipal de Vila Fictícia</title>
<p>Prefeitura Municipal de Vila Fictícia</p>
<footer><p>Rua do Exemplo, 100 - Centro</p><p>CEP 12345-678</p><p>CNPJ: 11.222.333/0001-81</p><p>Telefone: (00) 3000-0000</p></footer>"""
LINKS = [
    ("Ouvidoria", SITE + "ouvidoria"), ("e-SIC", SITE + "esic"), ("Política de Privacidade", SITE + "privacidade"),
    ("Ouvidoria atende mais pessoas", SITE + "noticias/ouvidoria"),
]


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    monkeypatch.setattr(busca, "INTERVALO", 0)


def procurar(paginas=None, inicio=INICIO, links=LINKS):
    pedidas = []

    def baixar(url, _):
        pedidas.append(url)
        return (paginas or {}).get(url, "")

    achado = busca.procurar(inicio, links, SITE, "teste", threading.Event(), baixar)
    return achado, {k: v["valor"] for k, v in achado["valores"].items()}, pedidas


def test_acha_o_orgao_na_pagina_inicial():
    _, valores, _ = procurar()
    assert valores["orgao.nome"] == "Prefeitura Municipal de Vila Fictícia"
    assert valores["orgao.cnpj"] == "11.222.333/0001-81"
    assert "Rua do Exemplo, 100" in valores["orgao.endereco"] and "12345-678" in valores["orgao.endereco"]
    assert valores["orgao.contato"] == "(00) 3000-0000"


@pytest.mark.parametrize("texto", [
    "<h2>Encarregado de dados</h2><p><b>Nome:</b> Fulana de Tal Inventada</p><p>E-mail: dpo@vilaficticia.example</p>",
    "<p>O encarregado pelo tratamento de dados pessoais é Fulana de Tal Inventada, e-mail dpo@vilaficticia.example.</p>",
    "<h3>Encarregado (DPO)</h3><p>FULANA DE TAL INVENTADA</p><p>dpo@vilaficticia.example</p>",
])
def test_acha_o_encarregado_na_politica_e_diz_onde(texto):
    achado, valores, pedidas = procurar({SITE + "privacidade": texto})
    assert (valores["encarregado.nome"], valores["encarregado.contato"]) == ("Fulana de Tal Inventada", "dpo@vilaficticia.example")
    assert achado["valores"]["encarregado.nome"]["onde"] == SITE + "privacidade"
    assert pedidas == [SITE + "privacidade"]


@pytest.mark.parametrize("texto", [
    "<p>O encarregado é a pessoa indicada pela Secretaria Municipal de Administração.</p>",
    "<p>Fale com o encarregado: dpo@vilaficticia.example</p>", "<p>Prefeito: Fulano de Tal Inventado</p>",
])
def test_sem_um_nome_claro_nao_sugere_ninguem(texto):
    _, valores, _ = procurar({SITE + "privacidade": texto})
    assert not any(campo.startswith("encarregado") for campo in valores)


def test_canais_na_ordem_e_sem_noticia():
    achado, _, _ = procurar()
    assert achado["canais"] == [
        {"nome": "Ouvidoria", "endereco": SITE + "ouvidoria"}, {"nome": "e-SIC ou Fala.BR", "endereco": SITE + "esic"}]


def test_le_poucas_paginas_e_so_do_mesmo_site():
    links = [(f"Política de Privacidade {n}", f"{SITE}privacidade-{n}") for n in range(9)]
    links.append(("Política de Privacidade", "https://outra-empresa.example/privacidade"))
    _, _, pedidas = procurar(links=links)
    assert len(pedidas) <= busca.MAXIMO_DE_PAGINAS and all(p.startswith(SITE) for p in pedidas)


def test_depois_do_encarregado_continua_lendo_so_as_politicas():
    politica = SITE + "politica-de-cookies"
    paginas = {SITE + "privacidade": "<p>Encarregado: Fulana de Tal Inventada</p>"
                                     f"<a href='{politica}'>Política de Cookies</a><a href='{SITE}lgpd'>Encarregado e LGPD</a>"}
    achado, valores, pedidas = procurar(paginas)
    assert pedidas == [SITE + "privacidade", politica] and valores["encarregado.nome"] == "Fulana de Tal Inventada"
    assert [(p["endereco"], p["situacao"]) for p in achado["paginas"]] == [(pedidas[0], "lida"), (politica, "nao_abriu")]


def test_politica_em_pdf_e_anotada_sem_ser_baixada():
    achado, _, pedidas = procurar(links=[("Política de Privacidade", SITE + "politica.pdf")])
    assert pedidas == [] and [p["situacao"] for p in achado["paginas"]] == ["pdf"]


def test_cancelar_para_a_busca():
    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(ColetaCancelada):
        busca.procurar(INICIO, LINKS, SITE, "teste", cancelar, lambda *_: "")


@pytest.mark.parametrize(("cnpj", "vale"), [
    ("11.222.333/0001-81", True), ("11.222.333/0001-80", False), ("00.000.000/0000-00", False), ("123", False)])
def test_cnpj_errado_nao_vira_sugestao(cnpj, vale):
    assert busca.cnpj_valido(cnpj) is vale


def test_baixa_so_o_que_o_robots_permite():
    """Um servidor deste computador faz o papel do site."""
    paginas = {"/robots.txt": ("text/plain", "User-agent: *\nDisallow: /fechado\n"), "/privacidade": ("text/html", "<p>Olá</p>"),
               "/fechado": ("text/html", "<p>Não</p>"), "/politica.pdf": ("application/pdf", "%PDF")}

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            tipo, corpo = paginas.get(self.path, ("text/html", None))
            self.send_response(404 if corpo is None else 200)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.end_headers()
            self.wfile.write((corpo or "").encode())

        def log_message(self, *_):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        lidas = {c: busca.baixar_pagina(f"http://127.0.0.1:{s.server_port}{c}", "teste") for c in ("/privacidade", "/fechado", "/politica.pdf", "/nada")}
    finally:
        s.shutdown()
        s.server_close()
    assert "Olá" in lidas.pop("/privacidade") and set(lidas.values()) == {""}
