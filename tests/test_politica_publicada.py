"""A leitura da política do site. Todas as políticas são inventadas: em cada regra, uma cumpre e outra não."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from auditor.aplicacao import busca, navegador
from auditor.aplicacao.achados import contar_achados
from auditor.aplicacao.politica_publicada import MAXIMO_DE_TRECHOS, TAMANHO_DO_TRECHO, ler_politica, separar_frases
from auditor.aplicacao.quesitos import listar_quesitos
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
    ("D3", COMUM + "<p>Os cookies de estatística servem para contar as visitas.</p>", "decidir", COMUM, "corrigir"),
    ("D4", COMUM + "<p>Cada cookie fica guardado por 90 dias.</p>", "certo", COMUM, "corrigir"),
    ("D5", COMUM + "<p>Os dados vão para o Google, que cuida da medição e dos vídeos, e para o VLibras.</p>", "certo", COMUM, "corrigir"),
    ("D7", COMUM + "<h2>Direitos do titular</h2><p>Confirmação do uso.</p><p>Acesso aos dados.</p><p>Correção.</p><p>Eliminação.</p>"
                   "<p>Peça na Ouvidoria.</p>", "certo", COMUM, "corrigir"),
    ("D8", COMUM + "<p>Para bloquear os cookies, abra as configurações do navegador.</p>", "certo", COMUM, "analisar"),
    ("D9", COMUM + "<table><tr><th>Cookie</th></tr><tr><td>JSESSIONID</td></tr><tr><td>_ga</td></tr><tr><td>_ga_&lt;código&gt;</td></tr>"
                   "<tr><td>VISITOR_INFO1_LIVE</td></tr><tr><td>clima_cidade</td></tr></table>", "certo", COMUM, "analisar"),
    ("E1", COMUM + "<p>A base legal dos cookies de estatística é o consentimento.</p>", "decidir", COMUM, "corrigir"),
])
def test_cada_regra_separa_quem_cumpre_de_quem_nao_cumpre(id_, cumpre, resultado, nao_cumpre, outro):
    sim, nao = respostas(cumpre)[id_], respostas(nao_cumpre)[id_]
    assert (sim["resultado"], nao["resultado"]) == (resultado, outro)
    assert sim["visto"] and nao["visto"] and sim["visto"] != nao["visto"]
    if id_ != "D2":
        assert sim["trechos"] and all(t["onde"] == ONDE for t in sim["trechos"])


# O meio do caminho


def test_frase_geral_nao_conta_como_finalidade_clara():
    d3 = respostas(COMUM + "<p>Usamos cookies para melhorar a sua experiência.</p>")["D3"]
    assert d3["resultado"] == "decidir" and "frases gerais" in d3["visto"]


def test_prazo_de_outra_coisa_nao_vale_para_os_cookies():
    longe = "<p>O portal tem várias páginas.</p>" * 4
    d4 = respostas(COMUM + longe + "<p>Guardamos os dados do cadastro por 5 anos.</p>")["D4"]
    assert d4["resultado"] == "analisar" and "5 anos" in textos(d4)
    assert respostas(COMUM + "<p>O site não é para menores de 12 anos.</p>")["D4"]["resultado"] == "corrigir"


def test_citar_so_uma_parte_das_empresas_ou_dos_cookies_pede_analise():
    r = respostas(COMUM + "<p>O cookie _ga conta as visitas, com o Google.</p>")
    assert r["D5"]["resultado"] == "analisar" and r["D5"]["visto"] == "Cita Google. Não cita VLibras."
    assert r["D9"]["resultado"] == "analisar" and r["D9"]["visto"].startswith("Cita 1 dos") and "clima_cidade" in r["D9"]["faltam"]


def test_google_chrome_e_o_navegador_e_nao_quem_recebe_dados():
    r = respostas(COMUM + "<p>No Google Chrome, abra as configurações e bloqueie os cookies.</p>")
    assert r["D5"]["resultado"] == "corrigir" and r["D8"]["resultado"] == "certo"


def test_excluir_um_cookie_nao_e_direito_do_titular():
    assert respostas(COMUM + "<p>Você pode excluir os cookies e corrigir a configuração.</p>")["D7"]["resultado"] == "corrigir"


def test_direitos_sem_canal_ou_sem_lista_pedem_analise():
    sem_lista = respostas(COMUM + "<p>Esta página traz os direitos do titular.</p>")["D7"]
    assert sem_lista["resultado"] == "analisar" and "não diz quais são" in sem_lista["visto"]
    sem_canal = respostas(COMUM + "<p>O titular pode pedir acesso aos dados, correção, eliminação e portabilidade.</p>")["D7"]
    assert sem_canal["resultado"] == "analisar" and "canal" in sem_canal["visto"]


def test_so_o_canal_para_pedidos_pede_analise_e_um_contato_qualquer_nao():
    so_canal = respostas(COMUM + "<p>Pedidos sobre dados pessoais: encarregado@vilaficticia.example</p>")["D7"]
    assert so_canal["resultado"] == "analisar" and "só um canal" in so_canal["visto"]
    assert respostas(COMUM + "<p>Contato: imprensa@vilaficticia.example</p>")["D7"]["resultado"] == "corrigir"


def test_lei_de_acesso_a_informacao_nao_e_o_direito_de_acesso_aos_dados():
    d7 = respostas(COMUM + "<h2>Direitos do titular</h2><p>Veja a Lei de Acesso à Informação.</p>")["D7"]
    assert "acesso" not in d7["visto"]


def test_continuar_navegando_nao_vale_como_base_legal():
    e1 = respostas(COMUM + "<p>Ao continuar navegando, você concorda com os cookies.</p>")["E1"]
    assert e1["resultado"] == "analisar" and "continuar navegando" in textos(e1)


def test_site_sem_cookies_que_dependem_de_base_legal():
    a = auditoria()
    for i in a["itens"]:
        if i["id"] in ("A1", "A2", "A3", "A4"):
            i["conclusao"] = "conforme"
    r = respostas(COMUM, itens=a["itens"], cookies=[])
    assert r["E1"]["resultado"] == r["D9"]["resultado"] == "nao_se_aplica"


def test_finalidade_e_base_legal_nunca_saem_como_certas():
    tudo = respostas(DO_EXEMPLO + COMUM + "<p>Cookies de login servem para autenticação. A base legal é o art. 7º da LGPD.</p>")
    assert tudo["D3"]["resultado"] == tudo["E1"]["resultado"] == "decidir"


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
    assert quesitos["D4"]["resultado"] == "a_mao" and not quesitos["D4"]["sugestao"]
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
    assert len(quesitos) == 31
    da_politica = {i: q["resultado"] for i, q in quesitos.items() if i[0] in "DE"}
    assert da_politica == {"D1": "certo", "D2": "certo", "D3": "decidir", "D4": "corrigir", "D5": "analisar", "D6": "certo",
                           "D7": "certo", "D8": "certo", "D9": "analisar", "E1": "decidir"}
    assert all(quesitos[i]["sugestao"] for i in da_politica)
    assert quesitos["D3"]["trechos"] and not quesitos["D3"]["onde"]
    assert quesitos["D4"]["onde"] == ONDE and "Falta: JSESSIONID" in quesitos["D9"]["evidencias"]


def test_encarregado_fora_da_politica_pede_analise():
    lgpd = "https://www.vilaficticia.example/lgpd"
    a = com_politica(lida(COMUM), lida("<p>Encarregado: Fulana</p>", lgpd, "LGPD"))
    a["do_site"]["valores"]["encarregado.nome"]["onde"] = lgpd
    d6 = {q["id"]: q for q in listar_quesitos(a)}["D6"]
    assert d6["resultado"] == "analisar" and "e não na política" in d6["visto"] and d6["onde"] == lgpd
    so_lgpd = com_politica(lida("<p>Encarregado: Fulana</p>", lgpd, "LGPD"))
    so_lgpd["do_site"]["valores"]["encarregado.nome"]["onde"] = lgpd
    assert {q["id"]: q for q in listar_quesitos(so_lgpd)}["D6"]["resultado"] == "certo"  # é tudo o que o site tem


def test_o_que_falta_na_politica_vira_um_ponto_so():
    da_politica = lambda a: [p for p in contar_achados(a)["problemas"] if p["id"] == "politica"]
    (ponto,) = da_politica(com_politica(lida(COMUM)))
    assert ponto["grau"] == "analisar" and "por quanto tempo" in ponto["acontece"] and "base legal" in ponto["acontece"]
    assert {d["item"] for d in ponto["detalhes"]} == {"D3", "D4", "D5", "D7", "E1"}
    (sem_politica,) = da_politica(com_politica())
    assert sem_politica["titulo"] == "Não achamos a política do site"
    antiga = auditoria()
    antiga.pop("politica_publicada")
    assert da_politica(antiga) == [] and da_politica(com_politica(nao_lida("pdf"))) == []
    assert {q["resultado"] for q in listar_quesitos(antiga) if q["id"] in ("D3", "E1")} == {"a_mao"}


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
