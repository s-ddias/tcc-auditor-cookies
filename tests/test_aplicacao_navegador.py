"""A aplicação inteira, do começo ao download, num navegador de verdade.

Nada sai do computador: todo endereço de fora recebe uma resposta inventada ou é
barrado, e fica anotado.
"""

import re
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from auditor.aplicacao import pacote, servidor, visita
from auditor.aplicacao.trabalho import Trabalho, abrir
from auditor.servicos import catalogo
from test_aplicacao import CLIMA, auditoria, com_jsdelivr, com_medicao_propria, exemplo, responder_tudo, so_necessarios, trabalho_completo

ETAPAS = ["Começo", "O que encontramos", "O que falta responder", "Banner e política", "Veja funcionando", "Baixar"]
FORA = re.compile(r"^https?://(?!127\.0\.0\.1)")


@pytest.fixture(scope="module")
def local():
    s = servidor.criar_servidor(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture(scope="module")
def navegador():
    sync_api = pytest.importorskip("playwright.sync_api")
    chrome = sorted(Path.home().glob(".cache/puppeteer/chrome/*/*/chrome.exe"))
    if not chrome:
        pytest.skip("Chrome do WEC não encontrado")
    with sync_api.sync_playwright() as p:
        n = p.chromium.launch(executable_path=str(chrome[-1]))
        yield n
        n.close()


@pytest.fixture
def janela(navegador, local):
    """Abre a aplicação. Qualquer pedido para fora deste computador é barrado e anotado."""
    contextos = []

    def _janela(largura=1366, altura=768):
        contexto = navegador.new_context(viewport={"width": largura, "height": altura}, accept_downloads=True)
        contextos.append(contexto)
        fora, falhas = [], []
        contexto.route(FORA, lambda r: (fora.append(r.request.url), r.abort()))
        pg = contexto.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: falhas.append(str(e)))
        pg.goto(local.endereco)
        pg.wait_for_selector("h1")
        return SimpleNamespace(pg=pg, contexto=contexto, fora=fora, falhas=falhas)

    yield _janela
    for c in contextos:
        c.close()


def carregar(j, conteudo, etapa=2):
    """Abre a aplicação com um trabalho já guardado no navegador, como quem volta no dia seguinte."""
    endereco = j.pg.url.split("#")[0]
    j.pg.evaluate("t => localStorage.setItem('auditor-de-cookies', JSON.stringify({ trabalho: t, etapa: 1 }))", abrir(conteudo))
    j.pg.goto("about:blank")
    j.pg.goto(f"{endereco}#etapa-{etapa}")
    titulo_da_etapa(j, etapa)


def abrir_pergunta(j, texto):
    botao = j.pg.locator(f".indice button:has-text('{texto}')")
    if not botao.first.is_visible():
        j.pg.click("text=Ver todas as perguntas")
    botao.first.click()
    j.pg.wait_for_selector(f".pergunta h2:has-text('{texto}')")


def seguir(j):
    """Responde e espera a próxima pergunta."""
    antes = j.pg.inner_text(".pergunta h2")
    j.pg.click(".pergunta button[type=submit]")
    j.pg.wait_for_function("t => document.querySelector('.pergunta h2').textContent !== t", arg=antes)


def titulo_da_etapa(j, etapa):
    j.pg.wait_for_function("n => document.title.startsWith(n)", arg=ETAPAS[etapa - 1])


def ir(j, etapa):
    j.pg.click(f"#etapas li:nth-child({etapa}) button")
    titulo_da_etapa(j, etapa)


def abrir_exemplo(j, etapa=2):
    j.pg.click("text=Abrir o exemplo")
    j.pg.wait_for_selector(".problema")
    if etapa > 2:
        ir(j, etapa)


def abrir_relatorio(j):
    j.pg.click("#abrir-relatorio")
    esperar_h1(j, "Relatório completo")


def esperar_h1(j, texto):
    j.pg.wait_for_function("t => document.querySelector('h1').textContent === t", arg=texto)


def site(j):
    """O site fictício da etapa 5, já aberto e explicado."""
    j.pg.wait_for_selector(".painel-narracao .estado")
    return j.pg.frame_locator("iframe[title^='Site']")


def esperar_frase(j, frase):
    j.pg.wait_for_function("f => document.querySelector('.painel-narracao h2').textContent === f", arg=frase)
    return j.pg.inner_text(".painel-narracao")


def pedidos_simulados(j):
    return set(j.pg.evaluate("document.querySelector('iframe').contentWindow.simulador.enderecos()"))


def cookies(j):
    return {c["name"] for c in j.contexto.cookies()}


# O caminho


def test_seis_telas_do_comeco_ao_download(janela):
    j = janela()
    abrir_exemplo(j)
    for etapa in range(2, 7):
        titulo_da_etapa(j, etapa)
        assert j.pg.inner_text("#etapas [aria-current]").startswith(str(etapa))
        assert j.pg.locator(".agora").count() == 1  # cada tela diz o que fazer agora
        if etapa < 6:
            j.pg.click("#continuar")
    with j.pg.expect_download() as baixado:
        j.pg.click("#baixar-tudo")
    assert baixado.value.suggested_filename == "cookies-vilaficticia.example-INCOMPLETO.zip"
    with zipfile.ZipFile(baixado.value.path()) as z:
        assert pacote.O_QUE_FALTA in z.namelist() and z.testzip() is None
    assert j.fora == [] and j.falhas == []


def analisar(j, endereco):
    j.pg.fill("#endereco", endereco)
    j.pg.keyboard.press("Enter")


