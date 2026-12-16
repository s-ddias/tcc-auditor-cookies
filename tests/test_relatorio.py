import re
from dataclasses import replace
from pathlib import Path

import pytest

from auditor.banner import detectar_banner
from auditor.carga import Carga
from auditor.leitor import ler_inspecao
from auditor.normalizador import FiltroEasyPrivacy, normalizar
from auditor.regras import avaliar_bloco_a
from auditor.regras_banner import TITULOS, avaliar_bloco_b
from auditor.relatorio import O_QUE_FAZER, gerar_relatorio
from auditor.saida import montar

DADOS = Path(__file__).parent / "dados"
FILTRO = FiltroEasyPrivacy()
BANNER = '<div id="cookies">Usamos cookies. Ao continuar, você concorda. <button>Aceitar</button></div>'


def dados(nome="site-com-rastreadores", html=BANNER, **mudancas):
    coleta = replace(ler_inspecao(DADOS / f"{nome}.json"), **mudancas)
    r = normalizar(coleta, FILTRO)
    itens = avaliar_bloco_a(coleta, r)
    deteccao = detectar_banner(html)
    itens += avaliar_bloco_b(deteccao, itens, coleta.incompleta)
    return montar(coleta, r, itens, deteccao)


def test_json_traz_a_forma_do_banner():
    assert dados()["banner"] == {"encontrado": True, "forma": "só aceitar"}
    assert dados(html="")["banner"] == {"encontrado": False, "forma": None}


def test_relatorio_completo():
    html = gerar_relatorio(dados())
    assert "Cookies em cidade-a.sp.gov.br" in html
    assert "Não é parecer jurídico" in html
    assert "Cookies encontrados (10)" in html
    for id_ in ("A1", "A7", *TITULOS):
        assert f"<h3>{id_}. " in html
    prioridades = html.split("O que corrigir primeiro")[1].split("</ol>")[0]
    assert re.findall(r"\((\w+)\)\.</strong>", prioridades) == ["A1", "A2", "A3", "B2", "B4", "B11"]


def test_nao_carrega_nada_de_fora(tmp_path):
    captura = tmp_path / "tela.png"
    captura.write_bytes(b"png")
    html = gerar_relatorio(dados(), captura)
    assert re.findall(r'src="([^"]{0,22})', html) == ["data:image/png;base64,"]
    assert not re.search(r"<(script|link|iframe)|href=|url\(|@import", html)


def test_texto_do_site_nao_vira_codigo():
    d = dados()
    d["cookies"][0]["nome"] = "<script>alert(1)</script>"
    d["itens"][0]["evidencias"] = ('<img src=x onerror="x">',)
    html = gerar_relatorio(d)
    assert "<script" not in html
    assert "<img" not in html


@pytest.mark.parametrize(
    ("mudancas", "alerta"),
    [
        ({"carga": Carga(100, 27)}, "carregou incompleta"),
        ({"carga": Carga(100, 0, pagina_recusada=True)}, "recusou uma das aberturas"),
        ({"paginas_com_falha": 1}, "não carregou"),
        ({"usou_base_de_cookies": False}, "sem a base de cookies"),
    ],
)
def test_alertas(mudancas, alerta):
    assert alerta in gerar_relatorio(dados(**mudancas)).split("<h2>")[0]


def test_site_sem_problemas():
    html = gerar_relatorio(dados("site-so-sessao", html="", usou_base_de_cookies=True))
    assert "Nenhum item ficou como não conforme" in html


def test_todo_item_com_resultado_tem_orientacao():
    so_informam = {"A5", "A7", "B0"}
    assert set(O_QUE_FAZER) == ({f"A{n}" for n in range(1, 8)} | set(TITULOS)) - so_informam
