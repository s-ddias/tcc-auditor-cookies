"""Gera o código que segura os recursos opcionais até a pessoa escolher.

Trabalha junto com o banner de rascunho.py, que guarda a escolha. O que a lista
não reconhece é liberado, com aviso para a prefeitura, e deixa o código marcado
como incompleto (decisão de 16/12/2026).
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .rascunho import COOKIE_DO_BANNER, VAZIO, Preenchimento, gerar_banner

DADOS = Path(__file__).parents[2] / "dados"
INICIO, FIM = "<!-- INÍCIO DO BANNER.", "<!-- FIM DO BANNER -->"
CAMPOS_DO_CODIGO = ("nome", "dominios", "caminho", "id", "categoria", "cookies")


@dataclass(frozen=True)
class Bloqueio:
    html: str
    pendentes: tuple[str, ...]  # endereços que ninguém classificou

    @property
    def completo(self) -> bool:
        return not self.pendentes


@cache
def servicos() -> list[dict]:
    return json.loads((DADOS / "servicos-bloqueio.json").read_text(encoding="utf-8"))["servicos"]


def gerar_bloqueio(
    categorias: list[str],
    terceiros: list[str],
    dominio: str = "",
    liberados: tuple[str, ...] = (),
    adicionais: tuple[dict, ...] = (),
    versao: str = "",
) -> Bloqueio:
    """Trecho para o começo do <head>.

    terceiros: endereços vistos na auditoria. liberados: os classificados como
    necessários, "host" ou "host/caminho". adicionais: os classificados como
    opcionais, no formato de servicos-bloqueio.json. versao: a mesma do banner;
    uma escolha feita para outra versão não vale.
    """
    # O código só recebe o que usa: as frases e os trechos são da aplicação.
    lista = [{c: s[c] for c in CAMPOS_DO_CODIGO if c in s} for s in (*servicos(), *adicionais)]
    conhecidos = [d for s in lista for d in s["dominios"]] + [e.split("/")[0] for e in liberados] + ([dominio] if dominio else [])
    pendentes = tuple(sorted({h for h in terceiros if not any(_pertence(h, d) for d in conhecidos)}))
    config = {
        "cookie": COOKIE_DO_BANNER, "versao": versao, "categorias": categorias, "dominio": dominio,
        "liberados": list(liberados), "servicos": lista,
    }
    situacao = (
        f"INCOMPLETO: falta classificar {', '.join(pendentes)}. Até lá, esses endereços carregam sem escolha."
        if pendentes else "Todos os endereços vistos na auditoria estão classificados."
    )
    # "<" escapado: um texto da configuração não pode fechar a tag script.
    texto_config = json.dumps(config, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    codigo = (DADOS / "bloqueio.js").read_text(encoding="utf-8").replace("@@CONFIG@@", texto_config)
    return Bloqueio(
        f"<!-- INÍCIO DO BLOQUEIO. {situacao.replace('--', '')} -->\n<script>\n{codigo}</script>\n<!-- FIM DO BLOQUEIO -->",
        pendentes,
    )


def trecho_do_banner(dados: dict, preenchimento: Preenchimento = VAZIO) -> str:
    """Só a parte do rascunho que vai para o site."""
    pagina = gerar_banner(dados, preenchimento)
    return pagina[pagina.index(INICIO) : pagina.index(FIM) + len(FIM)]


def _pertence(host: str, dominio: str) -> bool:
    return host == dominio or host.endswith("." + dominio)
