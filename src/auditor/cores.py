"""As cores dos botões do banner: quais valem, que letra vai em cima e o que avisar.

A pessoa escolhe, para combinar com o site. A ferramenta recomenda a mesma cor em "Aceitar" e
"Rejeitar" (questão 64) e garante que a letra dos dois se leia.
"""

import re
from collections.abc import Mapping

PADRAO = "#0b5c8a"
BOTOES = ("aceitar", "rejeitar", "contorno")  # contorno: "Configurar", links e "Preferências de cookies"
FUNDO = "#ffffff"  # o banner é sempre branco
MINIMO_DA_LETRA, MINIMO_DO_BOTAO = 4.5, 3  # WCAG 2.2, critérios 1.4.3 e 1.4.11
DIFERENTES = 30  # a mesma distância que o robô usa para julgar os botões do site (B3)


def validas(valor: object) -> dict[str, str]:
    """Só #rrggbb passa: a cor entra no CSS do site e não pode levar mais nada junto."""
    if not isinstance(valor, dict):
        return {}
    return {b: v.lower() for b in BOTOES if isinstance(v := valor.get(b), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)}


def completar(cores: Mapping[str, str]) -> dict[str, str]:
    """Sem cor própria, "Rejeitar" segue "Aceitar"."""
    aceitar = cores.get("aceitar", PADRAO)
    return {"aceitar": aceitar, "rejeitar": cores.get("rejeitar", aceitar), "contorno": cores.get("contorno", PADRAO)}


def _canais(cor: str) -> list[int]:
    return [int(cor[i:i + 2], 16) for i in (1, 3, 5)]


def contraste(a: str, b: str) -> float:
    def luz(cor: str) -> float:
        canais = [x / 255 for x in _canais(cor)]
        return sum(p * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for p, x in zip((0.2126, 0.7152, 0.0722), canais))
    claro, escuro = sorted((luz(a), luz(b)), reverse=True)
    return (claro + 0.05) / (escuro + 0.05)


def letra(fundo: str) -> str:
    """Branca, se der para ler; senão, preta. Uma das duas sempre passa de 4,5:1."""
    return "#fff" if contraste(fundo, FUNDO) >= MINIMO_DA_LETRA else "#000"


def diferentes(a: str, b: str) -> bool:
    return sum((x - y) ** 2 for x, y in zip(_canais(a), _canais(b))) ** 0.5 > DIFERENTES


def avisos(cores: Mapping[str, str]) -> list[str]:
    c = completar(cores)
    aceitar, rejeitar = (contraste(c[b], FUNDO) for b in ("aceitar", "rejeitar"))
    textos = []
    if diferentes(c["aceitar"], c["rejeitar"]):
        textos.append("“Aceitar” e “Rejeitar” estão com cores diferentes. Pode, mas recomendamos a mesma cor: assim nenhuma "
                      "opção parece mais importante. Em uma auditoria, cores diferentes saem “Analisar”.")
    if c["aceitar"] == c["rejeitar"] and aceitar < MINIMO_DO_BOTAO:
        textos.append("Os botões quase somem no fundo branco. Escolha uma cor mais escura.")
    elif rejeitar < MINIMO_DO_BOTAO:
        textos.append("O “Rejeitar” quase some no fundo branco. Escolha uma cor mais escura.")
    elif aceitar < MINIMO_DO_BOTAO:
        textos.append("O “Aceitar” quase some no fundo branco. Escolha uma cor mais escura.")
    if contraste(c["contorno"], FUNDO) < MINIMO_DA_LETRA:
        textos.append("“Configurar” e os links estão difíceis de ler no fundo branco. Escolha uma cor mais escura.")
    return textos
