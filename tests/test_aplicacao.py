"""As regras da aplicação: perguntas, textos, pacote e servidor, sem abrir o navegador.

O caminho pelas telas é testado em test_aplicacao_navegador.py. Só entram cidades
e empresas inventadas.
"""

import copy
import http.client
import importlib.util
import io
import json
import re
import shutil
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from auditor import cores
from auditor.aplicacao import demonstracao, pacote, servidor, visita
from auditor.aplicacao.pendencias import (
    CONFERIR, DEPOIS, NOVA, RESPONDER, RESPONDIDA, erros, normalizar_endereco, visiveis,
)
from auditor.aplicacao.achados import CERTOS, TEXTOS, contar_achados
from auditor.aplicacao.dados_pessoais import avaliar
from auditor.aplicacao.trabalho import EXEMPLO, ArquivoNaoReconhecido, Trabalho, abrir, visao
from auditor.bloqueio import servicos
from auditor.coletor import ErroDeColeta, Status, localizar_wec
from auditor.rascunho import PODE_ESCONDER
from auditor.robo import localizar_chrome

CLIMA = "recurso:clima-ficticio.example"


# Apoio, usado também pelos testes do navegador


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def auditoria() -> dict:
    return exemplo()["auditoria"]


def responder_tudo(trabalho: dict, escolhas: dict[str, str] | None = None) -> dict:
    """Responde cada pergunta como uma pessoa faria. Uma resposta pode abrir outra pergunta."""
    modelos = {"data": "2027-01-04", "endereco": "https://www.vilaficticia.example/pagina", "canal": "ouvidoria@vilaficticia.example"}
    for _ in range(10):
        faltam = Trabalho.de(trabalho).faltam
        if not faltam:
            return trabalho
        for p in faltam:
            respostas = trabalho["respostas"]
            while campos := [c for c in visiveis(p, respostas) if c.id in erros(p, respostas)]:
                for c in campos:
                    padrao = c.sugestao or (c.opcoes[0].valor if c.opcoes else modelos.get(c.tipo, "resposta de teste"))
                    respostas[c.id] = (escolhas or {}).get(c.id, padrao)
            trabalho["situacoes"][p.id] = {"situacao": RESPONDIDA}
    raise AssertionError("As perguntas não acabam")


def trabalho_completo(categoria_do_clima: str = "funcionalidade") -> Trabalho:
    return Trabalho.de(responder_tudo(exemplo(), {f"{CLIMA}.categoria": categoria_do_clima}))


def so_necessarios() -> dict:
    """A auditoria de um site sem nada opcional."""
    a = copy.deepcopy(auditoria())
    a["cookies"] = [c for c in a["cookies"] if c["nome"] == "JSESSIONID"]
    a["rastreadores"] = []
    for i in a["itens"]:
        if i["id"] in ("A1", "A2", "A3", "A4", "A7"):
            i["evidencias"] = []
    return a


# O que encontramos


def test_achados_em_linguagem_comum():
    achados = contar_achados(Trabalho.de(exemplo()).auditoria)
    assert achados["problemas"] and achados["certos"]
    for p in achados["problemas"]:
        assert p["grau"] in ("corrigir", "analisar") and p["detalhes"]
        texto = " ".join((p["titulo"], p["acontece"], p["importa"], p["sera_feito"]))
        assert not re.search(r"localStorage|script|rastreador|requisi|googletagmanager|\bA\d\b|_ga", texto), texto


def test_todo_corrigir_ou_analisar_vira_ponto_com_quem_resolve():
    v = visao(Trabalho.de(exemplo()))
    assert [(p["resolve"], p["id"]) for p in v["pontos"]] == [
        ("banner", "B2"), ("banner", "B4"), ("banner", "B11"), ("banner", "B9"), ("bloqueio", "A2"), ("politica", "politica"), ("orgao", "A3")]
    cobertos = " ".join(d["item"] for p in v["pontos"] for d in p["detalhes"])
    for q in v["quesitos"]:
        if q["resultado"] in ("corrigir", "analisar") and not q["nao_testado"]:
            assert re.search(rf"\b{q['id']}\b", cobertos), q["id"]
    # O resumo conta quesitos, e cada quesito aparece uma vez só.
    contados = sum(p[k] for p in v["partes"] for k in ("corrigir", "analisar", "certo", "nao_testados"))
    assert contados == sum(q["resultado"] != "nao_se_aplica" for q in v["quesitos"])


def test_sem_banner_novo_os_pontos_do_banner_sao_do_orgao():
    v = visao(Trabalho.de(so_necessarios()))
    do_banner = [p for p in v["pontos"] if p["id"][0] == "B"]
    assert not v["com_banner"] and do_banner
    assert all(p["resolve"] == "orgao" and "banner novo já vem" not in p["sera_feito"] for p in do_banner)


def test_o_que_nao_deu_para_testar_nao_vira_ponto():
    v = visao(Trabalho.de({k: x for k, x in auditoria().items() if k not in ("robo", "do_site", "politica_publicada")}))
    sem_teste = {q["id"] for q in v["quesitos"] if q["nao_testado"]}
    assert sem_teste and not sem_teste & {p["id"] for p in v["pontos"]}


def test_lista_todos_os_cookies_ate_os_que_nao_ficaram():
    a = copy.deepcopy(auditoria())
    a["cookies"].append(a["cookies"][0] | {"nome": "teste_rapido", "situacao": "temporario"})
    a["cookies"].append(a["cookies"][0] | {"nome": "recusado", "situacao": "rejeitado"})
    lista = visao(Trabalho.de(a))["cookies"]
    assert sorted(c["nome"] for c in lista) == sorted(c["nome"] for c in a["cookies"])
    assert {c["nome"] for c in lista if c["situacao"]} == {"teste_rapido", "recusado"}
    assert all(c["para_que"] and c["dono"] and c["validade"] and "[" not in c["para_que"] for c in lista)
    respondido = visao(trabalho_completo("funcionalidade"))["cookies"]
    clima = next(c for c in respondido if c["nome"] == "clima_cidade")
    assert (clima["tipo"], clima["para_que"]) == ("necessario", "Mantém a visita aberta enquanto a pessoa navega.")  # o que foi respondido