def test_analisar_pelo_endereco_mostra_o_andamento_e_abre_o_resultado(janela, monkeypatch):
    seguir = threading.Event()

    def auditar(digitado, cancelar, avisar):
        avisar(visita.VISITANDO)
        seguir.wait(8)
        return auditoria()
    monkeypatch.setattr(visita, "auditar", auditar)
    j = janela()
    analisar(j, "www.vilaficticia.example")
    esperar_h1(j, "Analisando o site")
    j.pg.wait_for_selector(".passos .fazendo:has-text('Abrir a página')")
    assert "www.vilaficticia.example" in j.pg.inner_text("#conteudo")
    assert j.pg.locator("#etapas button:disabled").count() == 5
    seguir.set()
    titulo_da_etapa(j, 2)
    assert j.pg.inner_text("#trabalho-aberto .site") == "www.vilaficticia.example"
    assert j.fora == [] and j.falhas == []


def test_analisar_que_nao_da_certo_explica_e_conserva_o_endereco(janela, monkeypatch):
    def auditar(*_):
        raise visita.VisitaRecusada("O site não respondeu.", "erro 11001")
    monkeypatch.setattr(visita, "auditar", auditar)
    j = janela(375, 740)
    analisar(j, "prefeitura")
    j.pg.wait_for_selector(".erro:has-text('não parece o endereço')")
    analisar(j, "www.vilaficticia.example")
    aviso = j.pg.locator(".erro:has-text('O site não respondeu.')")
    aviso.wait_for()
    j.pg.wait_for_function("() => document.querySelector('#erro-endereco').getBoundingClientRect().bottom <= innerHeight")
    assert j.pg.input_value("#endereco") == "www.vilaficticia.example"
    assert "erro 11001" not in j.pg.inner_text("#conteudo")  # o detalhe fica recolhido


def test_cancelar_a_visita_nao_perde_o_trabalho_aberto(janela, monkeypatch):
    cancelada = threading.Event()

    def auditar(digitado, cancelar, avisar):
        cancelar.wait(8)
        cancelada.set()
        raise visita.ColetaCancelada
    monkeypatch.setattr(visita, "auditar", auditar)
    j = janela()
    abrir_exemplo(j)
    ir(j, 1)
    analisar(j, "www.vilaficticia.example")
    j.pg.click("text=Apagar e começar outro")
    esperar_h1(j, "Analisando o site")
    j.pg.click("button:has-text('Cancelar')")
    assert cancelada.wait(8)
    j.pg.click(".destaque button:has-text('Continuar')")
    titulo_da_etapa(j, 2)
    assert j.pg.inner_text("#trabalho-aberto .site") == "Exemplo fictício"


def test_responder_clicando_e_deixar_para_depois(janela):
    j = janela()
    abrir_exemplo(j, 3)
    pg = j.pg
    esperar_h1(j, "Faltam 9 perguntas")
    assert "clima-ficticio.example" in pg.inner_text(".pergunta h2")
    pg.click("text=Responder e seguir")
    pg.wait_for_selector(".erro:visible")
    assert pg.locator(".erro:visible").count() == 1  # só falta a decisão: o resto já vem sugerido
    pg.click(".opcao-de-resposta:has-text('recurso extra')")
    assert pg.input_value("label:has-text('O que ele faz') + select") == "Mostrar a previsão do tempo"
    pg.click(".detalhes-da-empresa summary")
    pg.select_option("label:has-text('Em que país fica') + select", label="Brasil")
    pg.select_option("label:has-text('Papel da empresa') + select", label="Operador")
    prazo = "label:has-text('Por quanto tempo') + select"
    pg.select_option(prazo, label="Outra resposta")
    pg.fill(".outra-resposta:visible", "Até 90 dias")
    seguir(j)
    esperar_h1(j, "Faltam 7 perguntas")  # o cookie que esse recurso criou se resolve junto
    abrir_pergunta(j, "base legal")
    assert pg.locator(".pergunta input:checked").count() == 4  # uma sugestão marcada por tipo de cookie
    pg.click("text=Deixar para depois")
    pg.wait_for_selector(".pergunta h2:not(:has-text('base legal'))")
    esperar_h1(j, "Faltam 7 perguntas")
    abrir_pergunta(j, "clima-ficticio.example")  # a resposta escrita volta no lugar certo
    pg.click(".detalhes-da-empresa summary")
    assert pg.input_value(".outra-resposta:visible") == "Até 90 dias"
    ir(j, 6)
    assert "Qual é a base legal de cada tipo de cookie?" in pg.inner_text(".o-que-falta")
    ir(j, 4)
    pg.click(".abas >> text=Política de cookies")
    pg.frame_locator("iframe").get_by_text("Até 90 dias").first.wait_for()


def test_conferir_e_um_clique_e_corrigir_abre_so_aquele_item(janela):
    j = janela()
    abrir_exemplo(j, 3)
    pg = j.pg
    abrir_pergunta(j, "O que carrega sempre")
    assert pg.locator(".item").count() == 2 and pg.locator(".pergunta select:visible").count() == 0
    pg.click("button[aria-label='Mudar: Google Fonts']")
    assert pg.locator(".pergunta select:visible").count() == 1
    pg.select_option(".pergunta select:visible", label="Só com permissão: recurso extra")
    assert "Só com permissão: recurso extra" in pg.inner_text(".item:has-text('Google Fonts') .item-resumo")
    seguir(j)
    # A base legal agora tem mais um tipo de cookie para definir.
    abrir_pergunta(j, "base legal")
    assert pg.locator(".pergunta fieldset").count() == 4
    assert pg.inner_text(".pergunta").count("A pessoa permite e pode voltar atrás.") == 1  # explica uma vez só


def test_medicao_sempre_ligada_mostra_o_aviso_so_nessa_escolha(janela):
    j = janela()
    carregar(j, com_medicao_propria(), 3)
    abrir_pergunta(j, "O que carrega sempre")
    item = j.pg.locator(".item", has_text="Medição em")
    assert not item.locator(".aviso-do-item").count()
    item.locator(".item-topo button").click()
    item.locator("select").select_option("necessario")
    assert "a pessoa pode se opor" in item.locator(".aviso-do-item").inner_text()
    item.locator("select").select_option("desempenho")
    assert not item.locator(".aviso-do-item").count()
    assert not j.falhas


