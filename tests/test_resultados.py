import re
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from auditor import __main__ as linha_de_comando
from auditor.agregador import NomeNaSaida, agregar
from auditor.resultados import gravar_agregado, montar_pagina, montar_quadros, montar_tabela
from auditor.saida import gravar
from test_agregador import cookie, da_amostra, site, tentativa

CIDADES = ("alfalandia", "betania", "gamopolis", "deltinha")


def resultados():
    terceiros = ["www.youtube.com", "so-desta-cidade.com", "assets.ima.sp.gov.br"]
    sites = [
        site(c, terceiros, [cookie(nome="_ga_CODIGOUNICO")], A1="nao_conforme", A4="nao_verificado")
        for c in CIDADES[:3]
    ]
    for s in sites:
        s["itens"][0]["evidencias"] = ["texto do banner da cidade"]
    return sites


def agregado():
    return agregar(resultados(), [da_amostra(c) for c in CIDADES], [tentativa(c) for c in CIDADES[:3]])


def quadro(a, arquivo):
    return next(q for q in montar_quadros(a) if q.arquivo == arquivo)


def test_saida_nao_identifica_ninguem(tmp_path):
    arquivos = gravar_agregado(agregado(), tmp_path / "saida")
    assert len(arquivos) == 11
    tudo = "".join(a.read_text(encoding="utf-8") for a in arquivos).lower()
    for segredo in (*CIDADES, "sp.gov.br", "so-desta-cidade", "codigounico", "texto do banner"):
        assert segredo not in tudo
    assert "google llc" in tudo


def test_com_nome_na_saida_nada_e_gravado(tmp_path):
    a = replace(agregado(), versoes={"auditor": ("Alfalândia",)})
    with pytest.raises(NomeNaSaida):
        gravar_agregado(a, tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_nao_verificado_sai_do_total_do_item():
    sites = resultados()
    sites[0]["itens"][3]["conclusao"] = "atencao"  # A4
    linhas = quadro(agregar(sites), "2-antes-do-clique").linhas
    a4 = {resultado: (n, total) for rotulo, resultado, n, total in linhas if rotulo.startswith("A4")}
    assert a4 == {"Não conforme": (0, 1), "Atenção": (1, 1), "Conforme": (0, 1), "Não verificado": (2, 3)}


def test_medicao_em_poucos_sites_nao_aparece():
    sites = resultados()
    sites[0]["cookies"] = []
    linhas = quadro(agregar(sites), "5-empresas").linhas
    assert linhas == (("Google LLC", "Contatada pelo site", 3, 3),)


def test_graficos_sao_svg_valido_e_cabem_na_largura():
    for q in montar_quadros(agregado()):
        for r in ET.fromstring(q.svg).iter("{http://www.w3.org/2000/svg}rect"):
            if "x" in r.attrib:
                assert float(r.get("x")) + float(r.get("width")) <= 720


def test_pagina_nao_carrega_nada_de_fora():
    a = agregado()
    html = montar_pagina(a, montar_quadros(a))
    assert not re.search(r"<(script|link|iframe|img)|href=|src=|url\(|@import", html)
    assert "Resumo: terceiros antes de qualquer clique" in html
    assert "sem valor estatístico" in html


def test_aviso_de_conferencia_so_some_quando_informado():
    pendente, feita = (agregar(resultados(), banners_conferidos=x) for x in (False, True))
    assert "Sugestão não conferida" in quadro(pendente, "6-banner").nota
    for arquivo in ("6-banner", "7-forma", "8-itens-do-banner"):
        assert "Sugestão não conferida" not in quadro(feita, arquivo).nota


def test_sem_site_valido_nao_quebra():
    a = agregar([site("alfalandia", falha=1)])
    quadros = montar_quadros(a)
    assert "sem dados" in montar_pagina(a, quadros)
    assert montar_tabela(a, quadros)


def test_comando(tmp_path, monkeypatch, capsys):
    for n, r in enumerate(resultados()):
        gravar(r, tmp_path / f"{n}.json")
    monkeypatch.setattr("sys.argv", ["auditor", "agregar", str(tmp_path)])
    # O pytest troca a saída padrão por uma que não tem reconfigure.
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **_: None, raising=False)
    monkeypatch.setattr("sys.stderr.reconfigure", lambda **_: None, raising=False)
    assert linha_de_comando.main() == 0
    assert "3 com coleta válida" in capsys.readouterr().out
    assert (tmp_path / "agregado" / "resultados.html").exists()