# O que falta responder


def pergunta(t: Trabalho, id_: str):
    return next(p for p in t.pendencias if p.id == id_)


def sem_achados() -> dict:
    """A auditoria de um site em que a busca não achou nada."""
    return auditoria() | {"do_site": {"valores": {}, "canais": []}}


def test_toda_pergunta_tem_fonte_e_explicacao():
    t = Trabalho.de(sem_achados())
    assert {p.tipo for p in t.faltam} == {RESPONDER, CONFERIR}
    assert all(p.fonte and p.quem_sabe and p.explicacao and p.campos for p in t.pendencias)
    assert len({p.id for p in t.pendencias}) == len(t.pendencias)


def test_base_legal_e_so_uma_sugestao_pela_finalidade():
    t = Trabalho.de(exemplo())
    base = pergunta(t, "base_legal")
    assert base.tipo == RESPONDER and t.situacao(base) == NOVA  # sem confirmação, o pacote continua incompleto
    sugestoes = {c.id: c.sugestao.split(" (")[0] for c in base.campos}
    assert sugestoes.pop("base_legal.necessario") == "Legítimo interesse" and set(sugestoes.values()) == {"Consentimento"}
    assert 'Consentimento (LGPD, art. 7º, I) <mark class="conferir">' in t.politica()


def test_deixada_para_depois_continua_faltando():
    t = exemplo()
    t["situacoes"]["encarregado"] = {"situacao": DEPOIS}
    v = visao(Trabalho.de(t))
    assert {p["id"]: p["situacao"] for p in v["pendencias"]}["encarregado"] == DEPOIS
    assert not v["completo"]


def test_o_que_o_site_publica_vira_pergunta_de_conferir():
    achou, nao_achou = Trabalho.de(auditoria()), Trabalho.de(sem_achados())
    for id_ in ("orgao", "encarregado", "direitos", "publicacao"):
        assert (pergunta(achou, id_).tipo, pergunta(nao_achou, id_).tipo) == (CONFERIR, RESPONDER), id_
    nome = pergunta(achou, "encarregado").campos[0]
    assert nome.sugestao and nome.onde.endswith("/privacidade")  # diz de onde saiu
    assert nome.sugestao not in achou.politica()  # achado não é resposta: só entra depois de confirmado


def test_so_um_recurso_desconhecido_vira_pergunta_sem_sugestao():
    t = Trabalho.de(auditoria())
    assert [p.id for p in t.pendencias if p.id.startswith("recurso:")] == [CLIMA]
    sugestoes = {c.grupo: c.sugestao for c in pergunta(t, "recursos").campos}
    assert sugestoes == {"Google Fonts": "necessario", "VLibras": "necessario"}


def test_responder_o_pais_de_um_desconhecido_leva_ele_para_o_exterior():
    empresas = lambda t: {c.grupo for c in pergunta(t, "exterior").campos}
    antes = Trabalho.de(exemplo())
    assert pergunta(antes, "exterior").tipo == CONFERIR and not any("clima" in e for e in empresas(antes))
    fora, dentro = (Trabalho.de(responder_tudo(exemplo(), {f"{CLIMA}.pais": p})) for p in ("Canadá", "Brasil"))
    assert "clima-ficticio.example" in empresas(fora) and "clima-ficticio.example" not in empresas(dentro)


def test_operador_envia_e_controlador_coleta():
    casos = {c.grupo: c.sugestao for c in pergunta(Trabalho.de(auditoria()), "exterior").campos if c.id.endswith(".caso")}
    assert casos["Google LLC (Google Analytics)"] == "envio"
    assert next(v for k, v in casos.items() if "YouTube" in k) == "coleta"


def com_jsdelivr(*origens: str) -> dict:
    """O exemplo, com uma empresa de fora do Brasil que trabalha para o órgão e não publica a proteção."""
    t = exemplo()
    next(i for i in t["auditoria"]["itens"] if i["id"] == "A7")["evidencias"].append("cdn.jsdelivr.net")
    t["auditoria"]["enderecos"]["cdn.jsdelivr.net"] = {"servicos": ["jsDelivr|cdn.jsdelivr.net"], "tipos": ["script"]} | (
        {"origens": list(origens)} if origens else {})
    return t


@pytest.mark.parametrize(("origens", "titulos"), [
    (("vlibras",), ["VLibras"]), (("site",), ["TI pôs"]), (("site", "vlibras"), ["TI pôs", "VLibras"]),
    ((), ["TI pôs", "VLibras"]),  # trabalho antigo, sem a origem
])
def test_saida_do_jsdelivr_depende_de_quem_chamou(origens, titulos):
    p = pergunta(Trabalho.de(com_jsdelivr(*origens)), "exterior")
    assert p.tipo == RESPONDER and len(p.saidas) == len(titulos)  # a proteção continua como pendência nos dois
    assert all(x in s.titulo for x, s in zip(titulos, p.saidas))


def test_sem_jsdelivr_nao_ha_saida():
    assert not any(p.saidas for p in Trabalho.de(exemplo()).pendencias)


def test_protecao_nao_publicada_falta_responder():
    t = com_jsdelivr()
    p = pergunta(Trabalho.de(t), "exterior")
    campo = next(c for c in p.campos if c.id.endswith(".protecao") and "jsDelivr" in c.grupo)
    assert p.tipo == RESPONDER and not campo.sugestao and "jurídico" in campo.dica
    # Nem confirmar a tela nem a resposta que valia antes bastam. O resto do trabalho não trava.
    responder_tudo(t)
    for resposta in ("", "Não informada pela empresa"):
        t["respostas"][campo.id] = resposta
        v = Trabalho.de(t)
        assert [x.id for x in v.faltam] == ["exterior"] and not v.completo
        assert "[PREENCHER: proteção]" in v.politica() and "Não informada pela empresa" not in v.politica()
        assert pacote.nome_do_pacote(v).endswith("-INCOMPLETO.zip") and p.pergunta in pacote.arquivos(v)[pacote.O_QUE_FALTA]
    t["respostas"][campo.id] = "Cláusulas específicas do contrato"
    v = Trabalho.de(t)
    assert v.completo and "Cláusulas específicas do contrato" in v.politica()