def test_protecao_que_falta_aparece_aberta_e_nao_deixa_confirmar(janela):
    j = janela()
    carregar(j, com_jsdelivr(), 3)
    abrir_pergunta(j, "Quais empresas recebem os dados fora")
    item = j.pg.locator(".item.falta")
    j.pg.click("text=jsDelivr: arquivos que vêm do VLibras")
    assert "Não tire o VLibras" in j.pg.inner_text(".como-resolver")
    assert item.count() == 1 and "jsDelivr" in item.inner_text() and "falta responder" in item.inner_text()
    j.pg.click(".pergunta button[type=submit]")
    j.pg.wait_for_selector(".item.falta .erro:visible")
    item.get_by_label("Proteção", exact=True).select_option("Cláusulas-padrão aprovadas pela ANPD")
    seguir(j)
    assert not j.falhas


def situacoes(j):
    trabalho = j.pg.evaluate("JSON.parse(localStorage.getItem('auditor-de-cookies')).trabalho")
    return {k for k, v in trabalho["situacoes"].items() if v["situacao"] == "respondida"}, trabalho["respostas"]


DO_ORGAO = {"encarregado", "direitos"}  # no exemplo, os dois já têm sugestão e ainda não têm confirmação


def test_passar_pela_tela_2_nao_confirma_os_dados_do_orgao(janela):
    j = janela()
    abrir_exemplo(j)
    assert j.pg.locator("#conteudo input").count() == 0  # o formulário saiu daqui
    j.pg.click("#continuar")
    titulo_da_etapa(j, 3)
    respondidas, respostas = situacoes(j)
    assert not DO_ORGAO & respondidas and "encarregado.nome" not in respostas
    assert j.falhas == []


def test_encarregado_se_confirma_com_um_clique_e_diz_de_onde_veio(janela):
    j = janela()
    abrir_exemplo(j, 3)
    abrir_pergunta(j, "Quem é o encarregado")
    assert j.pg.locator(".indice button:has-text('Quem é o encarregado')").count() == 1  # sem repetir
    assert j.pg.input_value(".pergunta input >> nth=0") == "Pessoa Encarregada de Exemplo"
    assert j.pg.locator(".pergunta .achado a").first.get_attribute("href") == "https://www.vilaficticia.example/privacidade"
    seguir(j)
    respondidas, respostas = situacoes(j)
    assert "encarregado" in respondidas and respostas["encarregado.nome"] == "Pessoa Encarregada de Exemplo"


def test_detalhes_da_empresa_ficam_recolhidos_com_resumo(janela):
    j = janela(375, 740)
    abrir_exemplo(j, 3)
    pg = j.pg
    detalhes = pg.locator(".detalhes-da-empresa")
    assert detalhes.locator("summary").inner_text() == "Detalhes da empresa (já sugeridos)"
    resumo = pg.locator(".detalhes-da-empresa + p")
    assert resumo.inner_text().startswith("De quem é: clima-ficticio.example · País: ")
    assert "Papel: Controlador · Prazo: " in resumo.inner_text()
    assert pg.locator(".pergunta select:visible").count() == 1  # à vista, só "O que ele faz"
    detalhes.locator("summary").click()
    assert pg.locator(".pergunta select:visible").count() == 4
    pg.select_option("label:has-text('Em que país fica') + select", label="Brasil")
    assert "País: Brasil" in resumo.inner_text() and "com a sua resposta" in detalhes.locator("summary").inner_text()
    pg.fill("label:has-text('De quem é') + input", "")
    detalhes.locator("summary").click()
    assert "De quem é: falta responder" in resumo.inner_text()
    pg.click(".opcao-de-resposta:has-text('recurso extra')")
    pg.click(".pergunta button[type=submit]")
    pg.wait_for_selector(".detalhes-da-empresa .erro:visible")  # o erro abre a parte recolhida
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth") and j.falhas == []


def test_dado_pessoal_aparece_junto_de_cada_cookie(janela):
    j = janela()
    abrir_exemplo(j)
    assert "É dado pessoal?" not in j.pg.inner_text("#conteudo")
    ir(j, 3)
    abrir_pergunta(j, "Está certo o que dizemos de cada cookie")
    item = j.pg.locator(".item:has(h3:has-text('VISITOR_INFO1_LIVE'))")
    assert "É dado pessoal? Provável" in item.inner_text()
    assert j.pg.locator(".item .estimativa").count() == j.pg.locator(".item").count()
    j.pg.click("text=Como estimamos se é dado pessoal")
    assert "p. 8-9" in j.pg.inner_text(".pergunta")
    item.get_by_text("Mudar").click()
    item.locator(".marcar:has-text('Só um sim ou não')").click()
    assert "Refazemos a estimativa" in item.inner_text()  # a antiga não vale para a resposta nova
    abrir_pergunta(j, "clima_cidade")
    assert "É dado pessoal? Pouco provável" in j.pg.inner_text(".pergunta") and "undefined" not in j.pg.inner_text(".pergunta")
    assert j.falhas == []


@pytest.mark.parametrize("largura", [1280, 375])
def test_tela_2_mostra_o_resumo_os_pontos_e_todos_os_cookies(janela, largura):
    j = janela(largura, 740)
    abrir_exemplo(j)
    assert j.pg.locator(".cartao-da-parte").count() == 4
    assert j.pg.locator(".problema").count() == 7 and j.pg.locator(".problema[open]").count() == 0
    assert "Todos os cookies encontrados (5)" in j.pg.inner_text("#conteudo") and j.pg.locator(".codigo").count() == 0
    linhas = j.pg.locator(".de-cookies tbody tr")
    assert linhas.count() == 5
    for nome in ("JSESSIONID", "_ga", "_ga_FICTICIO", "VISITOR_INFO1_LIVE", "clima_cidade"):
        assert linhas.filter(has=j.pg.get_by_text(nome, exact=True)).count() == 1
    j.pg.locator(".problema summary").first.click()
    assert "Por que importa" in j.pg.locator(".problema[open]").inner_text()
    assert j.pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert j.fora == [] and j.falhas == []


