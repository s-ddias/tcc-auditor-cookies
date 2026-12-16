import pytest

from auditor.coletor import Site
from auditor.sorteio import sortear

SITES = [Site(str(n), f"Cidade {n}", f"https://c{n}.sp.gov.br/", n == 5) for n in range(20)]


def test_mesma_semente_mesmo_resultado_em_qualquer_ordem_do_arquivo():
    assert sortear(SITES, 1) == sortear(SITES[::-1], 1)
    assert sortear(SITES, 1) != sortear(SITES, 2)


def test_excluidos_nao_entram_e_tirar_um_site_mantem_a_ordem_dos_outros():
    fila = sortear(SITES, 1)
    assert len(fila) == 19 and not any(s.excluido for s in fila)
    sem_o_primeiro = sortear(SITES, 1, {fila[0].municipio})
    assert sem_o_primeiro == fila[1:]


def test_nome_errado_e_erro():
    with pytest.raises(ValueError, match="Atlântida"):
        sortear(SITES, 1, {"Atlântida"})
