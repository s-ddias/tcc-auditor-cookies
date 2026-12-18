"""O bloqueio é testado na página fictícia, num navegador de verdade.

Todo endereço de fora recebe uma resposta inventada: nada sai do computador.
"""

import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from auditor.banner import Acao, detectar_banner
from auditor.bloqueio import gerar_bloqueio
from auditor.demonstracao import criar_servidor, montar_pagina

GA = "https://www.googletagmanager.com/gtag/js?id=G-FICTICIO"
GTM = "https://www.googletagmanager.com/gtm.js?id=GTM-FICTICIO"
VIDEO = "https://www.youtube.com/embed/M7lc1UVf-VE"
CLIMA = "https://clima.empresa-ficticia.example/previsao.js"
OPCIONAIS = {GA, GTM, VIDEO}


# Geração


def test_endereco_sem_classificacao_deixa_o_codigo_incompleto():
    b = gerar_bloqueio(["desempenho"], ["www.youtube.com", "x.example", "fotos.vila.sp.gov.br"], "vila.sp.gov.br")
    assert b.pendentes == ("x.example",) and not b.completo
    assert "INCOMPLETO: falta classificar x.example" in b.html
    assert gerar_bloqueio([], ["cdn.x.example"], liberados=("x.example",)).completo


def test_configuracao_nao_fecha_o_script():
    assert "</script><b>" not in gerar_bloqueio([], [], liberados=("</script><b>",)).html


def test_banner_da_pagina_oferece_rejeitar():
    banner = detectar_banner(montar_pagina()[0]).banner
    assert banner.com_acao(Acao.RECUSAR) and banner.com_acao(Acao.ACEITAR)


# No navegador


@pytest.fixture(scope="module")
def navegador():
    sync_api = pytest.importorskip("playwright.sync_api")
    chrome = sorted(Path.home().glob(".cache/puppeteer/chrome/*/*/chrome.exe"))
    if not chrome:
        pytest.skip("Chrome do WEC não encontrado")
    with sync_api.sync_playwright() as p:
        n = p.chromium.launch(executable_path=str(chrome[-1]))
        yield n
        n.close()


@pytest.fixture
def abrir(navegador):
    """Abre uma página e anota cada endereço de fora que ela pede."""
    fechar = []

    def _abrir(html=None):
        servidor = criar_servidor(0, html or montar_pagina()[0])
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        contexto = navegador.new_context()
        fechar.extend([contexto.close, servidor.shutdown, servidor.server_close])
        pedidos = []

        def responder(rota):
            pedidos.append(rota.request.url)
            # Imita o Analytics, que grava um cookie no endereço do site.
            corpo = "document.cookie = '_ga=GA1.1.1; Path=/; Max-Age=9999';" if "/gtag/" in rota.request.url else ""
            rota.fulfill(body=corpo, content_type="text/html" if "/embed/" in rota.request.url else "text/javascript")

        contexto.route(re.compile("^https://"), responder)
        pagina = contexto.new_page()
        erros = []
        pagina.on("pageerror", lambda e: erros.append(str(e)))
        pagina.goto(f"http://127.0.0.1:{servidor.server_port}/")
        pagina.wait_for_timeout(400)
        return SimpleNamespace(
            pagina=pagina, pedidos=pedidos, erros=erros,
            cookies=lambda: {c["name"] for c in contexto.cookies()},
            clicar=lambda seletor: (pagina.click(seletor), pagina.wait_for_timeout(400)),
        )

    yield _abrir
    for f in fechar:
        f()


def test_antes_da_escolha_nada_opcional_e_pedido(abrir):
    s = abrir()
    assert s.pedidos == [CLIMA]  # não reconhecido: liberado
    assert s.cookies() == set()
    assert s.pagina.evaluate("bloqueioCookies.avisos.map((a) => a.host)") == ["clima.empresa-ficticia.example"]
    assert s.pagina.is_visible("text=só aparece com a sua permissão")
    assert s.erros == []


def test_rejeitar_mantem_bloqueado_mesmo_recarregando(abrir):
    s = abrir()
    s.clicar("#bc-rejeitar")
    s.pagina.reload()
    s.pagina.wait_for_timeout(400)
    assert not OPCIONAIS & set(s.pedidos)
    assert s.cookies() == {"consentimento_cookies"}


def test_aceitar_libera_tudo_uma_vez(abrir):
    s = abrir()
    s.clicar("#bc-aceitar")
    assert sorted(s.pedidos) == sorted([CLIMA, *OPCIONAIS])
    assert "_ga" in s.cookies()
    assert not s.pagina.is_visible("text=só aparece com a sua permissão")
    assert s.pagina.is_visible("iframe")
    assert s.erros == []


def test_escolha_guardada_vale_na_proxima_visita(abrir):
    s = abrir()
    s.clicar("#bc-aceitar")
    s.pedidos.clear()
    s.pagina.reload()
    s.pagina.wait_for_timeout(400)
    assert sorted(s.pedidos) == sorted([CLIMA, *OPCIONAIS])


def test_so_desempenho_nao_libera_video_nem_tag_manager(abrir):
    s = abrir()
    s.clicar("#bc-configurar")
    s.pagina.check("input[name=desempenho]")
    s.clicar("#bc-salvar")
    assert OPCIONAIS & set(s.pedidos) == {GA}


def test_mudar_de_ideia_para_tudo_e_apaga_o_cookie(abrir):
    s = abrir()
    s.clicar("#bc-aceitar")
    assert "_ga" in s.cookies()
    s.clicar("#bc-reabrir")
    s.pedidos.clear()
    s.clicar("#bc-rejeitar")
    assert not OPCIONAIS & set(s.pedidos)
    assert s.cookies() == {"consentimento_cookies"}


@pytest.mark.parametrize(
    "codigo",
    [
        "const s = document.createElement('script'); s.src = URL_; document.head.append(s);",
        "const s = document.createElement('script'); s.setAttribute('src', URL_); document.head.append(s);",
        "new Image().src = URL_;",
        "const i = document.createElement('iframe'); i.src = URL_; document.body.append(i);",
    ],
)
def test_recurso_criado_por_outro_script_tambem_e_segurado(abrir, codigo):
    s = abrir()
    s.pagina.evaluate("(URL_) => {" + codigo + "}", "https://connect.facebook.net/pt_BR/sdk.js")
    s.pagina.wait_for_timeout(300)
    assert s.pedidos == [CLIMA]


def test_endereco_escrito_direto_na_pagina_gera_aviso(abrir):
    """Sem trocar src, o arquivo do Analytics ainda é pedido, mas não roda nem grava cookie."""
    s = abrir(montar_pagina()[0].replace("data-cookies-src=", "src="))
    assert GA in s.pedidos  # limite conhecido: por isso o aviso
    assert s.cookies() == set()
    avisos = s.pagina.evaluate("bloqueioCookies.avisos.filter((a) => a.tipo === 'tarde-demais').map((a) => a.host)")
    assert avisos == ["www.googletagmanager.com", "www.youtube.com"]