def test_relatorio_abre_a_parte_e_volta(janela):
    j = janela()
    abrir_exemplo(j)
    abrir_relatorio(j)
    j.pg.go_back()
    j.pg.wait_for_selector(".problema")
    abrir_relatorio(j)
    j.pg.click("#navegacao button:has-text('Voltar')")
    j.pg.wait_for_selector(".problema")
    titulo_da_etapa(j, 2)
    assert j.falhas == []


def test_lista_de_quesitos_aparece(janela):
    j = janela()
    abrir_exemplo(j)
    abrir_relatorio(j)
    texto = j.pg.inner_text("#conteudo")
    assert "Lista de quesitos" in texto and "Não se aplica" in texto
    assert "Dados que vão para a política nova" in texto and "O que a ferramenta não avalia" in texto
    assert "Tipo de escolha: só aceitar." in texto and not re.search("Decida você|Olhar à mão|Não verificado|Informação$", texto, re.M)
    assert j.pg.locator(".quadro .codigo").filter(has_text=re.compile(r"^\s*[A-E]\d+( e [A-E]\d+)?$")).count() == 21


def test_o_que_o_robo_viu_aparece_com_foto_e_como_sugestao(janela, monkeypatch, navegador):
    pg = navegador.new_page()
    foto = pg.screenshot()
    pg.close()
    itens = [{"id": i, "conclusao": c, "justificativa": "Viu.", "evidencias": e, "confirmar": True} for i, c, e in (
        ("B8", "conforme", []), ("C1", "nao_conforme", ["_ga (.vilaficticia.example): já existia"]), ("C2", "conforme", []))]
    robo = {"cliques": ["recusar: Rejeitar"], "aviso": "abertura", "botoes": {"recusar": ["Rejeitar"]}, "itens": itens}
    monkeypatch.setattr(visita, "auditar", lambda *_: auditoria() | {"robo": robo, "fotos": {"4-recarregado": foto}})
    j = janela(375, 740)
    assert "Nunca clica em “Aceitar”" in j.pg.inner_text("#conteudo")  # avisa antes
    analisar(j, "www.vilaficticia.example")
    titulo_da_etapa(j, 2)
    assert j.pg.locator(".problema:has-text('continuam depois de rejeitar')").count() == 1
    abrir_relatorio(j)
    linha = j.pg.locator(".quadro tr").filter(has=j.pg.locator(".codigo", has_text=re.compile(r"^\s*C1\s*$")))
    assert "Corrigir" in linha.inner_text() and "Conferir" in linha.inner_text()
    linha.get_by_text("Ver foto").click()
    j.pg.wait_for_function("() => document.querySelector('img.foto')?.naturalWidth > 0")
    assert j.pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert "PNG" not in j.pg.evaluate("localStorage.getItem('auditor-de-cookies')")
    assert j.fora == [] and j.falhas == []


def test_nao_exibir_so_nos_textos_de_apoio(janela):
    j = janela()
    abrir_exemplo(j, 4)
    pg = j.pg
    previa = pg.frame_locator("iframe")
    texto = pg.input_value("[id='texto-banner.titulo']")
    previa.get_by_text(texto).wait_for()
    caixa = pg.get_by_label("Não exibir: Título")
    assert pg.locator(".nao-exibir").count() == 1  # no banner, só o título
    caixa.check()
    previa.get_by_text(texto).wait_for(state="detached")
    assert "continua no banner" in pg.inner_text(".risco:visible")
    assert pg.is_disabled("[id='texto-banner.titulo']")
    endereco = pg.url
    pg.goto("about:blank")
    pg.goto(endereco)  # a escolha fica guardada
    titulo_da_etapa(j, 4)
    caixa = pg.get_by_label("Não exibir: Título")
    assert caixa.is_checked()
    caixa.uncheck()
    previa.get_by_text(texto).wait_for()
    pg.click(".abas >> text=Política de cookies")
    previa.get_by_role("heading", name="O que são cookies").wait_for()
    assert pg.locator(".nao-exibir").count() == 4
    pg.get_by_label("Não exibir: O que são cookies").check()
    previa.get_by_role("heading", name="O que são cookies").wait_for(state="detached")
    assert previa.get_by_role("heading", name="Com quem os dados são compartilhados").is_visible()
    assert j.fora == [] and j.falhas == []


def test_canal_de_atendimento_aceita_outro_link(janela):
    j = janela()
    abrir_exemplo(j, 3)
    abrir_pergunta(j, "Em que página o cidadão")
    j.pg.click(".opcao-de-resposta:has-text('Outra página')")
    j.pg.fill(".outra-resposta:visible", "pelo telefone")
    j.pg.click(".pergunta button[type=submit]")
    j.pg.wait_for_selector(".erro:visible:has-text('endereço da página')")
    j.pg.fill(".outra-resposta:visible", "www.vilaficticia.example/lgpd")
    seguir(j)
    assert situacoes(j)[1]["direitos.canal"].endswith("www.vilaficticia.example/lgpd")


def test_politica_na_mesma_pagina_esconde_o_outro_endereco(janela):
    j = janela()
    abrir_exemplo(j, 3)
    abrir_pergunta(j, "Onde ficam as políticas")
    outro = j.pg.locator(".campo:has-text('Página da política de cookies') input")
    assert outro.is_visible()
    j.pg.click("text=A política de cookies vai ficar nessa mesma página")
    assert not outro.is_visible()
    seguir(j)
    ir(j, 4)
    link = j.pg.frame_locator("iframe").locator("#banner-cookies a", has_text="Política")
    assert link.get_attribute("href") == "https://www.vilaficticia.example/privacidade"


