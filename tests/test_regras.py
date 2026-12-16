import json
from dataclasses import replace
from pathlib import Path

import pytest

from auditor.carga import Carga, ler_carga
from auditor.leitor import Beacon, Coleta, CookieBruto, ItemLocalStorage, ler_inspecao
from auditor.normalizador import FiltroEasyPrivacy, normalizar
from auditor.regras import Conclusao, avaliar_bloco_a
from auditor.saida import gravar, montar

DADOS = Path(__file__).parent / "dados"
SITE = "https://www.cidade.sp.gov.br/"
GTAG = "https://www.googletagmanager.com/gtag/js?id=G-X"

FILTRO = FiltroEasyPrivacy()


def avaliar(coleta):
    return {i.id: i for i in avaliar_bloco_a(coleta, normalizar(coleta, FILTRO))}


def coleta(*cookies, beacons=(), **campos):
    padrao = dict(
        url_inicial=SITE, url_final=SITE, inicio=None, versao_wec=None, versao_navegador=None,
        versao_node=None, cookies=cookies, beacons=tuple(Beacon(u, "easyprivacy.txt") for u in beacons),
        usou_base_de_cookies=True,
    )
    return Coleta(**(padrao | campos))


def cookie(categoria, dominio="cidade.sp.gov.br", origem=SITE, **campos):
    padrao = dict(nome="c", tamanho=10, expira=-1, validade_dias=None, via_script=False)
    return CookieBruto(dominio=dominio, categoria=categoria, origem=origem, **(padrao | campos))


# Achados dos testes reais


def test_site_com_rastreadores():
    itens = avaliar(ler_inspecao(DADOS / "site-com-rastreadores.json"))
    assert {k: i.conclusao for k, i in itens.items()} == {
        "A1": Conclusao.NAO_CONFORME,
        "A2": Conclusao.NAO_CONFORME,
        "A3": Conclusao.NAO_CONFORME,
        "A4": Conclusao.CONFORME,
        "A5": Conclusao.DESCRITIVO,
        "A6": Conclusao.ATENCAO,
        "A7": Conclusao.DESCRITIVO,
    }
    assert "https://www.google.com.br/ads/ga-audiences" in itens["A3"].evidencias
    assert "_ga (cidade-a.sp.gov.br)" in itens["A3"].evidencias
    assert len(itens["A7"].evidencias) == 17


def test_site_so_com_sessao_sem_base_de_cookies_nao_afirma_conformidade():
    itens = avaliar(ler_inspecao(DADOS / "site-so-sessao.json"))
    assert itens["A1"].conclusao == Conclusao.CONFORME  # não há nenhum cookie de terceiro
    for id_ in ("A2", "A3", "A4"):
        assert itens[id_].conclusao == Conclusao.NAO_VERIFICADO


def test_site_so_com_sessao_com_base_de_cookies_e_conforme():
    c = replace(ler_inspecao(DADOS / "site-so-sessao.json"), usou_base_de_cookies=True)
    itens = avaliar(c)
    for id_ in ("A1", "A2", "A3", "A4"):
        assert itens[id_].conclusao == Conclusao.CONFORME


# Regra do A3: só é não conforme com sinal de publicidade


def test_analytics_sem_publicidade_e_atencao_e_nao_contamina_a1_nem_a2():
    itens = avaliar(
        coleta(
            cookie("desempenho", origem=GTAG, via_script=True),
            cookie("desempenho", dominio="hotjar.com", origem="https://static.hotjar.com/c.js"),
            beacons=[GTAG, "https://analytics.google.com/g/collect?cid=1"],
        )
    )
    assert itens["A3"].conclusao == Conclusao.ATENCAO
    assert itens["A1"].conclusao == Conclusao.CONFORME
    assert itens["A2"].conclusao == Conclusao.CONFORME


