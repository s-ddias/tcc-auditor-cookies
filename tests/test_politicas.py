from auditor.politicas import escolher_links

PAGINA = "https://www.cidade.sp.gov.br/"


def escolher(*links):
    return [url for _, url in escolher_links(list(links), PAGINA)]


def test_politica_de_cookies_vem_antes_e_links_alheios_saem():
    assert escolher(
        ("LGPD", "/lgpd"),
        ("Política de Privacidade", "/privacidade#topo"),
        ("Saiba mais", "/pagina/politica-de-cookies"),
        ("Privacidade", "https://policies.google.com/privacy"),
        ("Notícias", "/noticias"),
        ("Curso de panetone e cookies", "/noticias/cookies-de-natal"),
        ("Política de Privacidade", "javascript:abrir()"),
    ) == [PAGINA + "pagina/politica-de-cookies", PAGINA + "privacidade", PAGINA + "lgpd"]


def test_endereco_com_acento_codificado():
    url = PAGINA + "w/acesso-%C3%A0-prote%C3%A7%C3%A3o-de-dados-pessoais"
    assert escolher(("Saiba mais", url)) == [url]


def test_politica_publicada_como_noticia():
    url = PAGINA + "noticia/1/politica.html"
    assert escolher(("Política de Privacidade", url)) == [url]


def test_link_para_a_propria_pagina_nao_conta():
    assert escolher(("Gerenciar privacidade", "#privacidade")) == []