def test_marcar_mais_de_uma_resposta(janela):
    j = janela()
    abrir_exemplo(j, 3)
    abrir_pergunta(j, "clima_cidade")
    j.pg.click(".opcao-de-resposta:has-text('recurso extra')")
    j.pg.select_option(".pergunta select", label="Lembra uma preferência, como idioma ou cidade.")
    j.pg.click(".marcar:has-text('Uma data e hora')")  # a preferência já veio marcada, pelo que a visita viu
    seguir(j)
    guardado = j.pg.evaluate("JSON.parse(localStorage.getItem('auditor-de-cookies')).trabalho.respostas")
    assert guardado["cookie:clima_cidade@www.vilaficticia.example.dados"] == "A preferência escolhida. Uma data e hora."


def test_nao_ha_arquivo_para_abrir_nem_para_salvar(janela):
    j = janela()
    assert j.pg.locator("input[type=file]").count() == 0
    abrir_exemplo(j)
    assert "Salvar" not in j.pg.inner_text("body") and "Guardado neste navegador" in j.pg.inner_text("#trabalho-aberto")


@pytest.mark.parametrize("largura", [1280, 375])
def test_escolher_as_cores_dos_botoes(janela, largura):
    j = janela(largura, 740)
    abrir_exemplo(j, 4)
    pg = j.pg
    dentro = pg.frame_locator("iframe")
    dentro.locator("#bc-aceitar").wait_for()
    fundo = lambda id_: dentro.locator(id_).evaluate("e => getComputedStyle(e).backgroundColor")
    pintado = lambda id_, cor: pg.wait_for_function(
        "([id, cor]) => getComputedStyle(document.querySelector('iframe').contentDocument.querySelector(id)).backgroundColor === cor", arg=[id_, cor])

    assert pg.is_checked("#mesma-cor") and not pg.is_visible("#cor-rejeitar")
    pg.fill("#cor-aceitar", "1B7A3D")
    pg.press("#cor-aceitar", "Tab")
    pintado("#bc-aceitar", "rgb(27, 122, 61)")
    assert fundo("#bc-rejeitar") == "rgb(27, 122, 61)" and pg.locator("text=recomendamos a mesma cor").count() == 0

    pg.uncheck("#mesma-cor")
    pg.fill("[aria-label='“Rejeitar”: escolher na paleta']", "#6b3fa0")
    pintado("#bc-rejeitar", "rgb(107, 63, 160)")
    assert fundo("#bc-aceitar") == "rgb(27, 122, 61)" and pg.input_value("#cor-rejeitar") == "#6b3fa0"
    pg.wait_for_selector("text=recomendamos a mesma cor")
    medida = lambda id_: dentro.locator(id_).evaluate("e => [e.offsetWidth, e.offsetHeight]")
    assert medida("#bc-aceitar") == medida("#bc-rejeitar")
    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")

    pg.fill("#cor-aceitar", "verde")
    pg.press("#cor-aceitar", "Tab")
    assert pg.is_visible("text=Use o código com #") and fundo("#bc-aceitar") == "rgb(27, 122, 61)"

    pg.reload()  # a escolha fica guardada
    dentro.locator("#bc-aceitar").wait_for()
    assert pg.input_value("#cor-rejeitar") == "#6b3fa0"
    pg.check("#mesma-cor")
    pintado("#bc-rejeitar", "rgb(27, 122, 61)")
    pg.click("text=Voltar às cores originais")
    pintado("#bc-rejeitar", "rgb(11, 92, 138)")
    assert j.falhas == [] and j.fora == []


def test_mudar_o_texto_muda_a_previa_e_da_para_voltar(janela):
    j = janela()
    abrir_exemplo(j, 4)
    pg = j.pg
    previa = pg.frame_locator("iframe")
    campo = "[id='texto-banner.titulo']"
    original = pg.input_value(campo)
    previa.get_by_text(original).wait_for()
    pg.fill(campo, "Cookies na Vila Fictícia")
    previa.get_by_text("Cookies na Vila Fictícia").wait_for()
    pg.click("text=Voltar ao texto original >> visible=true")
    previa.get_by_text(original).wait_for()
    assert pg.input_value(campo) == original
    pg.click(".alternar button:has-text('Celular')")
    assert pg.evaluate("document.querySelector('iframe').clientWidth") <= 375
    assert j.fora == [] and j.falhas == []


def test_fechar_e_abrir_o_navegador_tambem_conserva(janela, local):
    j = janela()
    abrir_exemplo(j, 4)
    j.pg.goto("about:blank")
    j.pg.goto(local.endereco)
    j.pg.click(".destaque button:has-text('Continuar')")
    titulo_da_etapa(j, 4)
    ir(j, 1)
    j.pg.click("text=Apagar deste navegador")
    j.pg.wait_for_selector("text=Continuar de onde você parou", state="detached")
    assert j.pg.evaluate("localStorage.length") == 0


def test_o_que_foi_respondido_volta_no_dia_seguinte(janela):
    j = janela()
    abrir_exemplo(j, 3)
    abrir_pergunta(j, "Quem é o encarregado")
    j.pg.fill(".pergunta input >> nth=0", "Fulana de Tal")
    seguir(j)
    ir(j, 4)
    j.pg.fill("[id='texto-banner.titulo']", "Título da prefeitura")
    j.pg.frame_locator("iframe").get_by_text("Título da prefeitura").wait_for()
    endereco = j.pg.url
    j.pg.goto("about:blank")
    j.pg.goto(endereco)
    titulo_da_etapa(j, 4)
    assert j.pg.input_value("[id='texto-banner.titulo']") == "Título da prefeitura"
    ir(j, 3)
    esperar_h1(j, "Faltam 8 perguntas")
    abrir_pergunta(j, "Quem é o encarregado")
    assert j.pg.input_value(".pergunta input >> nth=0") == "Fulana de Tal"


