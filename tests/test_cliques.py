"""O robô dentro da aplicação: do clique no site fictício até a lista de quesitos.

As páginas são as mesmas de test_robo.py, servidas neste computador.
"""

import re
import threading
from functools import partial
from types import SimpleNamespace

import pytest

from auditor.aplicacao import cliques, navegador
from auditor.aplicacao.achados import contar_achados
from auditor.aplicacao.quesitos import listar_quesitos
from auditor.coletor import ColetaCancelada
from auditor.robo import Ferramentas, avaliar_c1, avaliar_opcoes, localizar_chrome
from test_aplicacao import auditoria
from test_robo import CARREGAR_GA, ENVIAR_GA, PAGINAS, servidor  # noqa: F401

DO_AVISO = ("B5", "B6", "B7", "B8", "B9", "B10", "C1", "C2")
PAGINAS["/atrasado"] = (  # o aviso só existe na segunda vez que a página abre
    "<!doctype html><meta charset=utf-8><p>Prefeitura</p><script>"
    "if (document.cookie.includes('visto')) document.body.insertAdjacentHTML('beforeend', '<div>Usamos cookies. <button>Aceitar</button></div>');"
    "document.cookie = 'visto=1';</script>")
PAGINAS["/titulo-separado"] = (
    "<!doctype html><meta charset=utf-8><div id=cookies>Usamos cookies. <button onclick='painel.hidden = false'>Configurar</button>"
    "<div id=painel hidden><div><h2>Cookies funcionais</h2><input type=checkbox checked></div><div>São necessários ao mapa da cidade.</div>"
    "<div><h2>Cookies de desempenho</h2><input type=checkbox></div><div>Contam quantas pessoas visitam a página.</div></div></div>")


def com_botoes(rejeitar: bool, configurar: bool, **mais) -> dict:
    """A auditoria do exemplo, como se o código da página tivesse estes botões."""
    a = auditoria() | mais
    for i in a["itens"]:
        if i["id"] in ("B2", "B4"):
            i["conclusao"] = "conforme" if (rejeitar if i["id"] == "B2" else configurar) else "nao_conforme"
    return a


def quesitos(a: dict) -> dict:
    return {q["id"]: q for q in listar_quesitos(a)}


def resultados(a: dict, ids=DO_AVISO) -> dict:
    return {i: q["resultado"] for i, q in quesitos(a).items() if i in ids}


@pytest.fixture
def testar(servidor, tmp_path, monkeypatch):  # noqa: F811
    """Roda o robô de verdade, sem espera longa e sem sair do computador."""
    pytest.importorskip("playwright.sync_api")
    if not localizar_chrome():
        pytest.skip("Chrome do WEC não encontrado")
    abrir = navegador.navegador_comum

    def sem_internet(pw, chrome):
        chrome_aberto, agente = abrir(pw, chrome)

        def novo_contexto(**opcoes):
            contexto = chrome_aberto.new_context(**opcoes)
            contexto.route(re.compile("^https://"), lambda r: r.fulfill(body=""))
            return contexto
        return SimpleNamespace(new_context=novo_contexto, close=chrome_aberto.close), agente

    monkeypatch.setattr(navegador, "navegador_comum", sem_internet)
    monkeypatch.setattr(cliques, "Ferramentas", partial(Ferramentas, espera_ms=300))
    return lambda caminho, cancelar=None: cliques.testar_aviso(servidor + caminho, tmp_path, cancelar or threading.Event())


def test_quem_respeita_e_quem_ignora_a_recusa_recebem_respostas_diferentes(testar):
    (bom, fotos), (ruim, _) = testar("/bom"), testar("/ruim")
    assert bom["cliques"] == ruim["cliques"] == ["configurar: Configurar", "recusar: Recusar tudo"]
    assert sorted(fotos) == ["1-antes", "2-configurar", "3-recusado", "4-recarregado"]
    assert all(f.startswith(b"\x89PNG") for f in fotos.values())

    a, b = com_botoes(True, True, robo=bom), com_botoes(True, True, robo=ruim)
    certos = {"B5": "certo", "B6": "certo", "B8": "certo", "B9": "analisar", "B10": "certo"}
    assert resultados(a) == certos | {"B7": "certo", "C1": "certo", "C2": "certo"}
    assert resultados(b) == certos | {"B7": "corrigir", "C1": "corrigir", "C2": "corrigir"}
    assert all(quesitos(a)[i]["sugestao"] for i in DO_AVISO)
    assert quesitos(b)["C1"]["visto"] == "Continuam depois de rejeitar: _ga."
    assert quesitos(b)["C2"]["visto"] == "Ainda recebem dados: Google Analytics."
    b5 = quesitos(a)["B5"]
    assert b5["visto"].startswith("Cada categoria tem uma descrição") and "Contam as visitas" in " ".join(b5["evidencias"])

    novos = lambda x: {p["id"] for p in contar_achados(x)["problemas"]} & set(DO_AVISO)
    assert novos(a) == set() and novos(b) == {"B7", "C1", "C2"}


