import re
from dataclasses import replace
from pathlib import Path

import pytest

from auditor.banner import detectar_banner
from auditor.carga import Carga
from auditor.leitor import ler_inspecao
from auditor.normalizador import FiltroEasyPrivacy, normalizar
from auditor.rascunho import RascunhoIndisponivel, gerar_banner, gerar_politica, gravar_rascunhos
from auditor.regras import Conclusao, avaliar_bloco_a
from auditor.regras_banner import avaliar_bloco_b
from auditor.saida import montar

DADOS = Path(__file__).parent / "dados"
FILTRO = FiltroEasyPrivacy()


def dados(nome="site-com-rastreadores", **mudancas):
    coleta = replace(ler_inspecao(DADOS / f"{nome}.json"), **mudancas)
    r = normalizar(coleta, FILTRO)
    return montar(coleta, r, avaliar_bloco_a(coleta, r))


def so_necessarios():
    c = ler_inspecao(DADOS / "site-so-sessao.json")
    return dados("site-so-sessao", usou_base_de_cookies=True,
                 cookies=tuple(replace(x, categoria="necessario") for x in c.cookies))


def test_o_banner_passa_no_proprio_detector():
    c = ler_inspecao(DADOS / "site-com-rastreadores.json")
    bloco_a = avaliar_bloco_a(c, normalizar(c, FILTRO))
    itens = {i.id: i for i in avaliar_bloco_b(detectar_banner(gerar_banner(dados())), bloco_a)}
    assert "seleção por categoria" in itens["B0"].justificativa
    for id_ in ("B1", "B2", "B3", "B4", "B11"):
        assert itens[id_].conclusao == Conclusao.CONFORME


def test_opcionais_comecam_desligados():
    caixas = re.findall(r'<input type="checkbox"([^>]*)>', gerar_banner(dados()))
    assert caixas[0] == " checked disabled"  # necessários
    assert caixas[1:] == [
        ' name="desempenho" data-nome="Desempenho"', ' name="publicidade" data-nome="Publicidade"']


def test_nao_sobra_marca_do_modelo_nem_recurso_externo():
    for html in (gerar_banner(dados()), gerar_politica(dados())):
        assert "@@" not in html
        assert "Não é parecer jurídico" in html
        assert not re.search(r'src="https?:|<link|@import|url\(', html)


def test_politica_lista_os_cookies_reais_na_categoria_certa():
    html = gerar_politica(dados())
    desempenho = html.split("<h3>Desempenho</h3>")[1].split("<h3>")[0]
    publicidade = html.split("<h3>Publicidade</h3>")[1].split("<div class=\"aviso\">")[0]
    pendentes = html.split("classificar antes de publicar")[1].split("<h2>")[0]
    assert "<td>Google LLC (próprio)</td><td>400 dias</td>" in desempenho
    assert "<td>_ga</td><td>Distingue um visitante" in desempenho
    assert "VISITOR_INFO1_LIVE" in publicidade
    assert "Google LLC (de terceiro)" in publicidade
    assert "YSC" in pendentes
    assert '<mark class="preencher">[PREENCHER: categoria]</mark>' in pendentes
    assert "TESTCOOKIESENABLED" not in html  # não ficou gravado
    assert "consentimento_cookies" in html  # o cookie do próprio banner


def test_politica_marca_o_que_falta_preencher():
    html = gerar_politica(dados())
    for trecho in ("nome completo; se for empresa", "telefone, e-mail", "operador ou controlador", "transferência internacional"):
        assert trecho in html
    for marca in ("PREENCHER", "CONFERIR"):
        assert html.count(f"[{marca}") == html.count(f'<mark class="{marca.lower()}">[{marca}') > 0


def test_politica_nao_define_a_base_legal():
    html = gerar_politica(dados())
    categorias = html.count("<h3>Necessários</h3>") + html.count("<h3>Desempenho</h3>") + html.count("<h3>Publicidade</h3>")
    assert categorias == 3
    assert html.count("[PREENCHER: definida pelo controlador]") == categorias
    assert "legítimo interesse" not in html