def com_medicao_propria() -> dict:
    t = exemplo()
    t["auditoria"]["rastreadores"].append({
        "url": "https://estatistica.vilaficticia.example/matomo.js", "dominio": "vilaficticia.example", "proprio": True})
    return t


def test_medicao_do_proprio_site_avisa_as_condicoes_do_guia():
    campos = pergunta(Trabalho.de(com_medicao_propria()), "recursos").campos
    avisos = {c.grupo: c.aviso for c in campos if c.aviso}
    assert list(avisos) == ["Medição em estatistica.vilaficticia.example"]  # só na medição, e não em todo recurso
    valor, texto = avisos.popitem()[1]
    assert valor == "necessario" and all(x in texto for x in ("agregados", "outra empresa", "se opor", "p. 26-27"))


def test_politicas_na_mesma_pagina_dispensam_o_segundo_endereco():
    t = exemplo()
    t["respostas"] |= {"politica.mesma": "sim", "politica.endereco": ""}
    v = Trabalho.de(t)
    assert "politica.endereco" not in {c.id for c in visiveis(pergunta(v, "publicacao"), v.respostas)}
    assert 'href="https://www.vilaficticia.example/privacidade"' in v.banner
    assert v.situacao(pergunta(v, "publicacao")) == RESPONDIDA


@pytest.mark.parametrize(("canal", "vale"), [
    ("https://www.vilaficticia.example/ouvidoria", True), ("ouvidoria@vilaficticia.example", True),
    ("www.vilaficticia.example/esic", True), ("formulário da ouvidoria", False), ("javascript:alert(1)", False),
])
def test_canal_de_atendimento_e_um_link_ou_email(canal, vale):
    t = exemplo()
    t["respostas"]["direitos.canal"] = canal
    t["situacoes"]["direitos"] = {"situacao": RESPONDIDA}
    v = Trabalho.de(t)
    assert (v.situacao(pergunta(v, "direitos")) == RESPONDIDA) is vale
    if vale:
        links = [a["href"] for a in BeautifulSoup(v.politica(), "html.parser").select("#direitos ~ p a")]
        assert any(canal in link for link in links), links


def test_trabalho_guardado_pela_versao_anterior_ainda_abre():
    """Quem já tinha começado não perde o que respondeu; as perguntas que mudaram voltam."""
    t = exemplo()
    t["auditoria"] = {k: v for k, v in t["auditoria"].items() if k not in ("enderecos", "conteudos", "do_site")}
    t["respostas"] |= {"mudancas.como": "por e-mail", "direitos.canal": "formulário da ouvidoria"}
    t["situacoes"] |= {"mudancas": {"situacao": "respondida", "nota": ""}, "encarregado": {"situacao": "perguntar", "nota": "Beatriz"}}
    v = Trabalho.de(t)
    assert v.situacao(pergunta(v, "orgao")) == RESPONDIDA
    assert v.situacao(pergunta(v, "encarregado")) == NOVA
    assert "Beatriz" not in json.dumps(visao(v), ensure_ascii=False)


def test_resposta_invalida_nao_conta():
    t = exemplo()
    t["respostas"]["banner.dias"] = "9999"
    t["respostas"]["politica.endereco"] = "javascript:alert(1)"
    v = Trabalho.de(t)
    assert {"validade", "publicacao"} <= {p.id for p in v.faltam}
    assert "javascript:" not in v.banner + v.politica()


@pytest.mark.parametrize(("digitado", "valor"), [
    ("www.vila.example/cookies", "https://www.vila.example/cookies"), ("/cookies", "/cookies"),
    ("https://vila.example", "https://vila.example"), ("javascript:alert(1)", ""), ("minha página", ""),
    ("//x.example/a", ""),
])
def test_endereco_digitado_de_qualquer_jeito(digitado, valor):
    assert normalizar_endereco(digitado) == valor


def test_recurso_sem_classificacao_e_liberado_com_o_codigo_incompleto():
    t = Trabalho.de(exemplo())
    assert [r.nome for r in t.sem_classificacao] == ["clima-ficticio.example"]
    assert not t.bloqueio.completo and "INCOMPLETO" in t.bloqueio.html


def test_classificar_muda_o_codigo():
    opcional, necessario = trabalho_completo("desempenho"), trabalho_completo("necessario")
    segurados = lambda t: {d for s in t.servicos for d in s["dominios"]}
    assert opcional.bloqueio.completo and necessario.bloqueio.completo
    assert "tempo.clima-ficticio.example" in segurados(opcional)
    assert "tempo.clima-ficticio.example" not in segurados(necessario)
    assert "tempo.clima-ficticio.example" in necessario.bloqueio.html  # na lista dos liberados


def test_categoria_nova_aparece_no_banner():
    assert 'name="funcionalidade"' not in Trabalho.de(exemplo()).banner
    assert 'name="funcionalidade"' in trabalho_completo("funcionalidade").banner


def test_responder_tudo_tira_todas_as_marcas():
    t = trabalho_completo()
    assert t.completo
    assert not re.search(r"\[(PREENCHER|CONFERIR)", t.politica() + t.banner)


def test_informacoes_de_uma_mesma_origem_viram_uma_pergunta():
    a = auditoria()
    a["local_storage"] = [
        {"chave": c, "origem": "https://www.vilaficticia.example/a.js", "origem_propria": True} for c in ("xpto1", "xpto2")]
    perguntas = [p for p in Trabalho.de(a).pendencias if p.id.startswith("armazenamento:")]
    assert [p.pergunta for p in perguntas] == ["Para que servem estas 2 informações?"]
    assert len(perguntas[0].campos) == 4


def test_todos_os_servicos_conhecidos_tem_explicacao_e_endereco():
    for s in servicos():
        assert s["segurado"] and s["carregado"] and s["categoria"]
        assert s["nome"] in demonstracao.ENDERECOS


# Textos


