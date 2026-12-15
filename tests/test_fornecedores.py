import pytest

from auditor.fornecedores import _base, buscar_cookie, buscar_dominio
from auditor.rascunho import NOMES


def cookie(nome, dominio="cidade.sp.gov.br", origem=None):
    return {"nome": nome, "dominio": dominio, "origem": origem}


def test_acha_pela_origem_quando_o_cookie_fica_no_dominio_do_site():
    achado = buscar_cookie(cookie("_clck", origem="https://scripts.clarity.ms/0.8/clarity.js"))
    assert achado["sugestao"] == "desempenho"


def test_nome_curto_de_outra_origem_nao_vale():
    assert buscar_cookie(cookie("SM")) is None
    assert buscar_cookie(cookie("SM", dominio="c.clarity.ms")) is not None


def test_curinga_no_nome():
    assert "estado da visita" in buscar_cookie(cookie("_ga_ABC123"))["finalidade"]
    assert "Matomo" in buscar_cookie(cookie("_pk_id.19.a713"))["finalidade"]
    assert buscar_cookie(cookie("desconhecido")) is None


@pytest.mark.parametrize(
    ("host", "empresa"),
    [("www.youtube.com", "Google LLC"), ("c.clarity.ms", "Microsoft Corporation"), ("falsogoogle.com", None)],
)
def test_empresa_do_dominio(host, empresa):
    achado = buscar_dominio(host)
    assert (achado and achado["empresa"]) == empresa


def test_dominio_mais_especifico_ganha():
    assert "Fontes" in buscar_dominio("fonts.gstatic.com")["servico"]
    assert buscar_dominio("www.gstatic.com")["servico"] is None


def test_toda_entrada_tem_fonte_e_sugestao_valida():
    base = _base()
    assert all(e["fonte"] for e in [*base["cookies"], *base["dominios"].values(), *base["guarda"]])
    assert {e["sugestao"] for e in base["cookies"]} <= {None, *NOMES}