def test_politica_avisa_do_bloqueio_e_do_alcance():
    html = gerar_politica(dados())
    quadro = html.split("Antes de publicar", 1)[1].split("</div>")[0]
    assert "bloquear de verdade" in quadro
    assert "só a página inicial" in quadro
    assert "Agência Nacional" in html and "Autoridade Nacional" not in html


def test_sumario_leva_a_secoes_que_existem():
    html = gerar_politica(dados())
    destinos = re.findall(r'href="#([^"]+)"', html)
    assert len(destinos) == 10
    assert all(html.count(f'id="{d}"') == 1 for d in destinos)


def test_politica_lista_armazenamento_e_rastreador_sem_cookie():
    d = dados()
    d["local_storage"] = [{"chave": "menu<b>", "origem": "https://plugin.exemplo.com/a.js", "origem_propria": False}]
    d["rastreadores"] = [{"url": "https://c.clarity.ms/c.gif", "dominio": "clarity.ms", "proprio": False}]
    parte = gerar_politica(d).split('id="outras-tecnologias"')[1].split("<h2")[0]
    assert "menu&lt;b&gt;" in parte and "plugin.exemplo.com" in parte
    assert "Microsoft Corporation" in parte
    assert "não impede esse envio" in parte


def test_botoes_da_politica_sao_os_que_o_banner_escuta():
    politica, banner = gerar_politica(dados()), gerar_banner(dados())
    assert re.findall(r'data-cookies="(\w+)"', politica) == ["rejeitar", "configurar"]
    assert "[data-cookies]" in banner and "[data-cookies-situacao]" in banner


def test_site_so_com_necessarios_nao_recebe_banner(tmp_path):
    arquivos = gravar_rascunhos(so_necessarios(), tmp_path)
    assert [a.name for a in arquivos] == ["politica-rascunho.html"]
    html = arquivos[0].read_text(encoding="utf-8")
    assert "só cookies necessários" in html
    assert "consentimento_cookies" not in html
    assert "data-cookies" not in html
    assert "bloquear de verdade" not in html


def test_so_cookies_sem_classificacao_nao_afirma_que_sao_necessarios(tmp_path):
    arquivos = gravar_rascunhos(dados("site-so-sessao", usou_base_de_cookies=True), tmp_path)
    assert [a.name for a in arquivos] == ["politica-rascunho.html"]
    html = arquivos[0].read_text(encoding="utf-8")
    assert "só cookies necessários" not in html
    assert "o site precisa de banner]" in html


@pytest.mark.parametrize(
    "mudancas", [{"carga": Carga(100, 27)}, {"paginas_com_falha": 1}, {"usou_base_de_cookies": False}]
)
def test_coleta_ruim_nao_gera_rascunho(tmp_path, mudancas):
    with pytest.raises(RascunhoIndisponivel):
        gravar_rascunhos(dados(**mudancas), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_nome_de_cookie_nao_vira_codigo():
    d = dados()
    d["cookies"][0]["nome"] = "<script>alert(1)</script>"
    assert "<script" not in gerar_politica(d)


def test_prazo_na_empresa_diz_onde_encontrar():
    parte = gerar_politica(dados()).split("Por quanto tempo as empresas guardam")[1].split("<h2")[0]
    assert "na sua conta do Google Analytics" in parte
    assert "YouTube" in parte and "policies.google.com/technologies/retention" in parte
    assert "Clarity" not in parte  # o site de teste não usa
    assert "Outras empresas" in parte


def test_matomo_no_proprio_site_tambem_tem_prazo():
    d = so_necessarios()
    d["cookies"][0] |= {"nome": "_pk_id.1.abcd", "categoria": "desempenho"}
    assert "configurações de privacidade do Matomo" in gerar_politica(d)
