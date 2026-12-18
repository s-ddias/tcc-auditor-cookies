"""O navegador que a visita usa para clicar e para ler as políticas: o mesmo Chrome do coletor."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ..politicas import navegador_comum
from ..robo import localizar_chrome


class SemNavegador(Exception):
    """Falta um programa. A mensagem é para a pessoa."""


@contextmanager
def abrir_contextos() -> Iterator[Callable]:
    """Devolve a função que abre uma janela sem cookies, como a de uma pessoa nova."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as erro:
        raise SemNavegador(
            "Falta instalar o programa que clica nos botões (Playwright). As instruções estão no README do projeto.") from erro
    chrome = localizar_chrome()
    if chrome is None:
        raise SemNavegador("Não achei o Chrome que vem com o programa de visita.")
    with sync_playwright() as pw:
        navegador, agente = navegador_comum(pw, chrome)
        try:
            yield lambda: navegador.new_context(user_agent=agente, locale="pt-BR", viewport={"width": 1280, "height": 900})
        finally:
            navegador.close()