@pytest.mark.parametrize(
    "sinal",
    ["https://www.google.com.br/ads/ga-audiences?v=1", "https://stats.g.doubleclick.net/g/collect?v=2"],
)
def test_analytics_com_publicidade_e_nao_conforme(sinal):
    itens = avaliar(coleta(cookie("desempenho", origem=GTAG, via_script=True), beacons=[GTAG, sinal]))
    assert itens["A3"].conclusao == Conclusao.NAO_CONFORME
    assert itens["A2"].conclusao == Conclusao.NAO_CONFORME


@pytest.mark.parametrize(
    ("com_clarity", "nome", "esperado"),
    [
        (True, "MUID", Conclusao.NAO_CONFORME),
        (True, "CLID", Conclusao.ATENCAO),  # Clarity sem o cookie de publicidade
        (False, "MUID", Conclusao.ATENCAO),  # MUID de outro recurso da Microsoft
    ],
)
def test_clarity_com_muid_e_nao_conforme(com_clarity, nome, esperado):
    categoria = "publicidade" if nome == "MUID" else "desempenho"
    itens = avaliar(
        coleta(
            cookie("desempenho", origem=GTAG, via_script=True),
            cookie(categoria, "bing.com", "https://c.bing.com/c.gif", nome=nome),
            hosts_contatados=("www.clarity.ms",) if com_clarity else (),
        )
    )
    assert itens["A3"].conclusao == esperado
    assert ("MUID (bing.com)" in itens["A3"].evidencias) == (esperado == Conclusao.NAO_CONFORME)


def test_anuncio_sem_relacao_com_o_analytics_nao_muda_o_a3():
    itens = avaliar(
        coleta(
            cookie("desempenho", origem=GTAG, via_script=True),
            hosts_contatados=("googleads.g.doubleclick.net",),
        )
    )
    assert itens["A2"].conclusao == Conclusao.NAO_CONFORME
    assert itens["A3"].conclusao == Conclusao.ATENCAO


# Demais regras


@pytest.mark.parametrize(
    ("categoria", "esperado"),
    [
        ("necessario", Conclusao.CONFORME),
        ("publicidade", Conclusao.NAO_CONFORME),
        ("funcionalidade", Conclusao.NAO_CONFORME),
        ("funcional_ou_necessario", Conclusao.ATENCAO),
        (None, Conclusao.ATENCAO),
    ],
)
def test_a1_conforme_a_categoria(categoria, esperado):
    c = cookie(categoria, dominio="terceiro.com", origem="https://terceiro.com/")
    assert avaliar(coleta(c))["A1"].conclusao == esperado


def test_cookie_que_nao_ficou_gravado_nao_conta():
    c = cookie("publicidade", dominio="terceiro.com", tamanho=None, expira=None)
    itens = avaliar(coleta(c))
    assert itens["A1"].conclusao == Conclusao.CONFORME
    assert itens["A2"].conclusao == Conclusao.CONFORME
    assert itens["A5"].evidencias == ()


def test_rede_social_e_nao_conforme():
    itens = avaliar(coleta(hosts_contatados=("connect.facebook.net",)))
    assert itens["A2"].conclusao == Conclusao.NAO_CONFORME


def test_dominio_parecido_nao_e_confundido():
    itens = avaliar(coleta(hosts_contatados=("netflix.com", "notfacebook.com")))
    assert itens["A2"].conclusao == Conclusao.CONFORME


def test_cookie_sem_classificacao_criado_por_terceiro_pede_analise():
    itens = avaliar(coleta(cookie(None, origem="https://terceiro.com/x.js", via_script=True)))
    assert itens["A2"].conclusao == Conclusao.ATENCAO
    assert itens["A3"].conclusao == Conclusao.ATENCAO


def test_analitico_proprio_e_atencao_so_no_a4():
    itens = avaliar(coleta(cookie("desempenho")))
    assert itens["A4"].conclusao == Conclusao.ATENCAO
    assert itens["A3"].conclusao == Conclusao.CONFORME