def test_site_sem_opcionais_passa_por_todas_as_telas(janela):
    j = janela()
    carregar(j, so_necessarios())
    for etapa, frase in ((4, "não há banner para montar"), (5, "Não há banner para testar"), (6, "Baixar o pacote")):
        ir(j, etapa)
        assert frase in j.pg.inner_text("#conteudo")
    assert j.falhas == []


# Tamanhos de tela e teclado


@pytest.mark.parametrize(("largura", "altura"), [(1280, 650), (768, 1024), (375, 740), (320, 640)])
def test_nenhuma_tela_rola_para_o_lado(janela, largura, altura):
    j = janela(largura, altura)
    abrir_exemplo(j)
    for etapa in range(1, 7):
        ir(j, etapa)
        j.pg.wait_for_timeout(250)
        assert j.pg.evaluate("document.documentElement.scrollWidth") <= largura, ETAPAS[etapa - 1]


@pytest.mark.parametrize("altura", [650, 900])
def test_banner_do_site_ficticio_cabe_na_tela(janela, altura):
    """O botão que a instrução manda clicar precisa estar à vista, sem rolar."""
    j = janela(1366, altura)
    abrir_exemplo(j, 5)
    botao = site(j).locator("#bc-rejeitar").bounding_box()
    rodape = j.pg.locator("#navegacao").bounding_box()
    assert botao["y"] + botao["height"] <= rodape["y"]


def test_da_para_usar_so_com_o_teclado(janela):
    j = janela()
    pg = j.pg
    no_site = "document.querySelector('iframe')?.contentDocument?.activeElement"

    def ate(texto, onde="document.activeElement"):
        """Aperta Tab até o foco chegar no controle com esse nome."""
        for _ in range(80):
            atual = pg.evaluate(f"(() => {{ const e = {onde}; return (e?.labels?.[0] ?? e)?.textContent?.trim() ?? ''; }})()")
            if atual.startswith(texto) and len(atual) < 200:
                return
            pg.keyboard.press("Tab")
        raise AssertionError(f"O Tab não chegou em: {texto}")

    ate("Abrir o exemplo")
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".problema")
    ate("Corrigir")
    pg.keyboard.press("Enter")
    ate("Detalhes técnicos")
    pg.keyboard.press("Enter")
    assert pg.locator(".problema[open] details[open]").count() == 1
    ate("Continuar")
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".pergunta")
    ate("Sempre ligado")
    pg.keyboard.press("ArrowDown")  # nas opções, a seta escolhe
    ate("O que ele faz")
    pg.keyboard.press("ArrowDown")
    ate("Detalhes da empresa")
    pg.keyboard.press("Enter")
    ate("Em que país fica")
    pg.keyboard.press("ArrowDown")
    ate("Papel da empresa")
    pg.keyboard.press("ArrowDown")
    ate("Por quanto tempo")
    pg.keyboard.press("ArrowDown")
    ate("Responder e seguir")
    pg.keyboard.press("Enter")
    esperar_h1(j, "Faltam 7 perguntas")
    pg.wait_for_function("() => document.activeElement.tagName === 'H2'")  # o foco já está na pergunta nova
    ate("Continuar")
    pg.keyboard.press("Enter")
    titulo_da_etapa(j, 4)
    ate("Título")
    pg.keyboard.press("Control+A")
    pg.keyboard.type("Digitado no teclado")
    pg.frame_locator("iframe").get_by_text("Digitado no teclado").wait_for()
    ate("Continuar: Veja")
    pg.keyboard.press("Enter")
    site(j)
    ate("Rejeitar", no_site)
    pg.keyboard.press("Enter")
    esperar_frase(j, "Você rejeitou.")
    ate("Continuar: Baixar")
    pg.keyboard.press("Enter")
    titulo_da_etapa(j, 6)
    ate("Baixar o pacote")
    with pg.expect_download() as baixado:
        pg.keyboard.press("Enter")
    assert baixado.value.suggested_filename.endswith(".zip")


# Veja funcionando


def test_demonstracao_segura_libera_e_volta_a_segurar(janela):
    j = janela()
    abrir_exemplo(j, 5)
    s = site(j)
    clima = {"https://tempo.clima-ficticio.example/recurso.js"}
    assert pedidos_simulados(j) == clima  # não classificado: liberado, com aviso
    texto = j.pg.inner_text(".painel-narracao")
    assert "Ainda não escolheu" in texto and "Falta responder" in texto

    s.locator("#bc-rejeitar").click()
    texto = esperar_frase(j, "Você rejeitou.")
    assert "O vídeo do YouTube não foi carregado, e o YouTube não soube da sua visita." in texto
    assert pedidos_simulados(j) == clima

    s.locator("#bc-reabrir").click()
    s.locator("#bc-aceitar").click()
    texto = esperar_frase(j, "Você mudou de ideia e aceitou.")
    assert "O vídeo do YouTube foi carregado, e o YouTube soube da sua visita." in texto
    assert pedidos_simulados(j) == clima | {
        "https://www.youtube.com/embed/FICTICIO", "https://www.googletagmanager.com/gtag/js?id=G-FICTICIO"}
    assert "_ga" in cookies(j)

    s.locator("#bc-reabrir").click()
    s.locator("#bc-rejeitar").click()
    texto = esperar_frase(j, "Você mudou de ideia e rejeitou.")
    assert "apagou" in texto and "não volta" in texto
    assert pedidos_simulados(j) == clima
    assert cookies(j) == {"consentimento_cookies"}
    assert "Testes feitos" in j.pg.inner_text(".agora")
    assert j.fora == [] and j.falhas == []


