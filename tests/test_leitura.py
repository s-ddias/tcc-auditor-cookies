import json
import re

from auditor.leitura import QUESITOS, limpar, montar_pagina


def test_limpar_tira_codigo_e_mantem_o_texto_escondido():
    html = limpar(
        '<body><script>x()</script><h2 onclick="x()">Prazo</h2><div style="display:none"><p>Guardamos 1 &lt; 2</p></div>'
        '<img src=x onerror="x()"><a href="javascript:x()">mau</a><a href="/p">bom</a></body>',
        "https://c.sp.gov.br/a/",
    )
    assert "<h2>Prazo</h2>" in html and "<p>Guardamos 1 &lt; 2</p>" in html
    assert 'href="https://c.sp.gov.br/p"' in html
    assert not re.search(r"script|onclick|onerror|<img", html)


def test_menu_fica_recolhido_sem_perder_links():
    links = "".join(f'<li><a href="/{n}">Secretaria {n}</a></li>' for n in range(8))
    html = limpar(f"<body><ul>{links}</ul><p>Texto da política</p></body>", "https://c.sp.gov.br/")
    assert html.count("<details") == 1 and "Secretaria 7" in html
    assert html.endswith("<p>Texto da política</p>")


def test_texto_do_site_nao_encerra_o_script_da_pagina():
    pagina = montar_pagina([{"nome": "</script><script>alert(1)</script>"}], 1)
    assert pagina.count("</script>") == 1
    assert "/*DADOS*/null" not in pagina


def test_quesitos_cobrem_o_checklist_sem_repetir():
    ids = [q["id"] for p in json.loads(QUESITOS.read_text(encoding="utf-8"))["partes"] for q in p["quesitos"]]
    esperado = {f"B{n}" for n in range(12)} | {f"D{n}" for n in range(1, 10)} | {"C1", "C2", "E1"}
    assert len(ids) == len(set(ids)) and set(ids) == esperado