def test_texto_da_pessoa_nunca_vira_codigo():
    t = exemplo()
    t["textos"] = {"banner.texto": "<img src=x onerror=alert(1)>", "politica.direitos": "</p><script>alert(1)</script>"}
    t["respostas"]["orgao.nome"] = "<script>alert(1)</script>"
    v = Trabalho.de(t)
    assert "<img src=x" not in v.banner and "&lt;img src=x" in v.banner
    assert "<script>alert(1)" not in v.politica()


def test_continuar_navegando_como_sim_gera_aviso():
    t = exemplo()
    t["textos"] = {"banner.texto": "Ao continuar navegando, você concorda com os cookies."}
    assert "banner.texto" in visao(Trabalho.de(t))["avisos_de_texto"]
    assert visao(Trabalho.de(exemplo()))["avisos_de_texto"] == {}


def test_rejeitar_nao_sai_do_banner_nem_perde_destaque():
    t = exemplo()
    t["textos"] = {"banner.rejeitar": "", "banner.aceitar": "Aceitar tudo", "categoria.publicidade": ""}
    banner = BeautifulSoup(Trabalho.de(t).banner, "html.parser")
    aceitar, rejeitar = banner.select_one("#bc-aceitar"), banner.select_one("#bc-rejeitar")
    assert aceitar["class"] == rejeitar["class"]
    assert (aceitar.text, rejeitar.text) == ("Aceitar", "Rejeitar")
    assert not banner.select("input[name][checked]")  # opcionais começam desligados


def css_do_banner(cores):
    t = exemplo()
    t["cores"] = cores
    return Trabalho.de(t).banner


def test_sem_escolher_cor_o_rejeitar_e_igual_ao_aceitar():
    assert "#bc-rejeitar {" not in css_do_banner({})
    trocada = css_do_banner({"aceitar": "#1B7A3D"})
    assert "background: #1b7a3d" in trocada and "#bc-rejeitar {" not in trocada  # o rejeitar segue o aceitar
    assert "#bc-rejeitar { border-color: #6b3fa0; background: #6b3fa0; color: #fff; }" in css_do_banner({"rejeitar": "#6b3fa0"})
    assert "@@" not in trocada


@pytest.mark.parametrize("cor", ["red", "#fff", "#0b5c8a; } body { display: none", "#0b5c8a\n", "</style><script>", None, 7])
def test_cor_que_nao_e_codigo_e_ignorada(cor):
    assert css_do_banner({"aceitar": cor, "rejeitar": cor, "contorno": cor}) == css_do_banner({})


def test_a_letra_do_botao_sempre_da_para_ler():
    tons = range(0, 256, 15)
    for cor in (f"#{r:02x}{g:02x}{b:02x}" for r in tons for g in tons for b in tons):
        assert cores.contraste(cor, {"#fff": "#ffffff", "#000": "#000000"}[cores.letra(cor)]) >= 4.5, cor


def test_avisos_de_cor_recomendam_sem_proibir():
    assert cores.avisos({}) == cores.avisos({"aceitar": "#1b7a3d"}) == []
    (diferente,) = cores.avisos({"rejeitar": "#6b3fa0"})
    assert "recomendamos a mesma cor" in diferente
    assert any("“Rejeitar” quase some" in a for a in cores.avisos({"rejeitar": "#e3e6e8"}))
    assert ["Os botões quase somem" in a for a in cores.avisos({"aceitar": "#ffee00"})] == [True]
    assert ["difíceis de ler" in a for a in cores.avisos({"contorno": "#ffee00"})] == [True]


def test_mudar_a_cor_nao_pede_a_escolha_de_novo():
    versao = lambda html: re.search(r'VERSAO = "(\w+)"', html)[1]
    assert versao(css_do_banner({"aceitar": "#1b7a3d", "rejeitar": "#6b3fa0"})) == versao(css_do_banner({}))


# Arquivos que a pessoa abre


@pytest.mark.parametrize("conteudo", [None, [], {}, {"a": 1}, "texto", {"formato": "auditor-cookies-trabalho", "versao": 1}])
def test_arquivo_que_nao_serve_e_recusado(conteudo):
    with pytest.raises(ArquivoNaoReconhecido):
        abrir(conteudo)


def test_registro_bruto_e_auditoria_incompleta_explicam_o_motivo():
    with pytest.raises(ArquivoNaoReconhecido, match="registro bruto"):
        abrir({"targetUrl": "https://www.vilaficticia.example", "cookies": []})
    a = auditoria()
    a["coleta"]["pagina_incompleta"] = True
    with pytest.raises(ArquivoNaoReconhecido, match="incompleta"):
        abrir(a)


def test_resultado_de_auditoria_abre_sem_respostas():
    t = Trabalho.de(auditoria())
    assert not t.exemplo and not t.respostas
    assert {t.situacao(p) for p in t.pendencias} == {NOVA}


# Pacote


def test_pacote_incompleto_avisa_em_todo_lugar():
    t = Trabalho.de(exemplo())
    arquivos = pacote.arquivos(t)
    assert pacote.nome_do_pacote(t) == "cookies-vilaficticia.example-INCOMPLETO.zip"
    assert list(arquivos)[0] == pacote.O_QUE_FALTA
    assert all(p.pergunta in arquivos[pacote.O_QUE_FALTA] for p in t.faltam)
    assert "ainda não publique" in arquivos[pacote.FOLHA]
    assert "INCOMPLETO" in arquivos[pacote.BLOQUEIO]
    assert "não publique" in arquivos[pacote.POLITICA]


def test_pacote_completo_nao_fala_em_incompleto():
    t = trabalho_completo()
    with zipfile.ZipFile(io.BytesIO(pacote.compactar(t))) as z:
        assert z.namelist() == [pacote.FOLHA, pacote.BLOQUEIO, pacote.BANNER, pacote.POLITICA]
        textos = {n: z.read(n).decode() for n in z.namelist()}
    assert pacote.nome_do_pacote(t) == "cookies-vilaficticia.example.zip"
    assert not any("incompleto" in texto.lower() for texto in textos.values())
    assert "Não é parecer jurídico" in textos[pacote.FOLHA] and "Não é parecer jurídico" in textos[pacote.BANNER]


