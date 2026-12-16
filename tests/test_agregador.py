"""Só dados fictícios: nenhuma cidade daqui existe."""

import json

import pytest

from auditor.agregador import (
    ErroDeAgregacao, NomeNaSaida, agregar, conferir_nomes, ler_registro, ler_resultados,
)
from auditor.coletor import Site


def cookie(**mudancas):
    return {
        "nome": "c", "dominio": "youtube.com", "situacao": "gravado", "dominio_proprio": False,
        "origem": None, "origem_propria": None, "rastreador": False, "categoria": "publicidade",
        "sessao": False, "validade_dias": 180,
    } | mudancas


def site(cidade, terceiros=(), cookies=(), forma="só aceitar", falha=0, incompleta=False, **conclusoes):
    padrao = dict.fromkeys(("A1", "A2", "A3", "A4", "A6", "B1", "B2", "B3", "B4", "B11"), "conforme")
    itens = [{"id": k, "conclusao": v, "evidencias": []} for k, v in (padrao | conclusoes).items()]
    itens.append({"id": "A7", "conclusao": "descritivo", "evidencias": list(terceiros)})
    url = f"https://www.{cidade}.sp.gov.br/"
    return {
        "site": {"url_inicial": url, "url_final": url},
        "coleta": {"paginas_com_falha": falha, "pagina_incompleta": incompleta,
                   "scripts_e_estilos": {"total": 10, "com_erro": 0}},
        "versoes": {"auditor": "1"},
        "banner": {"encontrado": forma is not None, "forma": forma},
        "itens": itens, "cookies": list(cookies), "rastreadores": [],
    }


def da_amostra(cidade, excluido=False):
    return Site(cidade, cidade.capitalize(), f"https://{cidade}.sp.gov.br/", excluido)


def tentativa(cidade, status="coletado"):
    return {"cod_ibge": cidade, "municipio": cidade.capitalize(), "status": status,
            "url": f"https://{cidade}.sp.gov.br/", "url_final": None}


# Quem entra na conta


def test_excluido_com_falha_e_incompleto_ficam_fora_das_porcentagens():
    ruim = {"A1": "nao_conforme"}
    cidades = ("alfalandia", "betania", "gamopolis", "deltinha", "epsilonia", "zetopolis")
    a = agregar(
        [site("alfalandia"), site("betania", incompleta=True, **ruim), site("gamopolis", falha=1, **ruim),
         site("deltinha", **ruim)],
        [da_amostra(c, excluido=c == "deltinha") for c in cidades],
        [tentativa("alfalandia"), tentativa("epsilonia", "falha")],
    )
    assert (a.total, a.validos) == (6, 1)
    assert a.situacoes == {"valido": 1, "pagina_incompleta": 1, "pagina_com_erro": 1, "excluido": 1,
                           "falha": 1, "sem_registro": 1}
    assert a.itens_a["A1"] == {"nao_conforme": 0, "atencao": 0, "conforme": 1, "nao_verificado": 0}


@pytest.mark.parametrize("status", ["bloqueado_robots", "robots_nao_conferido", "pagina_incompleta"])
def test_registro_mais_restritivo_vence_o_json(status):
    a = agregar([site("alfalandia")], registro=[tentativa("alfalandia", status)])
    assert a.situacoes == {status: 1}


def test_json_mais_restritivo_vence_o_registro():
    a = agregar([site("alfalandia", incompleta=True)], registro=[tentativa("alfalandia")])
    assert a.situacoes == {"pagina_incompleta": 1}


def test_coletado_sem_json_gera_aviso():
    a = agregar([site("alfalandia")], registro=[tentativa("alfalandia"), tentativa("betania")])
    assert a.situacoes["sem_avaliacao"] == 1
    assert any("sem avaliação" in x for x in a.avisos)


def test_mesmo_site_duas_vezes_e_erro():
    with pytest.raises(ErroDeAgregacao, match="mais de uma vez"):
        agregar([site("alfalandia"), site("alfalandia")])


def test_site_fora_da_amostra_e_erro():
    with pytest.raises(ErroDeAgregacao, match="Fora da amostra"):
        agregar([site("alfalandia")], [da_amostra("betania")])


def test_nenhum_site_valido():
    a = agregar([site("alfalandia", falha=1)])
    assert (a.validos, a.mediana_de_terceiros, a.empresas) == (0, None, ())


# Resumo da amostra


def test_resumo_conta_cada_site_uma_vez_pelo_pior_resultado():
    a = agregar([
        site("alfalandia", A1="nao_conforme", A2="nao_conforme", A3="nao_verificado"),
        site("betania", A3="atencao"),
        site("gamopolis", A4="atencao"),  # analítico próprio não entra no resumo
        site("deltinha", A2="atencao", A3="nao_verificado"),  # não dá para dizer "só atenção"
    ])
    assert a.resumo == {"ao menos um não conforme": 1, "só pontos de atenção": 1, "nada encontrado": 1,
                        "não verificado": 1}


# Banner


def test_itens_do_banner_contam_so_sites_com_banner():
    a = agregar([
        site("alfalandia", B2="nao_conforme"),
        site("betania", forma=None, B1="conforme", B2="nao_verificado"),
        site("gamopolis", forma=None, B1="nao_conforme", B2="nao_verificado"),
    ])
    assert a.com_banner == 1
    assert a.itens_b["B2"] == {"nao_conforme": 1, "atencao": 0, "conforme": 0, "nao_verificado": 0}
    assert a.formas["só aceitar"] == 1
    assert a.presenca_do_banner["com banner"] == 1
    assert a.presenca_do_banner["sem banner, e parece dispensável"] == 1
    assert a.presenca_do_banner["sem banner, com não necessários ativos"] == 1


