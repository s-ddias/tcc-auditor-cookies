import pytest

from auditor.banner import Acao, classificar_botao, detectar_banner
from auditor.regras import Conclusao, Item
from auditor.regras_banner import avaliar_bloco_b
from auditor.regras_banner import forma_de_consentimento

COMPLETO = """
<link href="/o/cookies-banner-web/main.css" rel="stylesheet">
<div class="cookies-banner" role="dialog" style="display: block;">
 <div id="p_p_id_CookiesBannerPortlet_"><div class="row">
  <div><p>Utilizamos cookies para melhorar sua experiência.</p></div>
  <div><button class="btn btn-link">Configuração</button></div>
  <div><button class="btn btn-sec">Aceitar tudo</button></div>
  <div><button class="btn btn-sec">Recusar tudo</button></div>
 </div></div>
</div>"""

SO_ACEITAR = """
<div id="cookie-banner" style="display: block;">
 Este site utiliza cookies. Ao continuar navegando, você concorda com nossa
 <a href="/p">Política de Privacidade</a>. <button onclick="x()">Aceitar</button>
</div>"""


def pagina(corpo):
    return f"<html><head><title>t</title></head><body class='tem-cookie'><p>Notícias</p>{corpo}</body></html>"


def detectar(corpo):
    return detectar_banner(pagina(corpo))


def bloco_a(**conclusoes):
    padrao = {i: Conclusao.CONFORME for i in ("A1", "A2", "A3", "A4")}
    return [Item(k, "", v, "", (), ()) for k, v in (padrao | conclusoes).items()]


def avaliar(corpo, **a):
    return {i.id: i for i in avaliar_bloco_b(detectar(corpo), bloco_a(**a))}


# Textos dos botões


@pytest.mark.parametrize(
    ("texto", "acao"),
    [
        ("Aceitar tudo", Acao.ACEITAR),
        ("CONCORDO", Acao.ACEITAR),
        ("Ok", Acao.ACEITAR),
        ("Ok, entendi!", Acao.ACEITAR),
        ("Recusar tudo", Acao.RECUSAR),
        ("Rejeitar cookies", Acao.RECUSAR),
        ("Não aceito", Acao.RECUSAR),
        ("Aceitar somente necessários", Acao.RECUSAR),
        ("Apenas essenciais", Acao.RECUSAR),
        ("Configurações", Acao.CONFIGURAR),
        ("Personalizar", Acao.CONFIGURAR),
        ("Gerenciar preferências", Acao.CONFIGURAR),
        ("Preferências de cookies", Acao.CONFIGURAR),
        ("Salvar preferências", Acao.SALVAR),
        ("Aceitar selecionados", Acao.SALVAR),
        ("Política de Privacidade", None),
        ("Saiba mais", None),
        ("Fechar", None),
        ("", None),
    ],
)
def test_classificar_botao(texto, acao):
    assert classificar_botao(texto) == acao


# Detecção


def test_banner_completo():
    d = detectar(COMPLETO)
    assert d.plataformas == ("Liferay",)
    assert [b.acao for b in d.banner.botoes] == [Acao.CONFIGURAR, Acao.ACEITAR, Acao.RECUSAR]
    assert "Notícias" not in d.banner.texto


def test_banner_so_com_aceitar():
    banner = detectar(SO_ACEITAR).banner
    assert [b.texto for b in banner.botoes] == ["Aceitar"]
    assert banner.trecho_tacito == "Ao continuar navegando, você concorda"


def test_botao_de_recusar_fora_do_bloco_de_texto():
    d = detectar(
        '<div class="cookie-box"><div><p>Usamos cookies.</p><button>Aceitar</button></div>'
        "<div><button>Recusar</button></div></div>"
    )
    assert {b.acao for b in d.banner.botoes} == {Acao.ACEITAR, Acao.RECUSAR}


def test_banner_sem_nome_que_o_identifique():
    d = detectar('<div class="x1"><p>Usamos cookies neste portal.</p><a href="#">Entendi</a></div>')
    assert d.banner.com_acao(Acao.ACEITAR)


def test_aviso_sem_nenhuma_opcao():
    d = detectar('<div id="aviso-cookies">Este portal utiliza cookies. <a href="/p">Saiba mais</a></div>')
    assert d.banner is not None
    assert d.banner.botoes == ()


@pytest.mark.parametrize(
    "corpo",
    [
        "",
        '<footer><form><input name="q"><button>OK</button></form><a href="/c">Política de Cookies</a></footer>',
        '<ul><li><a href="/c">Política de Privacidade e Cookies</a></li></ul>',
        '<div><p>Inscrições abertas</p><button>Aceitar</button></div>',
        "<script>var cookie = 'Aceitar cookies';</script>",
    ],
)
def test_paginas_sem_banner(corpo):
    d = detectar(corpo)
    assert d.banner is None
    assert not d.escondido