def test_aviso_so_com_aceitar_nao_recebe_clique(testar):
    robo, fotos = testar("/so-aceitar")
    assert robo["cliques"] == [] and sorted(fotos) == ["1-antes"]
    vistos = quesitos(auditoria() | {"robo": robo})
    assert resultados(auditoria() | {"robo": robo}) == dict.fromkeys(DO_AVISO, "nao_se_aplica") | {"B8": "certo", "B9": "analisar"}
    assert vistos["B9"]["visto"].startswith("O banner não tem botão de rejeitar. Em sites assim, quase nunca")  # questão 60


def test_aviso_que_so_aparece_na_segunda_vez(testar):
    robo, _ = testar("/atrasado")
    assert robo["aviso"] == "recarga"
    vistos = quesitos(sem_aviso("atencao") | {"robo": robo})
    assert vistos["B1"]["resultado"] == "analisar" and "segunda vez" in vistos["B1"]["visto"]
    assert vistos["C1"]["visto"] == "O banner não tem botão de rejeitar."


def test_explicacao_dentro_do_rotulo_nao_vira_nome():
    texto = "Estatística Recomendados para a prefeitura contar quantas pessoas abrem cada página do site"
    opcoes = [{"nome": texto[:80], "texto": texto, "marcada": True, "travada": False}]
    robo = {"cliques": [], "opcoes": opcoes, "itens": avaliar_opcoes(opcoes), "aviso": "abertura", "botoes": {"configurar": ["Personalizar"]}}
    vistos = quesitos(com_botoes(False, True, robo=robo))
    assert vistos["B5"]["visto"].startswith("Cada categoria tem uma descrição")
    assert vistos["B7"]["visto"] == "Já vem ligado: Estatística Recomendados para a prefeitura…"


# Teste nas 10 cidades (28/12/2026): "Funcionais", travada e explicada como necessária, saía como opcional ligado
SITE_PRECISA = "Necessários para o funcionamento do site e de seus recursos básicos."


@pytest.mark.parametrize("nome, texto, travada, marketing_ligado, esperado", [
    ("Funcionais", SITE_PRECISA, True, False, "certo"),
    ("Funcionais", SITE_PRECISA, True, True, "corrigir"),  # a outra categoria continua apontada
    ("Funcionais", SITE_PRECISA, False, False, "corrigir"),  # dá para desligar: é opcional
    ("Funcionais", "Guardam suas preferências.", True, False, "corrigir"),  # só a trava não basta
    ("Funcionais", "Não são necessários para o funcionamento do site.", True, False, "corrigir"),
    ("Funcionais", "São necessários ao mapa da cidade.", True, False, "corrigir"),
    ("Estatísticas", SITE_PRECISA, True, False, "corrigir"),  # a explicação do site não basta
    ("Publicidade", SITE_PRECISA, True, False, "corrigir"),
])
def test_categoria_necessaria_com_outro_nome(nome, texto, travada, marketing_ligado, esperado):
    opcoes = [{"nome": nome, "texto": f"{nome} {texto}", "marcada": True, "travada": travada},
              {"nome": "Marketing", "texto": "Marketing Exibem anúncios.", "marcada": marketing_ligado, "travada": False}]
    robo = {"cliques": [], "opcoes": opcoes, "itens": avaliar_opcoes(opcoes), "aviso": "abertura", "botoes": {"configurar": ["Personalizar"]}}
    antes = [dict(i) for i in robo["itens"]]
    b7 = quesitos(com_botoes(False, True, robo=robo))["B7"]
    assert b7["resultado"] == esperado
    if esperado == "corrigir" and marketing_ligado:
        assert b7["visto"] == "Já vem ligado: Marketing."
    assert robo["itens"] == antes  # o que a visita guardou não muda