def test_site_sem_cookie_nao_necessario_sai_da_conta_do_consentimento():
    so_aceitar = {"B2": "atencao", "B4": "atencao"}
    a = agregar([
        site("alfalandia", **so_aceitar),  # só necessários: sai
        site("betania", B2="conforme", B4="atencao"),  # oferece recusar: fica
        site("gamopolis", A3="atencao", **so_aceitar),  # há medição: fica
        site("deltinha", A3="nao_verificado", **so_aceitar),  # não dá para saber: fica
        site("epsilonia", forma=None, B2="nao_verificado", B4="nao_verificado"),  # sem banner e só necessários
    ])
    assert (a.validos, a.com_banner, a.banners_na_conta, a.sem_consentimento) == (5, 4, 3, 2)
    assert sum(a.itens_b["B2"].values()) == sum(a.formas.values()) == 3
    assert sum(a.itens_a["A1"].values()) == 5


def test_pagina_sem_codigo_salvo_nao_conta_como_sem_banner():
    r = site("alfalandia", B1="nao_verificado") | {"banner": None}
    assert agregar([r]).presenca_do_banner["não verificado"] == 1


# Cookies e terceiros


def test_faixas_de_validade():
    validades = (0.5, 30, 31, 180, 365, 365.6, None)
    cookies = [cookie(validade_dias=v) for v in validades] + [
        cookie(sessao=True, validade_dias=None), cookie(situacao="rejeitado"), cookie(situacao="temporario"),
    ]
    a = agregar([site("alfalandia", cookies=cookies)])
    assert a.cookies == 8
    assert list(a.validades.values()) == [1, 2, 2, 1, 1, 1]


def test_terceiros_por_site():
    a = agregar([site("alfalandia"), site("betania", [f"x{n}.com" for n in range(6)])])
    assert (a.terceiros["nenhum"], a.terceiros["6 a 10"], a.mediana_de_terceiros) == (1, 1, 3)


def test_empresa_so_aparece_a_partir_de_tres_sites():
    comum = ["www.youtube.com", "www.google.com.br"]
    a = agregar([
        site("alfalandia", [*comum, "www.clarity.ms"], [cookie()]),
        site("betania", [*comum, "www.clarity.ms"]),
        site("gamopolis", comum),
    ])
    assert [(e.nome, e.sites, e.sites_com_medicao) for e in a.empresas] == [("Google LLC", 3, 1)]
    assert a.empresas_omitidas == 1


def test_dominio_publico_nunca_vira_empresa():
    # ima.sp.gov.br está no catálogo, mas aponta para uma cidade.
    a = agregar([site(c, ["assets.ima.sp.gov.br", "so-daqui.com"]) for c in ("alfa", "beta", "gama")])
    assert a.empresas == ()
    assert a.sites_com_dominio_publico == 3
    assert a.sites_com_terceiro_fora_do_catalogo == 3


def test_avisos_de_amostra_pequena_e_versoes_diferentes():
    outro = site("betania")
    outro["versoes"] = {"auditor": "2"}
    texto = " ".join(agregar([site("alfalandia"), outro]).avisos)
    assert "sem valor estatístico" in texto
    assert "versões diferentes de: auditor" in texto


def test_amostra_suficiente_nao_gera_aviso():
    cidades = [f"cidade{n}" for n in range(10)]
    assert agregar([site(c) for c in cidades], [da_amostra(c) for c in cidades],
                   [tentativa(c) for c in cidades]).avisos == ()


# Trava de nomes


@pytest.mark.parametrize("texto", [
    "Alfalândia", "ALFALANDIA tem banner", "www.alfalandia.sp.gov.br", "so-daqui.com", "outra.sp.gov.br",
    "<text>São</text><text>Betinho</text>",
])
def test_trava_acha_nomes_e_dominios(texto):
    amostra = [da_amostra("alfalandia"), Site("2", "São Betinho", "https://sb.sp.gov.br/", False)]
    a = agregar([site("alfalandia", ["so-daqui.com"])], amostra)
    with pytest.raises(NomeNaSaida):
        conferir_nomes(texto, a.proibidos)


def test_trava_nao_reclama_de_texto_comum():
    a = agregar([site("alfalandia", ["www.youtube.com"])])
    conferir_nomes("Google LLC em 3 sites de prefeituras. Alfalandiano é outra palavra.", a.proibidos)


# Leitura


def test_json_antigo_pede_para_refazer(tmp_path):
    antigo = site("alfalandia")
    del antigo["banner"]
    (tmp_path / "a.json").write_text(json.dumps(antigo), encoding="utf-8")
    with pytest.raises(ErroDeAgregacao, match="faltam os campos banner"):
        ler_resultados(tmp_path)


def test_pasta_vazia_e_erro(tmp_path):
    with pytest.raises(ErroDeAgregacao, match="nenhum JSON"):
        ler_resultados(tmp_path)


def test_registro_fica_com_a_ultima_tentativa(tmp_path):
    arquivo = tmp_path / "registro.jsonl"
    linhas = [tentativa("alfalandia", "falha"), tentativa("alfalandia")]
    arquivo.write_text("\n".join(map(json.dumps, linhas)), encoding="utf-8")
    assert [x["status"] for x in ler_registro(arquivo)] == ["coletado"]