def test_a6_localstorage():
    proprio = ItemLocalStorage("menu", SITE + "menu.js")
    terceiro = ItemLocalStorage("id", "https://terceiro.com/x.js")
    assert avaliar(coleta(local_storage=(proprio,)))["A6"].conclusao == Conclusao.CONFORME
    item = avaliar(coleta(local_storage=(proprio, terceiro)))["A6"]
    assert item.conclusao == Conclusao.ATENCAO
    assert item.evidencias == ("id (https://terceiro.com/x.js)",)


def test_pagina_que_nao_carregou_nao_e_avaliada():
    itens = avaliar(coleta(paginas_com_falha=1))
    assert len(itens) == 7
    assert {i.conclusao for i in itens.values()} == {Conclusao.NAO_VERIFICADO}


def test_pagina_incompleta_mantem_achados_mas_nao_afirma_conformidade():
    itens = avaliar(
        coleta(cookie("publicidade", dominio="terceiro.com"), carga=Carga(total=100, com_erro=27))
    )
    assert itens["A1"].conclusao == Conclusao.NAO_CONFORME
    assert itens["A4"].conclusao == Conclusao.NAO_VERIFICADO
    assert itens["A6"].conclusao == Conclusao.NAO_VERIFICADO


def test_ler_carga_usa_a_ultima_resposta_e_ignora_404(tmp_path):
    respostas = [
        ("https://a/x.js?v=1", 503), ("https://a/x.js?v=1", 200),  # recuperou
        ("https://a/y.css", 503), ("https://a/z.js", 404), ("https://a/foto.png", 503),
    ]
    har = tmp_path / "requests.har"
    entradas = [{"request": {"url": u}, "response": {"status": s}} for u, s in respostas]
    har.write_text(json.dumps({"log": {"entries": entradas}}), encoding="utf-8")
    assert ler_carga(har) == Carga(total=3, com_erro=1)
    assert ler_carga(har).incompleta
    assert ler_carga(tmp_path / "nao-existe.har") is None


@pytest.mark.parametrize(
    ("status", "recusada"), [((200, 200), False), ((200, 403), True), ((307, 200), False), ((503, 200), True)]
)
def test_abertura_da_pagina_recusada(tmp_path, status, recusada):
    har = tmp_path / "requests.har"
    entradas = [{"request": {"url": SITE}, "response": {"status": s}} for s in status]
    entradas.append({"request": {"url": "https://outro.com/"}, "response": {"status": 403}})  # não é a página
    har.write_text(json.dumps({"log": {"entries": entradas}}), encoding="utf-8")
    carga = ler_carga(har, (SITE.rstrip("/"),))
    assert (carga.pagina_recusada, carga.incompleta) == (recusada, recusada)
    assert ("recusou" in carga.motivo) == recusada


@pytest.mark.parametrize(("com_erro", "incompleta"), [(0, False), (5, False), (6, True)])
def test_limite_de_pagina_incompleta(com_erro, incompleta):
    assert Carga(100, com_erro).incompleta == incompleta


# Saída


def test_json_gravado(tmp_path):
    c = ler_inspecao(DADOS / "site-com-rastreadores.json")
    r = normalizar(c, FILTRO)
    arquivo = tmp_path / "resultados" / "cidade.json"
    gravar(montar(c, r, avaliar_bloco_a(c, r)), arquivo)
    texto = arquivo.read_text(encoding="utf-8")
    dados = json.loads(texto)
    assert dados["cookies_por_situacao"] == {"gravado": 10, "rejeitado": 4, "temporario": 1}
    assert dados["itens"][0]["conclusao"] == "nao_conforme"
    assert all(i["base_legal"] for i in dados["itens"])
    assert dados["versoes"]["easyprivacy"] == "202602230940"
    assert "parecer jurídico" in dados["aviso"]
    assert "?" not in texto  # parâmetros de URL podem identificar o visitante