# Questão 61 (decidida em 19/12/2026): o B10 depende do tipo de lista, e não do número de opções
POR_COOKIE = "".join(f"<div><label><input type=checkbox> {nome}</label></div>" for nome in (
    '"_ga*" - Medição de visitas', '"avisosLidos" - Avisos que a pessoa já leu', '"ultimoLogin" - Dados do último acesso'))
PAGINAS["/uma-caixa-por-cookie"] = f"""<!doctype html><meta charset=utf-8><p>Prefeitura de Vila Fictícia</p>
<div id=aviso style="position:fixed;bottom:0;left:0;right:0;background:#fff">Usamos cookies.
 <button>Aceitar</button> <button>Rejeitar</button> <button onclick="painel.hidden = false">Personalizar</button>
 <div id=painel hidden>Escolha os cookies. {POR_COOKIE}</div></div>"""


def test_uma_caixa_por_cookie_e_para_analisar_e_nunca_para_corrigir(testar):
    robo, _ = testar("/uma-caixa-por-cookie")
    a = com_botoes(True, True, robo=robo)
    b10 = quesitos(a)["B10"]
    assert b10["visto"].startswith("São 3 opções, uma para cada cookie.") and b10["resultado"] == "analisar" and b10["sugestao"]
    assert "B10" not in {p["id"] for p in contar_achados(a)["problemas"]}


@pytest.mark.parametrize("nomes, resultado, trecho", [
    (["Necessários (sempre ativo)", "Analytics", "Cookies de terceiros", "Cookies não necessários"], "certo", "uma para cada tipo"),
    ([f"Cookies de marketing {n}" for n in range(12)], "certo", "São 12 opções"),  # o número não decide
    (["Necessários"], "certo", "Há 1 opção, para um tipo"),
    (["idioma", "_ga"], "analisar", "uma para cada cookie"),  # "idioma" foi visto na visita
    (["Necessários", "Marketing", "_ga", "_gid"], "analisar", "pelo menos 2 são cookies avulsos"),
    (["Google Analytics", "YouTube"], "analisar", "não deu para saber"),  # serviços: nem tipo, nem cookie
])
def test_b10_olha_o_tipo_de_lista(nomes, resultado, trecho):
    opcoes = [{"nome": n, "texto": n, "marcada": False, "travada": False} for n in nomes]
    robo = {"cliques": [], "opcoes": opcoes, "itens": avaliar_opcoes(opcoes), "aviso": "abertura", "botoes": {"configurar": ["Personalizar"]}}
    a = com_botoes(True, True, robo=robo)
    b10 = quesitos(a | {"cookies": [*a["cookies"], a["cookies"][0] | {"nome": "idioma"}]})["B10"]
    assert b10["resultado"] == resultado and trecho in b10["visto"]


def test_cancelar_para_o_robo(testar):
    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(ColetaCancelada):
        testar("/bom", cancelar)


@pytest.mark.parametrize("alvo, troca", [("localizar_chrome", lambda: None), ("navegador_comum", lambda *_: 1 / 0)])
def test_robo_que_nao_roda_nao_derruba_a_analise(tmp_path, monkeypatch, alvo, troca):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(navegador, alvo, troca)
    robo, fotos = cliques.testar_aviso("http://127.0.0.1:1", tmp_path, threading.Event())
    assert set(robo) == {"erro"} and fotos == {}
    a = com_botoes(True, True, robo=robo)
    assert resultados(a) == dict.fromkeys(DO_AVISO, "analisar")
    assert quesitos(a)["C1"]["nao_testado"] and quesitos(a)["C1"]["visto"].startswith(f"Não deu para testar. {robo['erro']}")


# O que não se aplica


def sem_aviso(b1: str) -> dict:
    a = auditoria()
    for i in a["itens"]:
        if i["id"][0] == "B":
            i |= {"conclusao": b1 if i["id"] == "B1" else "nao_verificado", "evidencias": [], "justificativa": "Nenhum banner."}
    a.pop("robo")
    return a


def test_sem_aviso_so_sobra_a_pergunta_se_ele_existe():
    a = sem_aviso("nao_conforme")
    aplica = {i for i, q in quesitos(a).items() if i[0] in "BC" and q["resultado"] != "nao_se_aplica"}
    assert aplica == {"B1"}
    assert contar_achados(a)["sem_resposta"] == []


