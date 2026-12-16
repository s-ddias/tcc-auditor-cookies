"""Só dados fictícios: nenhuma cidade daqui existe."""

import json

import pytest

from auditor.agregador import ErroDeAgregacao, agregar
from auditor.correcoes import aplicar_correcoes, ler_correcoes
from auditor.resultados import montar_pagina, montar_quadros
from test_agregador import site

ITENS = {"B0": "descritivo", "B1": "conforme", "B2": "nao_conforme", "B3": "nao_verificado",
         "B4": "nao_conforme", "B11": "nao_verificado"}


def correcao(**mudancas):
    return {"site": "https://alfalandia.sp.gov.br/", "banner": {"encontrado": True, "forma": "só aceitar"},
            "itens": ITENS, "motivo": "O banner aparece na captura.", "por": "Fulana",
            "quando": "2026-12-15"} | mudancas


def sem_banner():
    return site("alfalandia", forma=None, A3="atencao", B1="atencao", B2="nao_verificado",
                B3="nao_verificado", B4="nao_verificado", B11="nao_verificado")


def gravar(tmp_path, dados):
    caminho = tmp_path / "correcoes.json"
    caminho.write_text(json.dumps(dados), encoding="utf-8")
    return caminho


def test_correcao_entra_na_conta_e_o_original_nao_muda(tmp_path):
    originais = [sem_banner(), site("betania", A3="atencao", B2="nao_conforme")]
    corrigidos = aplicar_correcoes(originais, ler_correcoes(gravar(tmp_path, [correcao()])))
    assert agregar(originais).com_banner == 1
    a = agregar(corrigidos, corrigidos_a_mao=1)
    assert (a.com_banner, a.banners_na_conta, a.formas["só aceitar"]) == (2, 2, 2)
    assert a.itens_b["B2"]["nao_conforme"] == 2
    assert a.itens_b["B11"]["nao_verificado"] == 1
    assert "1 site(s) com correção feita à mão" in montar_pagina(a, montar_quadros(a))


def test_sem_correcao_a_pagina_nao_fala_disso():
    a = agregar([sem_banner()])
    assert "correção feita à mão" not in montar_pagina(a, montar_quadros(a))


@pytest.mark.parametrize("mudanca, aviso", [
    ({"motivo": ""}, "motivo"),
    ({"itens": {"A1": "conforme"}}, "itens do banner"),
    ({"itens": ITENS | {"B2": "talvez"}}, "talvez"),
    ({"itens": {"B1": "conforme"}}, "responda também"),
    ({"banner": {"encontrado": True, "forma": "outra"}}, "forma desconhecida"),
    ({"banner": {"encontrado": True}}, "encontrado"),
])
def test_correcao_mal_preenchida_e_erro(tmp_path, mudanca, aviso):
    with pytest.raises(ErroDeAgregacao, match=aviso):
        ler_correcoes(gravar(tmp_path, [correcao(**mudanca)]))


def test_site_desconhecido_ou_repetido_e_erro():
    with pytest.raises(ErroDeAgregacao, match="não está nos resultados"):
        aplicar_correcoes([site("betania")], [correcao()])
    with pytest.raises(ErroDeAgregacao, match="mais de uma correção"):
        aplicar_correcoes([sem_banner()], [correcao(), correcao()])
