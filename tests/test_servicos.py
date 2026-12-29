"""O catálogo de serviços e o que a aplicação tira dele."""

import json
import re
import threading
from urllib.parse import urlsplit

import pytest

from auditor.aplicacao.detalhes import apresentar_empresas, detalhar, formato
from auditor.bloqueio import servicos as da_lista
from auditor.servicos import CONTROLADOR, OPERADOR, catalogo, descrever_nome, pertence, reconhecer, usos, vistos

SERVICOS = catalogo()["servicos"]
ENDERECO = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?")


@pytest.mark.parametrize("s", SERVICOS, ids=lambda s: s["nome"])
def test_todo_servico_do_catalogo_esta_completo(s):
    empresa = catalogo()["empresas"][s["empresa"]]
    assert s["para_que"] and s["prazo"] and s["papel"] in (OPERADOR, CONTROLADOR)
    assert empresa["nome"] and empresa["politica"].startswith("https://")
    assert s["enderecos"] and all(ENDERECO.fullmatch(e) for e in s["enderecos"])
    assert not s.get("categoria") or s["motivo"]  # toda sugestão diz por quê


def test_o_que_o_catalogo_nao_classifica_esta_na_lista_de_bloqueio():
    """Sem isso, o serviço não viraria pergunta nem seria segurado."""
    for s in SERVICOS:
        if s.get("categoria"):
            continue
        for endereco in s["enderecos"]:
            host = endereco.split("/")[0]
            assert any(pertence(host, d) for b in da_lista() for d in b["dominios"]), endereco


@pytest.mark.parametrize(("url", "nome"), [
    ("https://www.googletagmanager.com/gtag/js?id=G-1", "Google Analytics"),
    ("https://www.googletagmanager.com/gtag/js?id=AW-1", "Anúncios do Google"),
    ("https://www.googletagmanager.com/gtm.js?id=GTM-1", "Google Tag Manager"),
    ("https://www.google.com/recaptcha/api.js", "reCAPTCHA"), ("https://www.gstatic.com/recaptcha/x.js", "reCAPTCHA"),
    ("https://www.google.com/maps/embed?pb=1", "Google Maps"), ("https://fonts.gstatic.com/a.woff2", "Google Fonts"),
    ("https://cdn.jsdelivr.net/npm/x.js", "jsDelivr"),
])
def test_o_mesmo_endereco_do_google_pode_ser_varios_servicos(url, nome):
    assert reconhecer(urlsplit(url))[0]["nome"] == nome


@pytest.mark.parametrize("url", ["https://www.google.com/", "https://naoehotjar.com/", "https://hotjar.com.vila.example/"])
def test_endereco_parecido_nao_engana(url):
    assert reconhecer(urlsplit(url)) is None


def test_uso_dos_enderecos_nao_guarda_o_codigo_da_conta():
    assert "G-SEGREDO" not in json.dumps(usos([("https://www.googletagmanager.com/gtag/js?id=G-SEGREDO", "script")]))


def test_endereco_chamado_de_dentro_de_um_quadro_fica_com_o_servico_dono():
    dados = {
        "enderecos": usos([("https://www.youtube.com/embed/x", "document")]), "rastreadores": [],
        "itens": [{"id": "A7", "evidencias": ["www.youtube.com", "play.google.com"]}],
    }
    assert [(s.chave, s.hosts) for s in vistos(dados)] == [("YouTube", ("www.youtube.com", "play.google.com"))]


@pytest.mark.parametrize(("nome", "categoria"), [
    ("ma_popup_visitor", "necessario"), ("_GRECAPTCHA", "necessario"), ("pll_language", "funcionalidade"), ("xyz123", None),
])
def test_pista_pelo_nome(nome, categoria):
    assert descrever_nome(nome).get("categoria") == categoria


# O formato do que ficou guardado


@pytest.mark.parametrize(("valor", "frase"), [
    ("true", "Só um sim ou não."), ("1", "Só um sim ou não."), ("1765900000000", "Uma data e hora."), ("42", "Um número."),
    ('{"visitorId":"x","geo":{"lat":1}}', "Um conjunto de informações: localização, código do visitante."),
    ("alguem@vila.example", "Um e-mail."), ("10.0.0.7", "Um endereço IP."), ("123.456.789-00", "Um número de CPF."),
    ("pt-BR", "A preferência escolhida."), ('{"a":1}', "Um conjunto de informações."), ({"a": 1}, "Um conjunto de informações."),
    ("f3a9c1d2e4b5", "Um código, sem significado visível."), ("", "Nada: veio vazio na visita."), (None, ""),
])
def test_formato_descreve_sem_mostrar_o_valor(valor, frase):
    assert formato(valor) == frase


def test_detalhar_nao_guarda_o_valor_dos_cookies(tmp_path):
    inspecao = {
        "destinationUri": "https://www.vilaficticia.example/", "browser": {"user_agent": "teste"}, "links": {},
        "cookies": [{"name": "sessao", "domain": "www.vilaficticia.example", "value": "VALOR-SECRETO-123"}],
        "localStorage": {"https://www.vilaficticia.example": {"menu": {"value": "OUTRO-SECRETO-456"}}},
    }
    (tmp_path / "inspection.json").write_text(json.dumps(inspecao), encoding="utf-8")
    dados = detalhar({"itens": []}, tmp_path, threading.Event(), lambda *_: "")
    assert set(dados["conteudos"]) == {"cookie:sessao@www.vilaficticia.example", "armazenamento:menu"}
    assert "SECRETO" not in json.dumps(dados)


def test_apresentacao_vem_da_pagina_da_propria_empresa():
    dados = {"itens": [{"id": "A7", "evidencias": ["cdn.abc.example", "x.def.example", "fonts.gstatic.com"]}], "rastreadores": []}
    pedidas = []

    def baixar(url, _):
        pedidas.append(url)
        return "" if "abc" in url else '<title> DEF </title><meta name="Description" content="Mapas para sites.">'

    assert apresentar_empresas(dados, "teste", threading.Event(), baixar) == {"def.example": "DEF. Mapas para sites"}
    assert pedidas == ["https://def.example/", "https://abc.example/"]  # só os desconhecidos, e antes os sem pista

def test_jsdelivr_diz_se_o_arquivo_e_do_vlibras():
    vlibras = "https://cdn.jsdelivr.net/gh/spbgovbr-vlibras/vlibras-portal@v7.12.3/app/vlibras-plugin.js"
    bootstrap = "https://cdn.jsdelivr.net/npm/bootstrap@5/dist/js/bootstrap.min.js"

    def origens(*urls):
        return usos([(u, "script") for u in urls])["cdn.jsdelivr.net"]["origens"]

    assert origens(vlibras) == ["vlibras"] and origens(bootstrap) == ["site"] and origens(vlibras, bootstrap) == ["site", "vlibras"]
    assert "origens" not in usos([("https://www.youtube.com/embed/x", "document")])["www.youtube.com"]
