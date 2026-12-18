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
from test_robo import PAGINAS, servidor  # noqa: F401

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
    certos = {"B5": "analisar", "B6": "certo", "B8": "certo", "B9": "analisar", "B10": "informacao"}
    assert resultados(a) == certos | {"B7": "certo", "C1": "certo", "C2": "certo"}
    assert resultados(b) == certos | {"B7": "corrigir", "C1": "corrigir", "C2": "corrigir"}
    assert all(quesitos(a)[i]["sugestao"] for i in DO_AVISO)
    assert quesitos(b)["C1"]["visto"] == "Continuam depois de rejeitar: _ga."
    assert quesitos(b)["C2"]["visto"] == "Ainda recebem dados: Google Analytics."
    b5 = quesitos(a)["B5"]
    assert b5["visto"].startswith("Cada tipo tem uma explicação") and "Contam as visitas" in " ".join(b5["evidencias"])

    novos = lambda x: {p["id"] for p in contar_achados(x)["problemas"]} & set(DO_AVISO)
    assert novos(a) == set() and novos(b) == {"B7", "C1", "C2"}


def test_aviso_so_com_aceitar_nao_recebe_clique(testar):
    robo, fotos = testar("/so-aceitar")
    assert robo["cliques"] == [] and sorted(fotos) == ["1-antes"]
    assert resultados(auditoria() | {"robo": robo}) == dict.fromkeys(DO_AVISO, "nao_se_aplica") | {"B8": "certo", "B9": "a_mao"}


def test_aviso_que_so_aparece_na_segunda_vez(testar):
    robo, _ = testar("/atrasado")
    assert robo["aviso"] == "recarga"
    vistos = quesitos(sem_aviso("atencao") | {"robo": robo})
    assert vistos["B1"]["resultado"] == "analisar" and "segunda vez" in vistos["B1"]["visto"]
    assert vistos["C1"]["visto"] == "O aviso não tem botão de rejeitar."


def test_explicacao_dentro_do_rotulo_nao_vira_nome():
    texto = "Estatística Recomendados para a prefeitura contar quantas pessoas abrem cada página do site"
    opcoes = [{"nome": texto[:80], "texto": texto, "marcada": True, "travada": False}]
    robo = {"cliques": [], "opcoes": opcoes, "itens": avaliar_opcoes(opcoes), "aviso": "abertura", "botoes": {"configurar": ["Personalizar"]}}
    vistos = quesitos(com_botoes(False, True, robo=robo))
    assert vistos["B5"]["visto"].startswith("Cada tipo tem uma explicação")
    assert vistos["B7"]["visto"] == "Já vem ligado: Estatística Recomendados para a prefeitura…"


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
    assert resultados(a) == dict.fromkeys(DO_AVISO, "a_mao")
    assert quesitos(a)["C1"]["visto"].startswith(robo["erro"])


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
    assert resultados(a) == dict.fromkeys(DO_AVISO, "a_mao")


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
    assert b5["visto"].startswith("Cada tipo tem uma explicação") and "necessários ao mapa" in b5["evidencias"][0]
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
    assert b9["resultado"] == "analisar" and b9["sugestao"]  # achar o ícone não prova que ele é fácil de ver
    assert b9["visto"].startswith("Depois de rejeitar, clicamos em “Preferências de cookies” e a escolha abriu de novo.")
    assert b9["fotos"] == ["4-recarregado", "5-mudar"]


def test_a_escolha_volta_depois_de_dois_cliques(testar):
    robo, _ = testar("/volta-pelo-menu")
    assert robo["mudar"] == {"tentados": ["Configurações", "Gerenciar"], "reabriu": True}
    assert "nessa ordem" in quesitos(com_botoes(True, False, robo=robo))["B9"]["visto"]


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
    assert vistos["B5"]["visto"] == "Cada tipo tem uma explicação. Parte estava recolhida: abrimos para ler. Leia e diga se está clara."
    assert "Mantêm a sessão" in vistos["B5"]["evidencias"][0] and "Contam as visitas" in vistos["B5"]["evidencias"][1]
    assert vistos["B7"]["resultado"] == "certo"


def test_servicos_recolhidos_sao_abertos_sem_virar_tipos_novos(testar):
    """Abrir a lista de serviços mostra uma caixa para cada um: os tipos continuam os de antes."""
    robo, _ = testar("/servicos-recolhidos")
    assert robo["explicacoes_abertas"] == 1 and [o["nome"] for o in robo["opcoes"]] == ["Analytics"]
    b5 = quesitos(com_botoes(True, True, robo=robo))["B5"]
    assert b5["visto"] == "Só lemos os nomes dos tipos. Abrimos o que estava recolhido: veja na foto se há explicação."


def test_destaque_medido_na_tela(testar):
    (igual, _), (desigual, _) = testar("/bom"), testar("/destaque-desigual")
    assert set(igual["destaque"]) == set(desigual["destaque"]) == {"aceitar", "recusar"}
    b3 = lambda robo: quesitos(com_botoes(True, True, robo=robo))["B3"]
    assert b3(igual)["resultado"] == "certo" and b3(igual)["sugestao"]
    assert b3(desigual)["resultado"] == "analisar"
    assert "não parece um botão" in b3(desigual)["visto"] and "pode ser ❌" in b3(desigual)["visto"]
