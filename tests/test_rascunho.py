import re
from dataclasses import replace
from pathlib import Path

import pytest

from auditor.banner import detectar_banner
from auditor.carga import Carga
from auditor.leitor import ler_inspecao
from auditor.normalizador import FiltroEasyPrivacy, normalizar
from auditor.rascunho import (
    Preenchimento, RascunhoIndisponivel, gerar_banner, gerar_politica, gravar_rascunhos, versao_da_escolha,
)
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
    assert "<td>Publicidade</td>" in pendentes  # sugestão, para alguém confirmar
    assert "TESTCOOKIESENABLED" not in html  # não ficou gravado
    assert "consentimento_cookies" in html  # o cookie do próprio banner


def test_politica_marca_o_que_falta_preencher():
    html = gerar_politica(dados())
    for trecho in ("nome completo; se for empresa", "telefone, e-mail", "operador ou controlador", "transferência internacional"):
        assert trecho in html
    for marca in ("PREENCHER", "CONFERIR"):
        assert html.count(f"[{marca}") == html.count(f'<mark class="{marca.lower()}">[{marca}') > 0


def test_politica_so_sugere_a_base_legal():
    html = gerar_politica(dados())
    categorias = html.count("<h3>Necessários</h3>") + html.count("<h3>Desempenho</h3>") + html.count("<h3>Publicidade</h3>")
    assert categorias == 3
    assert html.count("Consentimento (LGPD, art. 7º, I) <mark") == 2 and html.count("Legítimo interesse (LGPD, art. 7º, IX) <mark") == 1


def test_politica_avisa_do_bloqueio_e_do_alcance():
    html = gerar_politica(dados())
    quadro = html.split("Antes de publicar", 1)[1].split("</div>")[0]
    assert "bloquear de verdade" in quadro
    assert "só a página inicial" in quadro
    assert "Agência Nacional" in html and "Autoridade Nacional" not in html


def test_sumario_leva_a_secoes_que_existem():
    html = gerar_politica(dados())
    destinos = re.findall(r'href="#([^"]+)"', html)
    assert len(set(destinos)) == 10 and "mudancas" in destinos
    assert all(html.count(f'id="{d}"') == 1 for d in destinos)


def test_politica_lista_armazenamento_e_rastreador_sem_cookie():
    d = dados()
    d["local_storage"] = [{"chave": "menu<b>", "origem": "https://plugin.exemplo.com/a.js", "origem_propria": False}]
    d["rastreadores"] = [{"url": "https://c.clarity.ms/c.gif", "dominio": "clarity.ms", "proprio": False}]
    terceiros = next(i for i in d["itens"] if i["id"] == "A7")
    terceiros["evidencias"] = [*terceiros["evidencias"], "c.clarity.ms"]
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


def test_prazo_de_cada_empresa_vem_sugerido():
    parte = gerar_politica(dados()).split('<h2 id="compartilhamento"')[1].split("<h2")[0]
    analytics = next(linha for linha in parte.split("<tr>") if "Google Analytics" in linha)
    assert "Até 14 meses" in analytics and "Operador" in analytics and analytics.count("[CONFERIR]") == 2
    assert "Clarity" not in parte  # o site de teste não usa


def test_envio_e_coleta_direta_ficam_separados():
    parte = gerar_politica(dados()).split('<h2 id="exterior"')[1].split("<h2")[0]
    envio, coleta = (next(linha for linha in parte.split("<tr>") if x in linha) for x in ("Google Analytics", "YouTube"))
    assert "transferência internacional" in envio and "Cláusulas-padrão" in envio
    assert "coleta internacional" in coleta and "Cláusulas-padrão" not in coleta


# Quando perguntar de novo


def com_servicos(**mudancas):
    d = dados() | {"servicos_classificados": [{"nome": "Google Analytics", "categoria": "desempenho"},
                                              {"nome": "YouTube", "categoria": "publicidade"}]}
    return d | mudancas


def test_corrigir_um_texto_nao_faz_o_aviso_voltar():
    base = versao_da_escolha(com_servicos())
    corrigido = Preenchimento({"politica.data": "2027-02-01", "encarregado.nome": "Outra Pessoa"}, {"banner.texto": "Texto novo."})
    assert versao_da_escolha(com_servicos(), corrigido) == base


def test_cookie_novo_de_servico_ja_aceito_nao_faz_o_aviso_voltar():
    d = com_servicos()
    video = next(c for c in d["cookies"] if c["nome"] == "VISITOR_INFO1_LIVE")
    assert versao_da_escolha(d | {"cookies": [*d["cookies"], video | {"nome": "NOVO_DO_YOUTUBE"}]}) == versao_da_escolha(d)


@pytest.mark.parametrize("mudanca", [
    {"servicos_classificados": [{"nome": "Google Analytics", "categoria": "desempenho"}]},  # um serviço a menos
    {"servicos_classificados": [{"nome": "Google Analytics", "categoria": "publicidade"}, {"nome": "YouTube", "categoria": "publicidade"}]},
])
def test_mudar_quem_recebe_ou_para_que_faz_o_aviso_voltar(mudanca):
    assert versao_da_escolha(com_servicos(**mudanca)) != versao_da_escolha(com_servicos())


@pytest.mark.parametrize("resposta", [{"prazo:Google Analytics": "Até 50 meses"}, {"papel:YouTube": "Operador"}, {"orgao.cnpj": "1"}])
def test_mudar_prazo_papel_ou_responsavel_faz_o_aviso_voltar(resposta):
    assert versao_da_escolha(com_servicos(), Preenchimento(resposta)) != versao_da_escolha(com_servicos())


def test_matomo_no_proprio_site_tambem_tem_prazo():
    d = so_necessarios()
    d["cookies"][0] |= {"nome": "_pk_id.1.abcd", "categoria": "desempenho"}
    parte = gerar_politica(d).split('<h2 id="compartilhamento"')[1].split("<h2")[0]
    assert "Matomo" in parte and "[PREENCHER: por quanto tempo]" in parte
