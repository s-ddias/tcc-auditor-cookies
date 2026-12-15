import json
from pathlib import Path

from auditor.leitor import aplicar_base, ler_inspecao

DADOS = Path(__file__).parent / "dados"


def test_reaplicar_base_usa_a_primeira_entrada_que_combina(tmp_path):
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"database": [
        {"name": "_ga", "domain": "*", "category": "primeira"},
        {"name": "_ga*", "domain": "*", "category": "segunda"},
        {"name": "YSC", "domain": "outro.com", "category": "errada"},
    ]}), encoding="utf-8")
    coleta = aplicar_base(ler_inspecao(DADOS / "site-com-rastreadores.json"), base)
    categorias = {c.nome: c.categoria for c in coleta.cookies}
    assert categorias["_ga"] == "primeira"
    assert categorias["YSC"] is None  # domínio diferente: some a categoria antiga
    assert "segunda" in categorias.values()
    assert coleta.usou_base_de_cookies
