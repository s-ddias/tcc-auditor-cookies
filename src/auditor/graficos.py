"""Gráficos de barras em SVG, para a página de resultados e para o texto do TCC.

Cores e fontes vão em cada elemento, sem folha de estilo: o Word ignora parte dela.
"""

from html import escape

from .regras import Conclusao

LARGURA = 720
ROTULO = 250  # coluna dos nomes, à esquerda
BARRA = 22
PASSO = 38
TEXTO, SUAVE, EIXO, AZUL = "#1f2933", "#52606d", "#c2c2c2", "#0b5c8a"

# conclusão: (nome, cor, cor do número dentro da barra)
CONCLUSOES = {
    Conclusao.NAO_CONFORME: ("Não conforme", "#dc3c3d", "#ffffff"),
    Conclusao.ATENCAO: ("Atenção", "#fbb315", "#0b0b0b"),
    Conclusao.CONFORME: ("Conforme", "#0aac23", "#0b0b0b"),
    Conclusao.NAO_VERIFICADO: ("Não verificado", "#d9dee4", "#0b0b0b"),
}


def porcentagem(n: int, total: int) -> str:
    return f"{n} de {total} ({n / total:.0%})" if total else "sem dados"


def barras(titulo: str, linhas: dict[str, int], total: int) -> str:
    """Uma barra por linha. O comprimento é a parte do total."""
    area = LARGURA - ROTULO - 130  # sobra lugar para "47 de 47 (100%)"
    partes = []
    for n, (nome, valor) in enumerate(linhas.items()):
        y = n * PASSO + 8
        partes.append(_rotulo(nome, y))
        largura = area * valor / total if total else 0
        if largura:
            partes.append(_retangulo(ROTULO, y, largura, AZUL))
        partes.append(_texto(ROTULO + largura + 8, y + 16, porcentagem(valor, total)))
    altura = len(linhas) * PASSO + 8
    partes.append(_eixo(altura))
    return _svg(titulo, altura, partes)


def barras_empilhadas(titulo: str, linhas: dict[str, dict[str, int]], total: int) -> str:
    """Uma barra por item do checklist, dividida pelas conclusões, com o número de sites."""
    area = LARGURA - ROTULO - 10
    partes, x = [], ROTULO
    for nome, cor, _ in CONCLUSOES.values():
        partes.append(f'<rect x="{x}" y="6" width="12" height="12" rx="2" fill="{cor}"/>')
        partes.append(_texto(x + 17, 17, nome, SUAVE, 13))
        x += 17 + len(nome) * 7 + 14
    for n, (nome, contagem) in enumerate(linhas.items()):
        y, x = n * PASSO + 34, ROTULO
        partes.append(_rotulo(nome, y))
        for conclusao, (_, cor, cor_do_numero) in CONCLUSOES.items():
            valor = contagem[conclusao]
            if not valor:
                continue
            largura = area * valor / total
            partes.append(_retangulo(x, y, max(largura - 2, 1), cor))  # 2 px separam as partes
            partes.append(_texto(x + (largura - 2) / 2, y + 16, str(valor), cor_do_numero, ancora="middle"))
            x += largura
    altura = len(linhas) * PASSO + 34
    partes.append(_eixo(altura, 28))
    return _svg(titulo, altura, partes)


def _svg(titulo: str, altura: float, partes: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {LARGURA} {altura}" width="{LARGURA}" '
        f'height="{altura}" role="img" font-family="Arial, sans-serif">'
        f'<title>{escape(titulo)}</title><rect width="100%" height="100%" fill="#ffffff"/>{"".join(partes)}</svg>\n'
    )


def _rotulo(nome: str, y: float) -> str:
    linhas = _quebrar(nome)
    topo = y + 16 - (len(linhas) - 1) * 7
    return "".join(_texto(ROTULO - 10, topo + i * 14, t, tamanho=13, ancora="end") for i, t in enumerate(linhas))


def _quebrar(nome: str, limite: int = 36) -> list[str]:
    linhas = [""]
    for palavra in nome.split():
        if linhas[-1] and len(linhas[-1]) + len(palavra) >= limite:
            linhas.append("")
        linhas[-1] = f"{linhas[-1]} {palavra}".strip()
    return linhas


def _retangulo(x: float, y: float, largura: float, cor: str) -> str:
    return f'<rect x="{x:.1f}" y="{y}" width="{largura:.1f}" height="{BARRA}" rx="3" fill="{cor}"/>'


def _texto(x: float, y: float, texto: str, cor: str = TEXTO, tamanho: int = 14, ancora: str = "start") -> str:
    return (
        f'<text x="{x:.1f}" y="{y}" font-size="{tamanho}" fill="{cor}" text-anchor="{ancora}">{escape(texto)}</text>'
    )


def _eixo(altura: float, topo: float = 2) -> str:
    return f'<line x1="{ROTULO - 2}" y1="{topo}" x2="{ROTULO - 2}" y2="{altura}" stroke="{EIXO}"/>'