def test_folha_mostra_antes_e_depois_de_cada_linha():
    folha = BeautifulSoup(pacote.gerar_folha(Trabalho.de(exemplo())), "html.parser")
    pares = [tuple(pre.text for pre in par.select("pre")) for par in folha.select(".par")]
    trocas = {antes: depois for antes, depois in pares if "data-cookies-src" in depois}
    assert len(trocas) == 2  # Google Analytics e YouTube
    for antes, depois in trocas.items():
        assert depois == antes.replace(" src=", " data-cookies-src=")


def test_site_so_com_necessarios_nao_tem_banner_nem_codigo():
    t = Trabalho.de(so_necessarios())
    assert not visao(t)["com_banner"] and t.banner == ""
    assert set(pacote.arquivos(t)) == {pacote.O_QUE_FALTA, pacote.FOLHA, pacote.POLITICA}


def test_medicao_propria_sempre_ligada_nao_cria_opcao_vazia_no_banner():
    a = so_necessarios()
    a["rastreadores"] = [{"url": "https://www.vilaficticia.example/medir.js", "dominio": "vilaficticia.example", "proprio": True}]
    next(i for i in a["itens"] if i["id"] == "A4")["evidencias"] = ["https://www.vilaficticia.example/medir.js"]
    assert Trabalho.de(a).categorias == ["desempenho"]  # sem resposta, vale a suspeita da auditoria
    chave = "recurso:proprio www.vilaficticia.example.categoria"
    assert Trabalho.de(responder_tudo(abrir(a), {chave: "necessario"})).categorias == []
    assert Trabalho.de(responder_tudo(abrir(a), {chave: "desempenho"})).categorias == ["desempenho"]


def test_exemplo_nao_cita_prefeitura_de_verdade():
    texto = EXEMPLO.read_text(encoding="utf-8")
    assert auditoria()["site"]["url_final"] == "https://www.vilaficticia.example/"
    assert not re.search(r"[\w-]+\.(?:sp|rj|mg)\.gov\.br", texto)


# Servidor