def test_demonstracao_com_todos_os_servicos_opcionais_do_catalogo(janela):
    """Cada um espera a permissão e carrega depois dela, no endereço que o código reconhece."""
    a = auditoria()
    opcionais = [s for s in catalogo()["servicos"] if s.get("categoria") not in (None, "necessario")]
    for s in opcionais:
        host, _, caminho = s["enderecos"][0].partition("/")
        a["enderecos"][host] = {"servicos": [f"{s['nome']}|{s['enderecos'][0]}"], "tipos": ["script"]}
    next(i for i in a["itens"] if i["id"] == "A7")["evidencias"] = sorted(a["enderecos"])
    j = janela()
    carregar(j, responder_tudo(abrir(a), {f"{CLIMA}.categoria": "funcionalidade"}), 5)
    s = site(j)
    nomes = {x["nome"] for x in Trabalho.de(responder_tudo(abrir(a))).servicos}
    assert {x["nome"] for x in opcionais} <= nomes
    s.locator("#bc-rejeitar").click()
    esperar_frase(j, "Você rejeitou.")
    assert pedidos_simulados(j) == set()
    s.locator("#bc-reabrir").click()
    s.locator("#bc-aceitar").click()
    texto = esperar_frase(j, "Você mudou de ideia e aceitou.")
    assert j.pg.locator(".efeitos .segurou").count() == 0, texto
    assert j.fora == [] and j.falhas == []


def test_demonstracao_permitir_so_um_tipo(janela):
    j = janela()
    abrir_exemplo(j, 5)
    s = site(j)
    s.locator("#bc-configurar").click()
    s.locator("input[name=desempenho]").check()
    s.locator("#bc-salvar").click()
    esperar_frase(j, "Você permitiu só: desempenho.")
    assert "https://www.youtube.com/embed/FICTICIO" not in pedidos_simulados(j)
    # O banner já fechou: a orientação precisa dizer como abrir de novo.
    assert "Preferências de cookies" in j.pg.inner_text(".agora")


def test_demonstracao_nao_mexe_em_cookies_de_outros_programas(janela, local):
    j = janela()
    j.contexto.add_cookies([{"name": "sessao_de_outro_programa", "value": "1", "url": local.endereco}])
    abrir_exemplo(j, 5)
    site(j).locator("#bc-aceitar").click()
    esperar_frase(j, "Você aceitou.")
    j.pg.click("text=Começar de novo")
    esperar_frase(j, "Você acabou de entrar no site. Ainda não escolheu.")
    ir(j, 6)
    assert cookies(j) == {"sessao_de_outro_programa"}


# O pacote baixado, em uma página limpa

GTAG = "https://www.googletagmanager.com/gtag/js?id=G-00000"
VIDEO = "https://www.youtube.com/embed/CODIGO"
CLIMA_JS = "https://tempo.clima-ficticio.example/ARQUIVO"


@pytest.fixture
def pagina_limpa(navegador):
    """Serve páginas fictícias e anota o que elas pedem, de fora e do próprio site."""
    fechar = []

    def _abrir(paginas: dict[str, str]):
        recebidos, pedidos, falhas = [], [], []

        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                recebidos.append(self.path)
                corpo = paginas.get(self.path)
                self.send_response(404 if corpo is None else 200)
                self.send_header("Content-Type", "text/html; charset=utf-8" if self.path.endswith("/") else "text/javascript")
                self.end_headers()
                self.wfile.write((corpo or "").encode())

            def log_message(self, *_):
                pass

        s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        contexto = navegador.new_context()
        fechar.extend([contexto.close, s.shutdown, s.server_close])

        def responder(rota):
            url = rota.request.url
            pedidos.append(url)
            # Imita o Analytics, que grava cookies no endereço do site.
            corpo = "for (const n of ['_ga', '_ga_00000']) document.cookie = n + '=1; Path=/; Max-Age=9999';" if "/gtag/" in url else ""
            rota.fulfill(body=corpo, content_type="text/html" if "/embed/" in url else "text/javascript")

        contexto.route(FORA, responder)
        pg = contexto.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: falhas.append(str(e)))

        def visitar(caminho="/"):
            pedidos.clear()
            recebidos.clear()
            pg.goto(f"http://127.0.0.1:{s.server_port}{caminho}")
            pg.wait_for_timeout(400)

        def clicar(seletor):
            pg.click(seletor)
            pg.wait_for_timeout(400)

        return SimpleNamespace(
            pg=pg, contexto=contexto, pedidos=pedidos, recebidos=recebidos, falhas=falhas, visitar=visitar, clicar=clicar)

    yield _abrir
    for f in fechar:
        f()


def montar_como_a_folha_manda(arquivos: dict[str, str], corpo: str = "") -> str:
    """Uma página nova com as mudanças da folha para a TI: se a folha estiver errada, o teste falha."""
    folha = BeautifulSoup(arquivos[pacote.FOLHA], "html.parser")
    depois = [par.select("pre")[1].text for par in folha.select(".par")]
    trocas = [d for d in depois if "data-cookies-src" in d]
    return (
        f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">{arquivos[pacote.BLOQUEIO]}'
        f"<title>Página limpa</title>{''.join(d for d in trocas if d.startswith('<script'))}</head>"
        f"<body><h1>Página limpa</h1>{corpo}{''.join(d for d in trocas if d.startswith('<iframe'))}"
        f"{arquivos[pacote.BANNER]}</body></html>"
    )


