import json
from collections import Counter
from pathlib import Path

import pytest

from auditor.leitor import Beacon, Coleta, CookieBruto, ErroDeLeitura, ler_inspecao
from auditor.normalizador import FiltroEasyPrivacy, Situacao, dominio_registravel, normalizar

DADOS = Path(__file__).parent / "dados"


@pytest.fixture(scope="session")
def filtro():
    return FiltroEasyPrivacy()


@pytest.fixture
def com_rastreadores(filtro):
    return normalizar(ler_inspecao(DADOS / "site-com-rastreadores.json"), filtro)


@pytest.fixture
def so_sessao(filtro):
    return normalizar(ler_inspecao(DADOS / "site-so-sessao.json"), filtro)


def coleta(*cookies, inicial="https://www.cidade.sp.gov.br", final=None, beacons=()):
    return Coleta(inicial, final or inicial, None, None, None, None, cookies, beacons)


def cookie(**campos):
    padrao = dict(
        nome="c", dominio="www.cidade.sp.gov.br", tamanho=10, expira=-1, validade_dias=None,
        categoria=None, origem="https://www.cidade.sp.gov.br/", via_script=False,
    )
    return CookieBruto(**(padrao | campos))


# Achados dos testes reais


def test_contagem_por_situacao(com_rastreadores):
    assert Counter(c.situacao for c in com_rastreadores.cookies) == {
        Situacao.GRAVADO: 10,
        Situacao.REJEITADO: 4,
        Situacao.TEMPORARIO: 1,
    }


def test_rejeitados_sao_os_de_sufixo_publico(com_rastreadores):
    rejeitados = com_rastreadores.com_situacao(Situacao.REJEITADO)
    assert {c.dominio for c in rejeitados} == {"gov.br", "sp.gov.br"}


def test_temporario_e_o_cookie_de_teste_do_youtube(com_rastreadores):
    [temporario] = com_rastreadores.com_situacao(Situacao.TEMPORARIO)
    assert temporario.nome == "TESTCOOKIESENABLED"


def test_ga_fica_no_dominio_do_site_mas_vem_de_terceiro(com_rastreadores):
    [ga] = [c for c in com_rastreadores.com_situacao(Situacao.GRAVADO) if c.nome == "_ga"]
    assert ga.dominio_proprio
    assert ga.origem_propria is False
    assert ga.rastreador
    assert ga.categoria == "desempenho"
    assert ga.validade_dias == 400


def test_requisicoes_a_rastreadores(com_rastreadores):
    assert len(com_rastreadores.rastreadores) == 6
    assert "doubleclick.net" in {r.dominio for r in com_rastreadores.rastreadores}


def test_site_so_com_cookies_de_sessao(so_sessao):
    assert {c.nome for c in so_sessao.cookies} == {"PHPSESSID", "cookie_sem_classificacao"}
    for c in so_sessao.cookies:
        assert c.situacao == Situacao.GRAVADO
        assert c.sessao
        assert c.dominio_proprio  # inclusive o de www3, que o WEC trata como terceiro
        assert not c.rastreador
        assert c.categoria is None
    assert so_sessao.rastreadores == ()


# Regras


@pytest.mark.parametrize(
    ("host", "esperado"),
    [
        ("www3.cidade.sp.gov.br", "cidade.sp.gov.br"),
        ("cidade.sp.gov.br", "cidade.sp.gov.br"),
        ("www.youtube.com", "youtube.com"),
        ("sp.gov.br", "sp.gov.br"),
    ],
)
def test_dominio_registravel(host, esperado):
    assert dominio_registravel(host) == esperado


def test_outra_prefeitura_e_terceiro(filtro):
    [c] = normalizar(coleta(cookie(dominio="outra.sp.gov.br")), filtro).cookies
    assert not c.dominio_proprio


def test_redirecionamento_para_outro_dominio_mantem_os_dois_como_proprios(filtro):
    r = normalizar(
        coleta(cookie(), cookie(dominio="novo.sp.gov.br"), final="https://novo.sp.gov.br/"), filtro
    )
    assert all(c.dominio_proprio for c in r.cookies)


def test_sem_origem_usa_o_dominio_para_achar_rastreador(filtro):
    r = normalizar(
        coleta(
            cookie(origem=None, dominio="stats.g.doubleclick.net"),
            cookie(origem=None),
        ),
        filtro,
    )
    assert [c.rastreador for c in r.cookies] == [True, False]
    assert all(c.origem_propria is None for c in r.cookies)


def test_cookie_http_acha_regra_que_so_vale_para_imagem(filtro):
    pixel = "https://stats.g.doubleclick.net/"
    r = normalizar(coleta(cookie(origem=pixel, dominio="doubleclick.net")), filtro)
    assert r.cookies[0].rastreador


def test_lista_fanboy_nao_conta(filtro):
    b = Beacon("https://exemplo.com/botao.js", "fanboy-annoyance.txt")
    assert normalizar(coleta(beacons=(b,)), filtro).rastreadores == ()


# Leitura


def test_arquivo_incompleto_da_erro(tmp_path):
    arquivo = tmp_path / "inspection.json"
    arquivo.write_text(json.dumps({"targetUrl": "https://a.sp.gov.br"}), encoding="utf-8")
    with pytest.raises(ErroDeLeitura, match="cookies"):
        ler_inspecao(arquivo)


def test_json_invalido_da_erro(tmp_path):
    arquivo = tmp_path / "inspection.json"
    arquivo.write_text("{", encoding="utf-8")
    with pytest.raises(ErroDeLeitura):
        ler_inspecao(arquivo)