@pytest.mark.parametrize("estilo", ['style="display: none"', "hidden", 'style="visibility:hidden;"'])
def test_banner_escondido(estilo):
    d = detectar(f"<div {estilo}>{SO_ACEITAR}</div>")
    assert d.banner is None
    assert d.escondido


def test_botao_escondido_nao_conta():
    d = detectar(
        '<div id="cookie">Usamos cookies. <button>Aceitar</button>'
        '<button style="display:none">Recusar</button></div>'
    )
    assert not d.banner.com_acao(Acao.RECUSAR)


@pytest.mark.parametrize(
    ("texto", "tacito"),
    [
        ("Ao continuar navegando, você concorda com o uso de cookies.", True),
        ("Ao navegar neste site, você aceita os cookies que usamos.", True),
        ("Se você continuar neste site, consideramos que concorda com os cookies.", True),
        ("Ao utilizar nossos serviços, você está ciente e concorda com os cookies.", True),
        ("Continuando a navegar, você concorda com os cookies.", True),
        ("Se continuar navegando neste site, você assume concordar com nossa Política.  Cookies.", True),
        ("Ao navegar no portal, você estará concordando com os cookies.", True),
        ("Ao acessar este portal, você está de acordo com os cookies.", True),
        ("O uso continuado do site implica aceitação dos cookies.", True),
        ('Ao clicar em "Aceitar", você concorda com os cookies.', False),
        ('Ao selecionar "Aceitar todos", você consente com a utilização de cookies.', False),
        ("Usamos cookies. Você pode continuar navegando sem aceitar.", False),
        ("Ao acessar o portal, você pode aceitar ou recusar os cookies.", False),
        ("Ao acessar o portal, pedimos seu consentimento para usar cookies.", False),
        ("Ao continuar navegando sem escolher, só usamos cookies necessários.", False),
    ],
)
def test_consentimento_tacito(texto, tacito):
    banner = detectar(f'<div id="cookies">{texto} <button>Aceitar</button></div>').banner
    assert bool(banner.trecho_tacito) == tacito


# Itens B0 a B4 e B11


def test_itens_do_banner_completo():
    itens = avaliar(COMPLETO, A1=Conclusao.NAO_CONFORME)
    assert "aceitar/rejeitar" in itens["B0"].justificativa
    for id_ in ("B1", "B2", "B3", "B4", "B11"):
        assert itens[id_].conclusao == Conclusao.CONFORME
    assert all(i.confirmar for i in itens.values())


@pytest.mark.parametrize(
    ("a", "esperado"),
    [
        ({"A1": Conclusao.NAO_CONFORME}, Conclusao.NAO_CONFORME),
        ({"A3": Conclusao.ATENCAO}, Conclusao.NAO_CONFORME),
        ({}, Conclusao.ATENCAO),  # só necessários: banner desnecessário
        ({"A2": Conclusao.NAO_VERIFICADO}, Conclusao.ATENCAO),
    ],
)
def test_banner_so_com_aceitar_depende_do_bloco_a(a, esperado):
    itens = avaliar(SO_ACEITAR, **a)
    assert "só aceitar" in itens["B0"].justificativa
    assert itens["B2"].conclusao == esperado
    assert itens["B4"].conclusao == esperado
    assert itens["B11"].conclusao == esperado
    assert itens["B3"].conclusao == Conclusao.NAO_VERIFICADO


def test_so_necessarios_explica_que_o_banner_e_desnecessario():
    assert "desnecessário ou impreciso" in avaliar(SO_ACEITAR)["B2"].justificativa


def test_base_legal_do_consentimento_tacito():
    assert avaliar(SO_ACEITAR)["B11"].base_legal == (
        "Guia ANPD, p. 19-20: consentimento inequívoco",
        "LGPD, art. 5º, XII",
    )


def test_rejeitar_com_estilo_diferente_pede_comparacao():
    corpo = COMPLETO.replace('class="btn btn-sec">Recusar', 'class="btn-link">Recusar')
    assert avaliar(corpo)["B3"].conclusao == Conclusao.ATENCAO


def test_categorias_no_proprio_banner():
    corpo = (
        '<div id="cookies">Usamos cookies. <input type="checkbox"> Desempenho '
        "<button>Aceitar selecionados</button></div>"
    )
    itens = avaliar(corpo)
    assert "seleção por categoria" in itens["B0"].justificativa
    assert itens["B4"].conclusao == Conclusao.CONFORME


@pytest.mark.parametrize(
    ("a", "esperado"),
    [
        ({"A2": Conclusao.NAO_CONFORME}, Conclusao.NAO_CONFORME),
        ({}, Conclusao.CONFORME),
        ({"A3": Conclusao.ATENCAO}, Conclusao.ATENCAO),
    ],
)
def test_sem_banner_depende_do_bloco_a(a, esperado):
    itens = avaliar("", **a)
    assert itens["B1"].conclusao == esperado
    assert itens["B2"].conclusao == Conclusao.NAO_VERIFICADO


