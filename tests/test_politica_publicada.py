"""A leitura da política do site. Todas as políticas são inventadas: em cada regra, uma cumpre e outra não."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from auditor.aplicacao import busca, navegador
from auditor.aplicacao.achados import contar_achados
from auditor.aplicacao.politica_publicada import MAXIMO_DE_TRECHOS, TAMANHO_DO_TRECHO, juntar_respostas, ler_politica, separar_frases
from auditor.aplicacao.quesitos import dados_da_politica, listar_quesitos
from auditor.coletor import ColetaCancelada
from auditor.robo import localizar_chrome
from test_aplicacao import auditoria

ONDE = "https://www.vilaficticia.example/privacidade"
# A política da cidade inventada que aparece no exemplo da ferramenta
DO_EXEMPLO = """<!doctype html><title>Política de Privacidade</title>
<header><nav><ul><li><a href="/">Início</a></li><li><a href="/esic">Acesso à informação</a></li></ul></nav></header>
<main><h1>Política de Privacidade</h1>
<p>Esta política explica como a Prefeitura Municipal de Vila Fictícia trata os dados de quem visita o portal.</p>
<h2>Cookies</h2>
<p>Este portal usa cookies para melhorar a sua experiência de navegação.</p>
<p>Alguns cookies contam as visitas por meio do Google Analytics.</p>
<p>O uso de cookies de medição depende do seu consentimento. Você pode bloquear os cookies nas configurações do seu navegador.</p>
<h2>Direitos do titular</h2>
<ul><li>confirmação de que existe tratamento;</li><li>acesso aos dados;</li><li>correção de dados errados;</li>
<li>eliminação de dados desnecessários;</li><li>revogação do consentimento.</li></ul>
<p>Para fazer um pedido, procure a Ouvidoria.</p>
<h2>Encarregado de dados</h2><p>Nome: Pessoa Encarregada de Exemplo</p><p>E-mail: encarregado@vilaficticia.example</p></main>
<div id="aviso-de-cookies">Usamos cookies por 30 dias. <button>Aceitar</button></div>"""
COMUM = "<p>Esta é a política de cookies da prefeitura. Os cookies ficam no aparelho de quem visita o site e não são vírus.</p>"


def lida(html: str, onde: str = ONDE, titulo: str = "Política de Privacidade") -> dict:
    return {"endereco": onde, "titulo": titulo, "situacao": "lida", "html": html}


def nao_lida(situacao: str) -> dict:
    return {"endereco": "https://www.vilaficticia.example/politica.pdf", "titulo": "Política", "situacao": situacao, "html": ""}


def com_politica(*paginas: dict, **mais) -> dict:
    a = auditoria() | mais
    return a | {"politica_publicada": ler_politica(list(paginas), a)}


def respostas(html: str, **mais) -> dict:
    return com_politica(lida(html), **mais)["politica_publicada"]["respostas"]


def textos(resposta: dict) -> str:
    return " ".join(t["texto"] for t in resposta["trechos"])


# Uma política que cumpre e outra que não cumpre


@pytest.mark.parametrize(("id_", "cumpre", "resultado", "nao_cumpre", "outro"), [
    ("D1", COMUM, "certo", "<p>A prefeitura cuida dos dados de quem usa os serviços. Fale com a ouvidoria para mais detalhes.</p>", "analisar"),
    ("D2", COMUM, "certo", "<p>This cookie policy explains how we use cookies on our site. You can read it to learn about the data we "
                           "collect from you and how it is used by the city and by the companies that work with us.</p>", "corrigir"),
    ("D4", COMUM + "<p>Cada cookie fica guardado por 90 dias.</p>", "certo", COMUM, "corrigir"),
    ("D5", COMUM + "<p>Os dados vão para o Google, que cuida da medição e dos vídeos, e para o VLibras.</p>", "certo", COMUM, "corrigir"),
    ("D9", COMUM + "<table><tr><th>Cookie</th></tr><tr><td>JSESSIONID</td></tr><tr><td>_ga</td></tr><tr><td>_ga_&lt;código&gt;</td></tr>"
                   "<tr><td>VISITOR_INFO1_LIVE</td></tr><tr><td>clima_cidade</td></tr></table>", "certo", COMUM, "analisar"),
])
def test_cada_regra_separa_quem_cumpre_de_quem_nao_cumpre(id_, cumpre, resultado, nao_cumpre, outro):
    sim, nao = respostas(cumpre)[id_], respostas(nao_cumpre)[id_]
    assert (sim["resultado"], nao["resultado"]) == (resultado, outro)
    assert sim["visto"] and nao["visto"] and sim["visto"] != nao["visto"]
    if id_ != "D2":
        assert sim["trechos"] and all(t["onde"] == ONDE for t in sim["trechos"])


# O meio do caminho


def test_idioma_de_pagina_que_nao_fala_de_cookies_nao_se_aplica():  # questão 62
    sem = "<p>A prefeitura cuida dos dados de quem usa os serviços da cidade. Fale com a ouvidoria para mais detalhes sobre o uso.</p>"
    d2 = lambda *paginas: com_politica(*paginas)["politica_publicada"]["respostas"]["D2"]
    assert (d2(lida(sem))["resultado"], d2(lida(sem))["visto"]) == (
        "nao_se_aplica", "A página está em português, mas não fala de cookies.")
    uma_vez = d2(lida(sem + "<p>O portal usa cookies.</p>"))
    assert uma_vez["resultado"] == "analisar" and "O portal usa cookies." in textos(uma_vez)
    # O documento que não foi lido pode falar de cookies.
    incompleta = d2(lida(sem), nao_lida("pdf"))
    assert incompleta["resultado"] == "analisar" and "não conseguimos ler" in incompleta["visto"]


def test_prazo_de_outra_coisa_nao_vale_para_os_cookies():
    longe = "<p>O portal tem várias páginas.</p>" * 4
    d4 = respostas(COMUM + longe + "<p>Guardamos os dados do cadastro por 5 anos.</p>")["D4"]
    assert d4["resultado"] == "analisar" and "5 anos" in textos(d4)
    assert respostas(COMUM + "<p>O site não é para menores de 12 anos.</p>")["D4"]["resultado"] == "corrigir"


def test_citar_so_uma_parte_das_empresas_ou_dos_cookies_pede_analise():
    r = respostas(COMUM + "<p>O cookie _ga conta as visitas, com o Google.</p>")
    assert r["D5"]["resultado"] == "analisar" and r["D5"]["visto"] == "A política cita Google, mas não cita VLibras."
    assert r["D9"]["resultado"] == "analisar" and r["D9"]["visto"].startswith("Cita 1 dos") and "clima_cidade" in r["D9"]["faltam"]


def test_google_chrome_e_o_navegador_e_nao_quem_recebe_dados():
    r = respostas(COMUM + "<p>No Google Chrome, abra as configurações e bloqueie os cookies.</p>")
    assert r["D5"]["resultado"] == "corrigir"


# De cinco leituras a três quesitos (decisões de 19/12/2026)

INGLES = "<p>This cookie policy explains how we use cookies on our site and the data that we collect from you when you are at the site.</p>"
SEM_COOKIES = "<p>A prefeitura cuida dos dados de quem usa os serviços da cidade. Fale com a ouvidoria para mais detalhes sobre o uso.</p>"


def juntas(html: str, **mais) -> dict:
    return juntar_respostas(com_politica(lida(html), **mais)["politica_publicada"])


@pytest.mark.parametrize(("html", "resultado", "diz"), [
    (COMUM, "certo", "fala de cookies e está em português"), (INGLES, "corrigir", "outro idioma"),
    (SEM_COOKIES, "analisar", "não fala de cookies"), (SEM_COOKIES + "<p>O portal usa cookies.</p>", "analisar", "só cita cookies uma vez"),
    ("<p>Cookies e cookies.</p>", "analisar", "pouco texto"),
])
def test_d1_junta_se_existe_se_fala_de_cookies_e_o_idioma(html, resultado, diz):
    d1 = juntas(html)["D1"]
    assert d1["resultado"] == resultado and diz in d1["visto"]


def test_o_que_falta_na_politica_sai_para_analisar_e_nao_para_corrigir():
    r = juntas(COMUM)
    assert set(r) == {"D1", "D4", "D5"} and r["D4"]["resultado"] == r["D5"]["resultado"] == "analisar"
    assert "VLibras" in r["D5"]["visto"] and "nenhum dos 5 cookies" in r["D5"]["visto"] and "_ga" in r["D5"]["faltam"]


def test_empresas_e_cookies_so_saem_certos_quando_a_politica_cita_tudo():
    empresas = "<p>Os dados vão para o Google e para o VLibras.</p>"
    cookies = "<p>Cookies: JSESSIONID, _ga, _ga_XYZ, VISITOR_INFO1_LIVE e clima_cidade.</p>"
    assert juntas(COMUM + empresas + cookies)["D5"]["resultado"] == "certo"
    assert juntas(COMUM + empresas)["D5"]["resultado"] == juntas(COMUM + cookies)["D5"]["resultado"] == "analisar"


def test_sem_cookies_so_as_empresas_contam_e_sem_nada_nao_se_aplica():
    empresas = "<p>Os dados vão para o Google e para o VLibras.</p>"
    assert juntas(COMUM + empresas, cookies=[])["D5"]["resultado"] == "certo"
    nada = {"resultado": "nao_se_aplica", "visto": "Nada.", "trechos": [], "faltam": []}
    assert juntar_respostas({"respostas": {"D5": nada, "D9": nada}})["D5"]["resultado"] == "nao_se_aplica"


def test_trabalho_guardado_com_as_respostas_antigas_continua_abrindo():
    a = com_politica(lida(COMUM))
    velha = {"resultado": "decidir", "visto": "Antiga.", "trechos": [], "faltam": []}
    a["politica_publicada"]["respostas"] |= dict.fromkeys(("D3", "D7", "D8", "E1"), velha)
    assert [q["id"] for q in listar_quesitos(a) if q["id"][0] in "DE"] == ["D1", "D4", "D5"]
    assert "Antiga." not in str(contar_achados(a)["problemas"])


# O que não é texto da política


@pytest.mark.parametrize("fora", [
    '<div id="aviso-de-cookies">Este site usa cookies por 30 dias.</div>', '<div class="lgpd-banner">Cookies: 30 dias.</div>',
    '<nav>Cookies por 30 dias</nav>', '<footer>Cookies por 30 dias</footer>', '<div style="display: none">Cookies por 30 dias</div>',
    '<div data-fora-da-pagina="">Cookies por 30 dias</div>',
    '<ul><li><a>Cookies 30 dias</a></li><li><a>Saúde</a></li><li><a>Obras</a></li><li><a>Turismo</a></li></ul>',
])
def test_aviso_menu_e_rodape_ficam_de_fora(fora):
    frases = separar_frases(f"<p>Texto da página.</p>{fora}", ONDE)
    assert [f.texto for f in frases] == ["Texto da página."]


def test_politica_dentro_de_um_bloco_com_nome_de_cookie_continua_valendo():
    grande = f'<div class="politica-de-cookies">{COMUM * 10}</div>'
    assert respostas(grande)["D1"]["resultado"] == "certo"


def test_linha_da_tabela_de_cookies_fica_junta():
    tabela = "<table><tr><th>Cookie</th><th>Para quê</th><th>Prazo</th></tr><tr><td>_ga</td><td>Contar visitas</td><td>2 anos</td></tr></table>"
    assert textos(respostas(COMUM + tabela)["D4"]) == "_ga | Contar visitas | 2 anos"


def test_trechos_sao_poucos_e_curtos():
    longo = "<p>O cookie de login dura 30 dias " + "e serve para autenticar a pessoa " * 30 + ".</p>"
    for r in respostas(COMUM + "".join(longo.replace("30", str(n), 1) for n in range(40, 50))).values():
        assert len(r["trechos"]) <= MAXIMO_DE_TRECHOS and all(len(t["texto"]) <= TAMANHO_DO_TRECHO + 1 for t in r["trechos"])


# O que não deu para ler


@pytest.mark.parametrize(("paginas", "diz"), [
    ([], "Não achamos uma política"), ([nao_lida("pdf")], "PDF"), ([nao_lida("nao_abriu")], "Não conseguimos abrir")])
def test_sem_texto_para_ler_fica_a_mao(paginas, diz):
    a = com_politica(*paginas)
    r = a["politica_publicada"]["respostas"]
    assert {x["resultado"] for x in r.values()} == {"a_mao"} and all(diz in x["visto"] for x in r.values())
    quesitos = {q["id"]: q for q in listar_quesitos(a)}
    assert quesitos["D4"]["resultado"] == "analisar" and quesitos["D4"]["nao_testado"] and not quesitos["D4"]["sugestao"]
    assert quesitos["D4"]["visto"].startswith("Não deu para testar.")
    assert quesitos["D4"]["onde"] == (paginas[0]["endereco"] if paginas else "")


@pytest.mark.parametrize("paginas", [
    [lida(COMUM), nao_lida("pdf")], [lida(COMUM), lida("<main></main>")], [lida(COMUM + '<iframe src="/arquivos/politica.pdf"></iframe>')]])
def test_com_um_documento_sem_ler_ninguem_diz_que_falta(paginas):
    r = com_politica(*paginas)["politica_publicada"]["respostas"]
    assert "corrigir" not in {x["resultado"] for x in r.values()}
    assert r["D4"]["resultado"] == "analisar" and "não conseguimos ler" in r["D4"]["visto"]


def test_so_os_trechos_ficam_guardados():
    publicada = com_politica(lida(DO_EXEMPLO))["politica_publicada"]
    assert set(publicada) == {"paginas", "respostas"} and set(publicada["paginas"][0]) == {"endereco", "titulo", "situacao"}


# Na lista de quesitos e nos pontos de atenção


def test_quesitos_mostram_a_resposta_como_sugestao_e_com_trecho():
    quesitos = {q["id"]: q for q in listar_quesitos(com_politica(lida(DO_EXEMPLO)))}
    assert len(quesitos) == 21
    da_politica = {i: q["resultado"] for i, q in quesitos.items() if i[0] in "DE"}
    assert da_politica == {"D1": "certo", "D4": "analisar", "D5": "analisar"}
    assert [quesitos[i]["codigo"] for i in da_politica] == ["D1 e D2", "D4", "D5 e D9"]
    assert all(quesitos[i]["sugestao"] for i in da_politica)
    assert quesitos["D1"]["trechos"] and not quesitos["D1"]["onde"]
    assert quesitos["D4"]["onde"] == ONDE and "Falta: JSESSIONID" in quesitos["D5"]["evidencias"]


def test_encarregado_e_canal_sao_dados_e_nao_quesitos():
    a = com_politica(lida(DO_EXEMPLO))
    dados = {d["titulo"]: d for d in dados_da_politica(a)}
    assert "Pessoa Encarregada" in dados["Encarregado de dados"]["visto"] and dados["Encarregado de dados"]["onde"] == ONDE
    assert dados["Canal para pedidos"]["visto"] == "Ouvidoria."
    a["do_site"] = {"valores": {}, "canais": []}
    sem = {d["titulo"]: d for d in dados_da_politica(a)}
    assert "art. 41" in sem["Encarregado de dados"]["visto"] and not sem["Encarregado de dados"]["onde"]


def test_o_que_falta_na_politica_vira_um_ponto_so():
    da_politica = lambda a: [p for p in contar_achados(a)["problemas"] if p["id"] == "politica"]
    (ponto,) = da_politica(com_politica(lida(COMUM)))
    assert ponto["grau"] == "analisar" and "por quanto tempo" in ponto["acontece"] and "Não cita" in ponto["acontece"]
    assert [d["item"][:2] for d in ponto["detalhes"]] == ["D4", "D5"]
    (sem_politica,) = da_politica(com_politica())
    assert sem_politica["titulo"] == "Não achamos a política do site"
    antiga = auditoria()
    antiga.pop("politica_publicada")
    assert da_politica(antiga) == [] and da_politica(com_politica(nao_lida("pdf"))) == []
    assert {q["resultado"] for q in listar_quesitos(antiga) if q["id"][0] == "D"} == {"analisar"}


def test_o_exemplo_da_ferramenta_vem_desta_leitura():
    assert auditoria()["politica_publicada"] == com_politica(lida(DO_EXEMPLO))["politica_publicada"]


# As páginas, pelo navegador


PAGINAS = {
    "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /fechado\n"),
    "/montada": ("text/html", "<!doctype html><meta charset=utf-8><div id=texto></div><div style='position: fixed'>Aviso por cima</div><script>"
                              "setTimeout(() => texto.innerHTML = '<p>Escrita por programa, com cookies.</p>'.repeat(30), 300)</script>"),
    "/fechado": ("text/html", "<p>Não</p>"), "/politica": ("application/pdf", "%PDF-1.4"),
}


@pytest.fixture
def site():
    pedidos = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            pedidos.append(self.path)
            tipo, corpo = PAGINAS.get(self.path, ("text/html", None))
            self.send_response(404 if corpo is None else 200)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.end_headers()
            self.wfile.write((corpo or "").encode())

        def log_message(self, *_):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", pedidos
    s.shutdown()
    s.server_close()


def precisa_do_navegador():
    pytest.importorskip("playwright.sync_api")
    if not localizar_chrome():
        pytest.skip("Chrome do WEC não encontrado")


def test_le_politica_montada_por_programa_e_respeita_o_robots(site):
    precisa_do_navegador()
    inicio, pedidos = site
    with busca.leitor(threading.Event()) as ler:
        montada = ler(inicio + "/montada", "teste")
        assert [ler(inicio + c, "teste") for c in ("/fechado", "/politica", "/nao-existe")] == ["", "", ""]
    assert "/fechado" not in pedidos and pedidos.count("/nao-existe") == 1  # quem recusa não é chamado duas vezes
    frases = [f.texto for f in separar_frases(montada, ONDE)]
    assert "Escrita por programa, com cookies." in frases and "Aviso por cima" not in frases


def test_cancelar_para_a_leitura(site):
    precisa_do_navegador()
    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(ColetaCancelada), busca.leitor(cancelar) as ler:
        ler(site[0] + "/montada", "teste")


def test_sem_navegador_le_o_que_o_servidor_entrega(site, monkeypatch):
    monkeypatch.setattr(navegador, "localizar_chrome", lambda: None)
    with busca.leitor(threading.Event()) as ler:
        assert "Aviso por cima" in ler(site[0] + "/montada", "teste")