def test_sem_certeza_se_ha_aviso_ninguem_diz_que_nao_se_aplica():
    a = sem_aviso("atencao")  # há sinais no código, mas nada visível
    assert "nao_se_aplica" not in resultados(a, [*DO_AVISO, "B2", "B3", "B4"]).values()
    a["robo"] = {"cliques": [], "itens": [], "aviso": None, "botoes": {}}  # o robô abriu duas vezes e não viu nada
    assert set(resultados(a).values()) == {"nao_se_aplica"}


@pytest.mark.parametrize("rejeitar, configurar, fora", [
    (True, False, {"B5", "B6", "B7", "B10"}), (False, True, {"B3", "C1", "C2"}), (True, True, set()),
])
def test_botao_que_falta_tira_so_o_que_depende_dele(rejeitar, configurar, fora):
    a = com_botoes(rejeitar, configurar)
    a.pop("robo")
    assert {i for i, q in quesitos(a).items() if q["resultado"] == "nao_se_aplica"} == fora


def test_analise_antiga_sem_robo_continua_abrindo():
    a = com_botoes(True, True)
    a.pop("robo")
    assert resultados(a) == dict.fromkeys(DO_AVISO, "analisar")
    assert all(quesitos(a)[i]["nao_testado"] for i in DO_AVISO)


def test_conclusoes_da_auditoria_nao_mudam():
    a = com_botoes(False, False, robo={"cliques": [], "itens": [], "aviso": "abertura", "botoes": {"recusar": ["Rejeitar"]}})
    antes = [dict(i) for i in a["itens"]]
    b2 = quesitos(a)["B2"]
    assert b2["resultado"] == "analisar" and "“Rejeitar”" in b2["visto"]
    assert a["itens"] == antes


def test_site_so_com_necessarios_recebe_ressalva_e_nao_acusacao():
    b7 = {"id": "B7", "conclusao": "nao_conforme", "justificativa": "Ligada.", "evidencias": ["Desempenho"], "confirmar": True}
    a = com_botoes(True, True, robo={"cliques": [], "itens": [b7], "aviso": "abertura", "botoes": {"configurar": ["Configurar"]}})
    assert quesitos(a)["B7"]["resultado"] == "corrigir"
    for i in a["itens"]:
        if i["id"] in ("A1", "A2", "A3", "A4"):
            i["conclusao"] = "conforme"
    assert quesitos(a)["B7"]["resultado"] == "analisar"
    assert "B7" not in {p["id"] for p in contar_achados(a)["problemas"] if p["grau"] == "corrigir"}


# A regra do cookie que guarda a escolha


def cookie(nome, categoria=None):
    return {"nome": nome, "dominio": "www.vilaficticia.example", "categoria": categoria}


def test_cookie_que_guarda_a_recusa_nao_e_suspeito():
    avaliar = lambda antes, depois: avaliar_c1(antes, depois, cliques.GUARDA_A_ESCOLHA)["conclusao"]
    assert avaliar([], [cookie("vf_cookie_consent")]) == "conforme"
    assert avaliar([cookie("vf_cookie_consent")], [cookie("vf_cookie_consent")]) == "atencao"  # já existia antes
    assert avaliar([], [cookie("consent_ads", "publicidade")]) == "nao_conforme"  # a base conhece: manda a base
    assert avaliar_c1([], [cookie("vf_cookie_consent")])["conclusao"] == "atencao"  # na pesquisa, a regra era outra


def test_explicacao_abaixo_do_titulo_tambem_e_lida(testar):
    """Há painel em que o botão fica ao lado do título, e o texto vem em outro bloco."""
    robo, _ = testar("/titulo-separado")
    assert [o["nome"] for o in robo["opcoes"]] == ["Cookies funcionais", "Cookies de desempenho"]
    b5 = quesitos(com_botoes(True, True, robo=robo))["B5"]
    assert b5["visto"].startswith("Cada categoria tem uma descrição") and "necessários ao mapa" in b5["evidencias"][0]
    assert resultados(com_botoes(True, True, robo=robo))["B7"] == "corrigir"


# Os testes que só a aplicação faz: mudar de ideia (B9), explicações recolhidas (B5) e destaque na tela (B3)