@pytest.fixture(scope="module")
def local():
    s = servidor.criar_servidor(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def pedir(local, metodo, caminho, corpo=None, **cabecalhos):
    c = http.client.HTTPConnection("127.0.0.1", local.server_port, timeout=10)
    c.request(metodo, caminho, corpo, {k.replace("_", "-"): v for k, v in cabecalhos.items()})
    r = c.getresponse()
    return SimpleNamespace(status=r.status, corpo=r.read().decode(errors="replace"), cabecalhos=r.headers)


def test_servidor_so_atende_este_computador(local):
    assert local.server_address[0] == "127.0.0.1"
    assert pedir(local, "GET", "/").status == 200
    assert pedir(local, "GET", "/", Host="site-mau.example").status == 403
    tipo = {"Content_Type": "application/json"}
    assert pedir(local, "POST", "/api/exemplo", "null", **tipo).status == 200
    assert pedir(local, "POST", "/api/exemplo", "null", Origin="https://site-mau.example", **tipo).status == 403
    assert pedir(local, "POST", "/api/exemplo", "null", Content_Type="text/plain").status == 400


@pytest.mark.parametrize("caminho", ["/../servicos-bloqueio.json", "/..%2f..%2fREADME.md", "/exemplo.json", "/demonstracao/x/"])
def test_servidor_nao_entrega_outros_arquivos(local, caminho):
    assert pedir(local, "GET", caminho).status == 404


def test_pagina_proibe_acesso_de_fora(local):
    assert pedir(local, "GET", "/").cabecalhos["Content-Security-Policy"].startswith("default-src 'self'")


def test_abrir_duas_vezes_volta_para_a_mesma(local, monkeypatch, capsys):
    abertos = []
    monkeypatch.setattr(servidor.webbrowser, "open", abertos.append)
    servidor.executar(local.server_port)  # se não reconhecesse, ficaria servindo para sempre
    assert abertos == [local.endereco]
    assert "já está aberto" in capsys.readouterr().out


# Analisar pelo endereço


@pytest.mark.parametrize("digitado, enderecos", [
    ("www.vilaficticia.example", ["https://www.vilaficticia.example/", "http://www.vilaficticia.example/"]),
    ("  HTTP://www.VilaFicticia.example/index#topo ", ["http://www.VilaFicticia.example/index"]),
    ("vilafictícia.example", ["https://xn--vilafictcia-vcb.example/", "http://xn--vilafictcia-vcb.example/"]),
])
def test_endereco_do_site_aceita_o_jeito_que_a_pessoa_escreve(digitado, enderecos):
    obtidos = visita.enderecos_possiveis(digitado)
    assert [e.lower() for e in obtidos] == [e.lower() for e in enderecos]


@pytest.mark.parametrize("digitado", [
    "", "prefeitura", "vila ficticia.example", "ftp://vilaficticia.example", "javascript:alert(1)", "file:///C:/",
    "contato@vilaficticia.example", "http://fulana:senha@vilaficticia.example", "vilaficticia.example:99999",
])
def test_o_que_nao_e_endereco_e_recusado_antes_da_visita(digitado):
    with pytest.raises(visita.VisitaRecusada):
        visita.enderecos_possiveis(digitado)


@pytest.fixture
def coleta_de_mentira(monkeypatch):
    """Troca o coletor: nenhum site é visitado. Devolve os endereços pedidos e as pastas usadas."""
    pedidos, pastas = [], []

    def preparar(*resultados):
        fila = list(resultados)

        def coletar(site, saida, wec, base, local, cancelar=None):
            pedidos.append(site.url)
            pastas.append(saida)
            (saida / "site").mkdir(exist_ok=True)
            return SimpleNamespace(status=fila.pop(0), detalhe="detalhe técnico", robots="permitido", url_final=None)

        monkeypatch.setattr(visita, "coletar_site", coletar)
        monkeypatch.setattr(visita, "localizar_wec", lambda: Path("wec.js"))
        monkeypatch.setattr(visita.socket, "getaddrinfo", lambda *_: [])
        monkeypatch.setattr(visita, "avaliar_inspecao", lambda _: (None, None, None, auditoria()))
        monkeypatch.setattr(visita, "detalhar", lambda dados, *_: dados)
        monkeypatch.setattr(visita, "testar_aviso", lambda url, *_: ({"cliques": []}, {"1-antes": b"foto"}))
        return SimpleNamespace(pedidos=pedidos, pastas=pastas)

    return preparar


def test_visita_devolve_a_auditoria_e_apaga_os_arquivos(coleta_de_mentira):
    c = coleta_de_mentira(Status.COLETADO)
    assert visita.auditar("www.vilaficticia.example", threading.Event()) == auditoria() | {
        "robo": {"cliques": []}, "fotos": {"1-antes": b"foto"}}
    assert c.pedidos == ["https://www.vilaficticia.example/"]
    assert not c.pastas[0].exists()


def test_sem_https_tenta_http(coleta_de_mentira):
    c = coleta_de_mentira(Status.ROBOTS_NAO_CONFERIDO, Status.COLETADO)
    visita.auditar("www.vilaficticia.example", threading.Event())
    assert c.pedidos == ["https://www.vilaficticia.example/", "http://www.vilaficticia.example/"]


@pytest.mark.parametrize("status", [s for s in Status if s != Status.COLETADO])
def test_visita_que_nao_da_certo_explica_e_guarda_o_detalhe(coleta_de_mentira, status):
    coleta_de_mentira(status)
    with pytest.raises(visita.VisitaRecusada) as erro:
        visita.auditar("https://www.vilaficticia.example", threading.Event())
    assert str(erro.value) == visita.MOTIVOS[status]
    assert "detalhe técnico" in erro.value.detalhe


def test_nome_que_so_existe_com_www(coleta_de_mentira, monkeypatch):
    c = coleta_de_mentira(Status.COLETADO)

    def procurar(nome, _):
        if not nome.startswith("www."):
            raise OSError
    monkeypatch.setattr(visita.socket, "getaddrinfo", procurar)
    visita.auditar("https://vilaficticia.example/", threading.Event())
    assert c.pedidos == ["https://www.vilaficticia.example/"]


def test_endereco_que_nao_existe_e_programa_que_falta(coleta_de_mentira, monkeypatch):
    c = coleta_de_mentira()

    def falhar(erro):
        def _falhar(*_):
            raise erro
        return _falhar
    monkeypatch.setattr(visita, "localizar_wec", falhar(ErroDeColeta("WEC não encontrado.")))
    with pytest.raises(visita.VisitaRecusada, match="Falta instalar"):
        visita.auditar("www.vilaficticia.example", threading.Event())
    monkeypatch.setattr(visita.socket, "getaddrinfo", falhar(OSError()))
    with pytest.raises(visita.VisitaRecusada, match="Não achei o endereço"):
        visita.auditar("www.vilaficticia.example", threading.Event())
    assert c.pedidos == []


def test_fotos_ficam_na_memoria_e_nao_no_trabalho(local, monkeypatch):
    png = b"\x89PNG foto"
    monkeypatch.setattr(visita, "auditar", lambda *_: auditoria() | {"robo": {"cliques": []}, "fotos": {"1-antes": png}})
    tipo = {"Content_Type": "application/json"}

    def analisar():
        v = json.loads(pedir(local, "POST", "/api/auditar", json.dumps({"endereco": "www.vilaficticia.example"}), **tipo).corpo)
        local.visita.esperar(8)
        return v["codigo"], json.loads(pedir(local, "POST", "/api/andamento", json.dumps(v), **tipo).corpo)

    codigo, resposta = analisar()
    assert resposta["trabalho"]["auditoria"]["robo"]["fotos"] == {"codigo": codigo, "nomes": ["1-antes"]}
    foto = pedir(local, "GET", f"/fotos/{codigo}/1-antes")
    assert foto.status == 200 and foto.cabecalhos["Content-Type"] == "image/png"
    assert pedir(local, "GET", f"/fotos/{codigo}/2-configurar").status == 404
    assert pedir(local, "GET", f"/fotos/{codigo}/1-antes", Host="site-mau.example").status == 403
    analisar()
    analisar()
    assert len(local.fotos) == 2 and pedir(local, "GET", f"/fotos/{codigo}/1-antes").status == 404


def test_outro_site_nao_consegue_mandar_visitar(local):
    antes, corpo = local.visita, json.dumps({"endereco": "www.vilaficticia.example"})
    r = pedir(local, "POST", "/api/auditar", corpo, Content_Type="application/json", Origin="https://site-mau.example")
    assert r.status == 403
    assert local.visita is antes


@pytest.mark.skipif(not shutil.which("website-evidence-collector"), reason="precisa do WEC")
def test_visita_de_verdade_em_site_ficticio_deste_computador():
    """O caminho inteiro com o WEC real. localhost é o site; 127.0.0.1 faz o papel de outra empresa."""
    localizar_wec()

    class Resposta(servidor.BaseHTTPRequestHandler):
        def do_GET(self):
            porta = self.server.server_port
            tipo, corpo, cookie = {
                "/": ("text/html", f'<script src="http://127.0.0.1:{porta}/contador.js"></script>'
                                   '<div id="cookie-banner"><p>Usamos cookies.</p><button>Aceitar</button></div>', "sessao=1"),
                "/contador.js": ("text/javascript", "document.cookie = '_ga=GA1.1.1.1; max-age=3600'", "rastro=1"),
            }.get(self.path, ("", "", ""))
            self.send_response(200 if tipo else 404)
            if tipo:
                self.send_header("Content-Type", tipo)
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(corpo.encode())

        def log_message(self, *_):
            pass

    s = servidor.ThreadingHTTPServer(("127.0.0.1", 0), Resposta)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    etapas = []
    try:
        dados = visita.auditar(f"http://localhost:{s.server_port}", threading.Event(), etapas.append)
    finally:
        s.shutdown()
        s.server_close()
    assert etapas == [visita.CONFERINDO, visita.VISITANDO, visita.CLICANDO, visita.COMPARANDO, visita.PROCURANDO]
    if localizar_chrome() and importlib.util.find_spec("playwright"):
        assert dados["robo"]["botoes"] == {"aceitar": ["Aceitar"]} and dados["robo"]["cliques"] == []
        assert set(dados.pop("fotos")) == {"1-antes"}
    assert {"sessao", "rastro", "_ga"} <= {c["nome"] for c in dados["cookies"]}
    assert dados["banner"] == {"encontrado": True, "forma": "só aceitar"}
    assert visao(Trabalho.de(abrir(dados)))["site"] == "localhost"


# Endereços gerais e recursos fora do catálogo


def com_endereco(host: str, tipos: list[str] | None = None, **mais) -> dict:
    """A auditoria do exemplo com mais um endereço de fora. tipos None: análise feita por uma versão anterior."""
    a = auditoria() | mais
    next(i for i in a["itens"] if i["id"] == "A7")["evidencias"].append(host)
    if tipos is None:
        a.pop("enderecos")
    else:
        a["enderecos"][host] = {"servicos": [], "tipos": tipos}
    return a


@pytest.mark.parametrize("host", ["www.google.com", "www.gstatic.com", "clients1.google.com"])
@pytest.mark.parametrize("tipos", [None, ["script"]])
def test_endereco_geral_do_google_nunca_vira_pergunta(host, tipos):
    a = com_endereco(host, tipos)
    for tira_quadro in (False, True):
        if tira_quadro:  # sem YouTube, ninguém explica o endereço: vale a entrada geral
            next(i for i in a["itens"] if i["id"] == "A7")["evidencias"].remove("www.youtube.com")
        t = Trabalho.de(a)
        assert not any("google.com" in p.pergunta or "gstatic" in p.pergunta for p in t.pendencias)
        assert host not in t.bloqueio.pendentes
    assert "Arquivos do Google para sites" in {c.grupo for c in pergunta(t, "recursos").campos}


def test_cookie_do_recaptcha_explica_o_endereco_geral():
    a = com_endereco("www.google.com")
    a["cookies"].append(a["cookies"][0] | {"nome": "_GRECAPTCHA", "dominio": "www.google.com"})
    next(i for i in a["itens"] if i["id"] == "A7")["evidencias"].remove("www.youtube.com")
    assert "reCAPTCHA" in {c.grupo for c in pergunta(Trabalho.de(a), "recursos").campos}


def test_codigo_nao_libera_o_google_inteiro():
    t = Trabalho.de(responder_tudo(abrir(com_endereco("www.google.com", ["script"]))))
    liberados = json.loads(re.search(r'"liberados": (\[.*?\])', t.bloqueio.html, re.S)[1])
    assert "www.google.com" not in liberados and "fonts.gstatic.com" in liberados
    assert t.bloqueio.completo


@pytest.mark.parametrize(("host", "tipos", "categoria"), [
    ("img.empresa.example", ["image"], "necessario"), ("cdn.empresa.example", ["script"], "necessario"),
    ("metrics.empresa.example", ["script"], "desempenho"),
])
def test_desconhecido_com_pista_so_precisa_de_confirmacao(host, tipos, categoria):
    p = pergunta(Trabalho.de(com_endereco(host, tipos)), "recursos_outros")
    assert p.tipo == CONFERIR and p.campos[0].sugestao == categoria and p.campos[0].dica


def test_desconhecido_sem_pista_pede_so_uma_decisao():
    a = auditoria() | {"apresentacoes": {"clima-ficticio.example": "Clima Fictício. Previsão do tempo para sites"}}
    p = pergunta(Trabalho.de(a), CLIMA)
    assert [c.rotulo for c in p.campos if not c.sugestao] == ["Como tratar"]
    assert "“Clima Fictício. Previsão do tempo para sites”" in p.explicacao and not p.pergunta.startswith("O que é")


# Não exibir


OBRIGATORIOS = ["banner.texto", "banner.link", "categoria.necessario", "categoria.publicidade", "recusar.publicidade", "politica.escolhas",
                "politica.navegador", "politica.direitos", "politica.mudancas", "secao.responsavel", "secao.exterior", "bc-rejeitar"]


def test_so_os_cinco_textos_de_apoio_podem_ser_escondidos():
    assert set(PODE_ESCONDER) == {
        "banner.titulo", "politica.resumo", "politica.o-que-sao", "politica.compartilhamento", "politica.o-que-mudou"}
    completo = trabalho_completo()
    base = responder_tudo(exemplo(), {f"{CLIMA}.categoria": "funcionalidade"})
    sopa = lambda t: BeautifulSoup(t.politica() + t.banner, "html.parser")
    for id_ in PODE_ESCONDER:
        t = Trabalho.de(base | {"ocultos": [id_]})
        assert len(sopa(t).get_text(" ")) < len(sopa(completo).get_text(" ")), id_
        assert completo.textos_editaveis[id_].split("\n")[0] not in sopa(t).get_text(" "), id_
        assert not re.search(r"<p>\s*</p>|<h2[^>]*>[^<]*</h2>\s*(?:<h2|</body)", t.politica() + t.banner), id_
        pagina = BeautifulSoup(t.politica(), "html.parser")
        destinos = [a["href"][1:] for a in pagina.select('a[href^="#"]')]
        assert all(pagina.find(id=d) for d in destinos), id_  # nenhum link para uma parte que sumiu


def test_trabalho_antigo_que_escondia_parte_obrigatoria_volta_a_mostrar():
    t = exemplo() | {"ocultos": [*OBRIGATORIOS, 7]}
    aberto, normal = Trabalho.de(t), Trabalho.de(exemplo())
    assert abrir(t)["ocultos"] == []
    assert (aberto.banner, aberto.politica()) == (normal.banner, normal.politica())
    assert {"orgao", "encarregado", "exterior"} <= {p.id for p in aberto.pendencias}  # e volta a perguntar


def test_esconder_nao_muda_a_escolha_ja_feita():
    t = Trabalho.de(exemplo() | {"ocultos": list(PODE_ESCONDER)})
    banner = BeautifulSoup(t.banner, "html.parser")
    assert [b.get_text() for b in banner.select(".bc-botoes button")] == ["Aceitar", "Rejeitar", "Configurar"]
    versao = lambda x: re.search(r'VERSAO = "(\w+)"', x.banner)[1]
    assert versao(t) == versao(Trabalho.de(exemplo()))


# Vocabulário


def test_a_aplicacao_diz_banner_e_nunca_aviso():
    v = visao(Trabalho.de(exemplo()))
    ditos = [*(p[k] for p in v["pontos"] for k in ("titulo", "acontece", "importa", "sera_feito")),
             *(p[k] for p in v["partes"] for k in ("parte", "frase")), *(q[k] for q in v["quesitos"] for k in ("pergunta", "visto")),
             *(t for quatro in TEXTOS.values() for t in quatro), *CERTOS.values()]
    assert any("banner" in t for t in ditos) and not [t for t in ditos if re.search(r"\baviso\b", t, re.I)]


def test_a_tela_so_usa_os_dois_tipos_de_pergunta():
    v = visao(Trabalho.de(exemplo()))
    assert set(v["contagem"]) == {p["tipo"] for p in v["pendencias"]} == {"responder", "conferir"}
    tipos = [p["tipo"] for p in v["pendencias"]]
    assert tipos == sorted(tipos, reverse=True)  # primeiro o que só o órgão sabe
    assert next(p for p in v["pendencias"] if p["id"] == "base_legal")["tipo"] == "responder"


# Quesitos e dados pessoais


def test_lista_de_quesitos_traz_todos_e_bate_com_a_auditoria():
    a = auditoria()
    quesitos = {q["id"]: q for q in visao(Trabalho.de(a))["quesitos"]}
    assert len(quesitos) == 21 and {q["resultado"] for q in quesitos.values()} <= {"certo", "corrigir", "analisar", "nao_se_aplica"}
    nomes = {"nao_conforme": "corrigir", "atencao": "analisar", "conforme": "certo", "nao_verificado": "analisar"}
    descritivos = {i["id"] for i in a["itens"] if i["conclusao"] == "descritivo"}
    assert descritivos == {"A5", "A7", "B0"} and not descritivos & set(quesitos)  # viram dados e resumo, sem resultado
    for i in (x for x in a["itens"] if x["id"] not in descritivos):
        esperado = "nao_se_aplica" if i["id"] == "B3" else nomes[i["conclusao"]]  # o aviso do exemplo não tem rejeitar
        assert quesitos[i["id"]]["resultado"] == esperado and quesitos[i["id"]]["visto"]
    v = visao(Trabalho.de(a))
    dados = {d["titulo"]: d["visto"] for d in v["dados_da_politica"]}
    assert "400 dias" in dados["Validade de cada cookie"] and "6 endereços" in dados["Empresas que o site chama"]
    assert "Pessoa Encarregada" in dados["Encarregado de dados"] and v["resumo_do_aviso"] == "Tipo de escolha: só aceitar."
    assert len(v["nao_avalia"]) == 5
    antiga = {q["id"]: q for q in visao(Trabalho.de({k: v for k, v in a.items() if k != "do_site"}))["quesitos"]}
    assert len(antiga) == 21 and antiga["D4"]["resultado"] == "analisar" and antiga["D4"]["nao_testado"]


@pytest.mark.parametrize(("guarda", "so_a_visita", "grau"), [
    ("Um código, sem significado visível.", False, "provavel"), ("Um código, sem significado visível.", True, "depende"),
    ("Só um sim ou não.", False, "pouco"), ("A preferência escolhida.", False, "pouco"), ("Um e-mail.", True, "sim"),
    ("Um número de CPF.", False, "sim"), ("Um conjunto de informações: localização, data e hora.", False, "provavel"),
    ("Um conjunto de informações.", False, "sem_pista"), ("", False, "sem_pista"),
    ("Dentro: só um sinal de visita em andamento. Enviado ao Matomo: endereço IP.", True, "pouco"),
])
def test_estimativa_de_dado_pessoal(guarda, so_a_visita, grau):
    assert avaliar(guarda, so_a_visita) == grau


def test_codigo_de_publicidade_e_provavel_mesmo_durando_so_a_visita():  # questão 58
    assert avaliar("Um código, sem significado visível.", True, publicidade=True) == "provavel"
    assert avaliar("Só um sim ou não.", True, publicidade=True) == "pouco"  # só muda o que é código
    t = exemplo()
    linha = lambda: next(c for c in visao(Trabalho.de(t))["conteudos"] if c["nome"] == "VISITOR_INFO1_LIVE")
    next(c for c in t["auditoria"]["cookies"] if c["nome"] == "VISITOR_INFO1_LIVE")["sessao"] = True
    assert linha()["grau"] == "provavel"


def test_resposta_da_pessoa_muda_a_estimativa():
    t = exemplo()
    linha = lambda: next(c for c in visao(Trabalho.de(t))["conteudos"] if c["nome"] == "clima_cidade")
    assert linha()["grau"] == "pouco"
    t["respostas"]["cookie:clima_cidade@www.vilaficticia.example.dados"] = "Dados que identificam a pessoa, como nome ou e-mail."
    assert linha()["grau"] == "sim"


def test_toda_estimativa_tem_um_campo_na_tela_3():
    for a in (auditoria(), exemplo()):
        t = Trabalho.de(a)
        campos = {c.id for p in t.pendencias for c in p.campos}
        ids = [c["campo"] for c in visao(t)["conteudos"]]
        assert ids and set(ids) <= campos  # nenhuma se perde ao sair da tela 2


def test_so_os_campos_da_empresa_ficam_recolhidos():
    p = pergunta(Trabalho.de(auditoria()), CLIMA)
    assert [c.detalhe for c in p.campos if c.detalhe] == ["De quem é", "País", "Papel", "Prazo"]
    assert [c.rotulo for c in p.campos if not c.detalhe] == ["Como tratar", "O que ele faz"]
    assert all(c.sugestao for c in p.campos if c.detalhe)  # recolhido, mas nunca vazio
