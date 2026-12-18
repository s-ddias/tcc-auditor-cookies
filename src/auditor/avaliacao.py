"""Transforma a coleta de um site no resultado da auditoria."""

from pathlib import Path

from .banner import Deteccao, detectar_banner
from .coletor import versao_da_base
from .leitor import Coleta, aplicar_base, ler_inspecao
from .normalizador import Resultado, normalizar
from .regras import Item, avaliar_bloco_a
from .regras_banner import avaliar_bloco_b
from .saida import montar


def avaliar_inspecao(inspecao: Path, base: Path | None = None) -> tuple[Coleta, Resultado, list[Item], dict]:
    """O último item é o resultado completo. base: refaz as categorias, sem nova coleta."""
    coleta = ler_inspecao(inspecao)
    if base:
        coleta = aplicar_base(coleta, base)
    resultado = normalizar(coleta)
    itens = avaliar_bloco_a(coleta, resultado)
    deteccao = _procurar_banner(inspecao, coleta.paginas_com_falha)
    itens += avaliar_bloco_b(deteccao, itens, coleta.incompleta)
    dados = montar(coleta, resultado, itens, deteccao)
    if base:
        dados["versoes"]["base_de_cookies_reaplicada"] = versao_da_base(base)
    return coleta, resultado, itens, dados


def _procurar_banner(inspecao: Path, paginas_com_falha: int) -> Deteccao | None:
    pagina = inspecao.with_name("source.html")  # o WEC salva na mesma pasta
    if paginas_com_falha or not pagina.exists():
        return None
    return detectar_banner(pagina.read_text(encoding="utf-8", errors="replace"))