VOLTA = """<!doctype html><meta charset=utf-8><p>Prefeitura de Vila Fictícia</p>
<div id=aviso hidden style="position:fixed;bottom:0;left:0;right:0;background:#fff">Usamos cookies.
 <button onclick="escolher('sim')">Aceitar</button> <button onclick="escolher('nao')">Rejeitar</button></div>
MUDAR
<footer><a href="/politica">Política de privacidade</a></footer>
<script>
function escolher(x) { document.cookie = 'escolha=' + x; aviso.hidden = true; }
if (!document.cookie.includes('escolha=')) aviso.hidden = false;
</script>"""
PAGINAS["/volta-pelo-icone"] = VOLTA.replace("MUDAR", (
    '<button aria-label="Preferências de cookies" onclick="aviso.hidden = false" '
    'style="position:fixed;left:8px;top:8px;width:32px;height:32px">🍪</button>'))
PAGINAS["/volta-pelo-menu"] = VOLTA.replace("MUDAR", (  # dois cliques: um painel geral do site, depois a opção
    '<div style="position:fixed;right:8px;top:8px"><button aria-label="Configurações" onclick="menu.hidden = false">⚙</button>'
    '<div id=menu hidden><label><input type=checkbox> Modo escuro</label> Preferências de cookies '
    '<button id=gerenciar-cookies onclick="aviso.hidden = false">Gerenciar</button></div></div>'))
PAGINAS["/sem-volta"] = VOLTA.replace("MUDAR", "")
PAGINAS["/icone-coberto"] = VOLTA.replace("MUDAR", (  # depois da escolha, uma janela do site cobre a página
    '<button aria-label="Preferências de cookies" onclick="aviso.hidden = false" '
    'style="position:fixed;left:8px;top:8px;width:32px;height:32px">🍪</button>'
    '<div id=campanha hidden style="position:fixed;inset:0;z-index:9;background:#fffc">Colabore com a campanha!</div>'
    '<script>if (document.cookie.includes("escolha=")) campanha.hidden = false;</script>'))
PAGINAS["/volta-por-icone-sem-texto"] = VOLTA.replace("MUDAR", (  # só a marca no código e uma dica que fala de política
    '<div class="cookies-aceitos abrir-preferencias" data-tooltip="Política de Cookies e Privacidade" onclick="aviso.hidden = false" '
    'style="position:fixed;right:8px;top:8px;width:32px;height:32px;background:#333"><span class="icone-cookie"></span></div>'))
PAGINAS["/explicacao-recolhida"] = """<!doctype html><meta charset=utf-8><div id=cookies>Usamos cookies.
<button onclick="painel.hidden = false">Configurar</button> <button>Rejeitar</button>
<div id=painel hidden>
 <div><label><input type=checkbox checked disabled> Necessários</label>
  <details><summary>Ver mais</summary>Mantêm a sessão aberta.</details></div>
 <div><label><input type=checkbox> Desempenho</label>
  <button aria-expanded=false onclick="this.setAttribute('aria-expanded', 'true'); this.nextElementSibling.hidden = false">+</button>
  <p hidden>Contam as visitas.</p></div>
</div></div>"""
PAGINAS["/servicos-recolhidos"] = """<!doctype html><meta charset=utf-8><div class=cookie-modal>Usamos cookies.
<button onclick="painel.hidden = false">Configurar</button> <button>Rejeitar</button>
<ul id=painel hidden><li><input type=checkbox id=tipo><label for=tipo>Analytics</label>
 <div><a href="#" onclick="servicos.hidden = false; return false">↓ 2 serviços</a>
 <ul id=servicos hidden><li><label><input type=checkbox> Google Analytics</label> Conta as visitas.</li>
 <li><label><input type=checkbox> Hotjar</label> Grava os cliques.</li></ul></div></li></ul></div>"""
PAGINAS["/destaque-desigual"] = """<!doctype html><meta charset=utf-8><div style="background:#fff;padding:16px">Usamos cookies.
<button style="background:#0a58ca;color:#fff;border:0;padding:12px 32px;font-size:16px">Aceitar todos</button>
<a href="#" onclick="return false" style="color:#aaa;font-size:11px">rejeitar</a></div>"""