def test_plataforma_sem_banner_visivel_pede_conferencia():
    itens = avaliar('<script src="https://cdn.cookielaw.org/x.js"></script>', A1=Conclusao.NAO_CONFORME)
    assert itens["B1"].conclusao == Conclusao.ATENCAO
    assert itens["B1"].evidencias == ("plataforma: OneTrust",)


def test_banner_configurado_que_nao_apareceu_nao_e_ausencia():
    corpo = (
        '<script type="application/json">{"eu_cookie_compliance":{"popup_enabled":true,'
        '"popup_html_info":"\\u003Cbutton\\u003ECONTINUAR"}}</script>'
    )
    b1 = avaliar(corpo, A1=Conclusao.NAO_CONFORME)["B1"]
    assert b1.conclusao == Conclusao.ATENCAO
    assert b1.evidencias == ("plataforma: Drupal EU Cookie Compliance",)


def test_sem_banner_em_pagina_incompleta_nao_e_ausencia():
    itens = avaliar_bloco_b(detectar(""), bloco_a(A1=Conclusao.NAO_CONFORME), pagina_incompleta=True)
    assert itens[1].conclusao == Conclusao.ATENCAO


def test_sem_pagina_salva_nada_e_avaliado():
    itens = avaliar_bloco_b(None, bloco_a())
    assert [i.id for i in itens] == ["B0", "B1", "B2", "B3", "B4", "B11"]
    assert {i.conclusao for i in itens} == {Conclusao.NAO_VERIFICADO}


def test_aceitar_opcionais_nao_e_salvar_opcoes():
    assert classificar_botao("Aceitar opcionais") == Acao.ACEITAR
    assert classificar_botao("Confirmar opções") == Acao.SALVAR


# Casos da primeira rodada de coleta


def test_botao_feito_com_div():
    d = detectar("""
    <div id="lgpd"><div>Nosso site usa cookies. Ao continuar você concorda com a Política.</div>
     <div class="cont_btn"><div class="btn_fechar">ACEITAR</div><div class="btn_abrir">PERSONALIZAR</div></div>
    </div>""")
    assert [(b.texto, b.acao) for b in d.banner.botoes] == [
        ("ACEITAR", Acao.ACEITAR), ("PERSONALIZAR", Acao.CONFIGURAR),
    ]


def test_botao_reconhecido_pelo_cursor():
    d = detectar('<div id="cookies">Usamos cookies.<div style="cursor: pointer;">Eu concordo</div></div>')
    assert [b.acao for b in d.banner.botoes] == [Acao.ACEITAR]


def test_div_dentro_de_botao_nao_conta_duas_vezes():
    d = detectar('<div id="cookies">Usamos cookies.<button><span class="btn-texto">Aceitar</span></button></div>')
    assert len(d.banner.botoes) == 1


@pytest.mark.parametrize(
    ("estilo", "visivel"),
    [
        ("position: fixed; visibility: hidden; transform: translateY(100%); transition: 500ms", True),
        ("position: fixed; visibility: hidden", False),
        ("display: none; position: fixed; transform: translateY(100%); transition: 500ms", False),
    ],
)
def test_banner_no_meio_da_animacao_conta_como_visivel(estilo, visivel):
    d = detectar(f'<div class="lgpd" style="{estilo}">Usamos cookies. <button>Ciente</button></div>')
    assert (d.banner is not None) == visivel


# Forma "seleção por categoria" (decisão de 16/12/2026)

BARRA = '<div class="cookie-bar"><p>Usamos cookies.</p>{}</div>'
ACEITAR_E_PERSONALIZAR = "<button>Aceitar</button><button>Personalizar</button>"
PAINEL = (
    '<div id="painel-cookies" style="display:none"><p>Escolha os cookies.</p>'
    '<input type="checkbox" name="necessarios" checked disabled>{}</div>'
)
OUTRA_CAIXA = '<input type="checkbox" name="estatisticas">'


@pytest.mark.parametrize(
    "html, forma",
    [
        (BARRA.format(ACEITAR_E_PERSONALIZAR) + PAINEL.format(OUTRA_CAIXA), "seleção por categoria"),
        # Sem painel, o link pode só abrir a política.
        (BARRA.format(ACEITAR_E_PERSONALIZAR), "indefinida pelo código"),
        (BARRA.format(ACEITAR_E_PERSONALIZAR) + PAINEL.format(""), "indefinida pelo código"),
        # Caixas de outro assunto não contam.
        (
            BARRA.format(ACEITAR_E_PERSONALIZAR) + f"<form><p>Notícias por e-mail</p>{OUTRA_CAIXA * 3}</form>",
            "indefinida pelo código",
        ),
        (
            BARRA.format(ACEITAR_E_PERSONALIZAR + "<button>Rejeitar</button>") + PAINEL.format(OUTRA_CAIXA),
            "aceitar/rejeitar",
        ),
    ],
)
def test_forma_com_painel_de_categorias(html, forma):
    assert forma_de_consentimento(detectar_banner(f"<body>{html}</body>").banner) == forma