def test_pacote_baixado_funciona_em_pagina_limpa(janela, pagina_limpa):
    j = janela()
    trabalho = responder_tudo(exemplo(), {f"{CLIMA}.categoria": "funcionalidade"})
    carregar(j, trabalho, 3)
    esperar_h1(j, "Tudo respondido")
    ir(j, 6)
    with j.pg.expect_download() as baixado:
        j.pg.click("#baixar-tudo")
    assert "INCOMPLETO" not in baixado.value.suggested_filename
    with zipfile.ZipFile(baixado.value.path()) as z:
        arquivos = {n: z.read(n).decode() for n in z.namelist()}

    s = pagina_limpa({"/": montar_como_a_folha_manda(arquivos)})
    opcionais = {GTAG, VIDEO, CLIMA_JS}
    s.visitar()
    assert s.pedidos == [] and cookies(s) == set()  # nada opcional antes da escolha
    s.clicar("#bc-rejeitar")
    s.visitar()
    assert s.pedidos == [] and cookies(s) == {"consentimento_cookies"}  # rejeitar mantém bloqueado
    s.clicar("#bc-reabrir")
    s.clicar("#bc-aceitar")
    assert set(s.pedidos) == opcionais and {"_ga", "_ga_00000"} <= cookies(s)  # aceitar libera
    s.visitar()
    assert set(s.pedidos) == opcionais  # e vale na visita seguinte
    s.pedidos.clear()
    s.clicar("#bc-reabrir")
    s.clicar("#bc-rejeitar")
    assert s.pedidos == [] and cookies(s) == {"consentimento_cookies"}  # mudar de ideia bloqueia e apaga
    assert s.falhas == []


def test_aviso_so_volta_quando_muda_o_uso_dos_dados(pagina_limpa):
    def pagina(respostas, textos=None):
        t = responder_tudo(exemplo(), {f"{CLIMA}.categoria": "funcionalidade"} | respostas)
        t["textos"] = textos or {}
        return montar_como_a_folha_manda(pacote.arquivos(Trabalho.de(t)))

    s = pagina_limpa({
        "/": pagina({}), "/texto/": pagina({}, {"banner.texto": "Texto corrigido."}),
        "/prazo/": pagina({"prazo:YouTube": "Até 24 meses"}),
    })
    s.visitar()
    assert not s.pg.is_visible("#bc-mudou")  # primeira visita: nada mudou
    s.clicar("#bc-aceitar")
    s.visitar("/texto/")
    assert VIDEO in s.pedidos and not s.pg.is_visible("#banner-cookies")  # correção de texto: a escolha continua valendo
    s.visitar("/prazo/")
    assert s.pedidos == [] and s.pg.is_visible("#bc-mudou")  # mudou o prazo: segura tudo e pergunta de novo
    s.clicar("#bc-aceitar")
    assert VIDEO in s.pedidos and not s.pg.is_visible("#bc-mudou")
    assert s.falhas == []


def test_politica_do_pacote_tem_botoes_que_funcionam(pagina_limpa):
    arquivos = pacote.arquivos(trabalho_completo())
    marca = '<meta charset="utf-8">'
    politica = arquivos[pacote.POLITICA].replace(marca, marca + arquivos[pacote.BLOQUEIO], 1)
    s = pagina_limpa({"/cookies/": politica.replace("</body>", arquivos[pacote.BANNER] + "</body>")})
    s.visitar("/cookies/")
    assert s.pedidos == []
    s.clicar("[data-cookies=rejeitar]")
    assert "Desempenho: não" in s.pg.inner_text("[data-cookies-situacao]")
    s.clicar("[data-cookies]:not([data-cookies=rejeitar])")
    s.clicar("#bc-aceitar")
    assert "Desempenho: sim" in s.pg.inner_text("[data-cookies-situacao]")


def test_medicao_do_proprio_site_segue_a_resposta(pagina_limpa):
    a = auditoria()
    a["rastreadores"].append(
        {"url": "https://www.vilaficticia.example/medir/visita.js", "dominio": "vilaficticia.example", "proprio": True})
    chave = "recurso:proprio www.vilaficticia.example"
    assert f"{chave}.categoria" in {c.id for p in Trabalho.de(a).pendencias for c in p.campos}
    medir = "<script>document.head.append(Object.assign(document.createElement('script'), { src: '/medir/visita.js' }));</script>"
    for categoria, antes in (("desempenho", 0), ("necessario", 1)):
        t = Trabalho.de(responder_tudo(abrir(a), {f"{chave}.categoria": categoria}))
        assert t.completo
        # A página de teste não fica no endereço inventado: só o nome do site muda.
        html = montar_como_a_folha_manda(pacote.arquivos(t), medir).replace("www.vilaficticia.example", "127.0.0.1")
        s = pagina_limpa({"/": html, "/medir/visita.js": "//"})
        s.visitar()
        assert s.recebidos.count("/medir/visita.js") == antes, categoria
        s.clicar("#bc-aceitar")
        assert s.recebidos.count("/medir/visita.js") == 1, categoria


def test_folha_de_estilo_de_fora_tambem_espera(pagina_limpa):
    css = "https://tempo.clima-ficticio.example/estilo.css"
    html = montar_como_a_folha_manda(
        pacote.arquivos(trabalho_completo()), f'<link rel="stylesheet" data-cookies-src="{css}">')
    s = pagina_limpa({"/": html})
    s.visitar()
    assert css not in s.pedidos
    s.clicar("#bc-aceitar")
    assert css in s.pedidos


@pytest.mark.parametrize("largura", [1280, 375])
def test_o_que_a_politica_do_site_diz_aparece_com_trecho_e_link(janela, largura):
    j = janela(largura, 800)
    abrir_exemplo(j)
    assert j.pg.locator(".problema:has-text('A política publicada parece incompleta')").count() == 1
    abrir_relatorio(j)
    linha = lambda id_: j.pg.locator(".quadro tr").filter(has=j.pg.locator(".codigo", has_text=re.compile(rf"^\s*{id_}\s*$")))
    d1 = linha("D1 e D2")
    assert "Certo" in d1.inner_text() and d1.locator("blockquote.trecho").count() >= 1
    link = d1.locator("blockquote.trecho a").first.get_attribute("href")
    assert link.startswith("https://www.vilaficticia.example/privacidade#:~:text=")
    d4 = linha("D4")
    assert "Analisar" in d4.inner_text() and "Conferir" in d4.inner_text() and d4.locator("details[open]").count() == 0
    assert d4.locator("a[href='https://www.vilaficticia.example/privacidade']").count() == 1
    assert "leitura da política" in j.pg.inner_text("#conteudo")
    assert j.pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert j.fora == [] and j.falhas == []