def test_a_escolha_volta_por_um_icone_sem_texto(testar):
    robo, fotos = testar("/volta-pelo-icone")
    assert robo["mudar"] == {"tentados": ["Preferências de cookies"], "reabriu": True}
    assert "5-mudar" in fotos
    robo["fotos"] = {"codigo": "x", "nomes": sorted(fotos)}  # como a visita guarda
    b9 = quesitos(com_botoes(True, False, robo=robo))["B9"]
    assert b9["resultado"] == "certo" and b9["sugestao"]  # decisão de 19/12/2026: achar basta, mesmo se for quase escondido
    assert b9["visto"].startswith("Depois de recusar, clicamos em “Preferências de cookies” e a escolha abriu de novo.")
    assert b9["fotos"] == ["4-recarregado", "5-mudar"]


def test_a_escolha_volta_depois_de_dois_cliques(testar):
    robo, _ = testar("/volta-pelo-menu")
    assert robo["mudar"] == {"tentados": ["Configurações", "Gerenciar"], "reabriu": True}
    assert "nessa ordem" in quesitos(com_botoes(True, False, robo=robo))["B9"]["visto"]


def test_icone_sem_texto_que_fala_de_politica_tambem_e_testado(testar):
    robo, _ = testar("/volta-por-icone-sem-texto")
    assert robo["mudar"] == {"tentados": ["Política de Cookies e Privacidade"], "reabriu": True}


def test_janela_do_site_que_cobre_o_icone_nao_e_fechada(testar):
    robo, _ = testar("/icone-coberto")
    assert robo["mudar"] == {"tentados": ["Preferências de cookies"], "reabriu": False, "coberto": True}
    b9 = quesitos(com_botoes(True, False, robo=robo))["B9"]
    assert b9["visto"].startswith("Achamos “Preferências de cookies”, mas outra janela do site cobria")


def test_sem_jeito_de_mudar_a_escolha_nao_vira_acusacao(testar):
    """O link da política leva a outra página: não conta como reabrir a escolha."""
    robo, fotos = testar("/sem-volta")
    assert robo["mudar"] == {"tentados": [], "reabriu": False} and "5-mudar" not in fotos
    b9 = quesitos(com_botoes(True, False, robo=robo))["B9"]
    assert b9["resultado"] == "analisar" and b9["visto"].startswith("Não achamos um jeito de mudar a escolha")


def test_explicacao_recolhida_e_aberta_sem_mexer_nas_caixas(testar):
    robo, _ = testar("/explicacao-recolhida")
    assert robo["explicacoes_abertas"] == 2
    assert [(o["nome"], o["marcada"]) for o in robo["opcoes"]] == [("Necessários", True), ("Desempenho", False)]
    vistos = quesitos(com_botoes(True, True, robo=robo))
    assert vistos["B5"]["visto"] == "Cada categoria tem uma descrição. Parte estava recolhida: abrimos para ler."
    assert "Mantêm a sessão" in vistos["B5"]["evidencias"][0] and "Contam as visitas" in vistos["B5"]["evidencias"][1]
    assert vistos["B7"]["resultado"] == "certo"


def test_servicos_recolhidos_sao_abertos_sem_virar_tipos_novos(testar):
    """Abrir a lista de serviços mostra uma caixa para cada um: os tipos continuam os de antes."""
    robo, _ = testar("/servicos-recolhidos")
    assert robo["explicacoes_abertas"] == 1 and [o["nome"] for o in robo["opcoes"]] == ["Analytics"]
    b5 = quesitos(com_botoes(True, True, robo=robo))["B5"]
    assert b5["visto"] == "Só lemos os nomes das categorias. Abrimos o que estava recolhido: veja na foto se há descrição."


def test_destaque_medido_na_tela(testar):
    (igual, _), (desigual, _) = testar("/bom"), testar("/destaque-desigual")
    assert set(igual["destaque"]) == set(desigual["destaque"]) == {"aceitar", "recusar"}
    b3 = lambda robo: quesitos(com_botoes(True, True, robo=robo))["B3"]
    assert b3(igual)["resultado"] == "certo" and b3(igual)["sugestao"]
    assert b3(desigual)["resultado"] == "analisar"
    assert "não parece um botão" in b3(desigual)["visto"] and "pode ser ❌" in b3(desigual)["visto"]


# Questão 60 (decidida em 18/12/2026): sem "Rejeitar", recusar pelo painel, e nunca clicar em "Aceitar"

