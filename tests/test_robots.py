import pytest

from auditor.robots import permite


@pytest.mark.parametrize(
    ("texto", "caminho", "esperado"),
    [
        ("", "/", True),
        ("<html><body>Página não encontrada</body></html>", "/", True),
        ("User-agent: *\nDisallow: /", "/", False),
        ("User-agent: *\nDisallow:", "/", True),
        ("User-agent: *\nDisallow: /admin/", "/", True),
        ("User-agent: *\nDisallow: /admin/", "/admin/x", False),
        # Libera só buscadores
        ("User-agent: Googlebot\nAllow: /\n\nUser-agent: *\nDisallow: /", "/", False),
        ("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /", "/", False),
        # Regra só para outro robô
        ("User-agent: GPTBot\nDisallow: /", "/", True),
        ("User-agent: GPTBot\nUser-agent: *\nDisallow: /", "/", False),
        # A regra mais longa vale, em qualquer ordem
        ("User-agent: *\nDisallow: /\nAllow: /portal/", "/portal/", True),
        ("User-agent: *\nAllow: /portal/\nDisallow: /", "/", False),
        ("User-agent: *\nDisallow: /\nAllow: /", "/", True),
        # Curingas
        ("User-agent: *\nDisallow: /\nAllow: /$", "/", True),
        ("User-agent: *\nDisallow: /\nAllow: /$", "/x", False),
        ("User-agent: *\nDisallow: /*.pdf$", "/a/b.pdf", False),
        # Formato irregular
        ("﻿USER-AGENT : *   # todos\r\nDISALLOW : /  # nada", "/", False),
        ("User-agent: *\n\nSitemap: https://x/s.xml\nDisallow: /", "/", False),
    ],
)
def test_permite(texto, caminho, esperado):
    assert permite(texto, caminho) == esperado