PAINEL = """<!doctype html><meta charset=utf-8><p>Prefeitura de Vila Fictícia</p>
<div id=aviso hidden style="position:fixed;bottom:0;left:0;right:0;background:#fff">Usamos cookies.
 <button onclick="escolher(true)">Aceitar</button> <button onclick="painel.hidden = false">Personalizar</button>
 <div id=painel hidden>
  <div><label><input type=checkbox checked disabled> Necessários</label></div>
  <div><label><input type=checkbox id=desempenho checked> Desempenho</label></div>
  SALVAR
 </div></div>
<button aria-label="Preferências de cookies" onclick="aviso.hidden = false; painel.hidden = false"
 style="position:fixed;left:8px;top:8px;width:32px;height:32px">🍪</button>
<script>
function escolher(tudo) { document.cookie = 'escolha=' + (tudo || desempenho.checked ? 'sim' : 'nao'); aviso.hidden = true; }
const escolha = (document.cookie.match(/escolha=(\\w+)/) || [])[1];
if (!escolha) aviso.hidden = false;
SCRIPT
</script>"""
COM_SALVAR = PAINEL.replace("SALVAR", '<button onclick="escolher(false)">Salvar preferências</button>')
PAGINAS["/painel-que-respeita"] = COM_SALVAR.replace("SCRIPT", f"if (escolha === 'sim') {{ {CARREGAR_GA} }}")
PAGINAS["/painel-que-ignora"] = COM_SALVAR.replace("Salvar preferências", "Salvar").replace("SCRIPT", f"document.cookie = '_ga=1'; {CARREGAR_GA} {ENVIAR_GA}")
PAGINAS["/painel-sem-salvar"] = PAINEL.replace("SALVAR", "").replace("SCRIPT", "")
PAGINAS["/painel-aceitar-selecionados"] = PAINEL.replace(
    "SALVAR", '<button onclick="escolher(false)">Aceitar selecionados</button>').replace("SCRIPT", "")


def test_sem_rejeitar_a_recusa_e_feita_pelo_painel(testar):
    (bom, fotos), (ruim, _) = testar("/painel-que-respeita"), testar("/painel-que-ignora")
    assert bom["cliques"] == ["configurar: Personalizar", "configurar: Personalizar", "salvar: Salvar preferências"]
    assert not any(c.startswith("aceitar") for c in bom["cliques"] + ruim["cliques"])
    assert ruim["cliques"][-1] == "salvar: Salvar"  # só "Salvar", sem "preferências"
    assert bom["pelo_painel"] == ["Desempenho"] and "3-recusado" in fotos
    a, b = com_botoes(False, True, robo=bom), com_botoes(False, True, robo=ruim)
    assert {i: resultados(a)[i] for i in ("B9", "C1", "C2")} == {"B9": "certo", "C1": "certo", "C2": "certo"}
    assert {i: resultados(b)[i] for i in ("C1", "C2")} == {"C1": "corrigir", "C2": "corrigir"}
    c1 = quesitos(b)["C1"]["visto"]
    assert c1.startswith("Sem “Rejeitar” no banner, recusamos pelo painel: desligamos Desempenho e salvamos. ")
    assert bom["mudar"]["reabriu"] and "Depois de recusar, clicamos em “Preferências de cookies”" in quesitos(a)["B9"]["visto"]


@pytest.mark.parametrize("caminho", ["/painel-sem-salvar", "/painel-aceitar-selecionados"])
def test_painel_sem_botao_de_salvar_fica_para_uma_pessoa(testar, caminho):
    """Também quando o botão de salvar se chama "Aceitar selecionados": a ferramenta nunca clica em "Aceitar"."""
    robo, _ = testar(caminho)
    assert robo["painel"] == "Não achamos o botão de salvar a escolha no painel."
    assert not any(c.startswith(("aceitar", "salvar")) for c in robo["cliques"])
    vistos = quesitos(com_botoes(False, True, robo=robo))
    assert vistos["C1"]["nao_testado"] and vistos["B9"]["nao_testado"]
    assert vistos["C1"]["visto"].startswith("Não deu para testar. Sem “Rejeitar”, abrimos o painel, mas não achamos como salvar a escolha.")


def test_analise_antiga_sem_rejeitar_continua_como_antes():
    """Robô de antes da questão 60: não tentou o painel, e o C1 não se aplica."""
    robo = {"cliques": ["configurar: Personalizar"], "itens": [], "aviso": "abertura", "botoes": {"configurar": ["Personalizar"]}}
    vistos = quesitos(com_botoes(False, True, robo=robo))
    assert vistos["C1"]["resultado"] == "nao_se_aplica" and vistos["B9"]["nao_testado"]
