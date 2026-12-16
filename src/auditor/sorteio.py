"""Sorteia os sites da conferência manual, de um jeito que outra pessoa pode repetir.

python -m auditor.sorteio amostra.csv --semente 20261215 --fora "Cidade A" --fora "Cidade B" --saida sorteio.json

Todos os sites entram numa fila embaralhada; valem os primeiros com coleta válida.
Os seguintes são os reservas, na ordem. Assim, um site que falhe depois é trocado
sem novo sorteio.
"""

import argparse
import json
import random
import sys
from pathlib import Path

from .coletor import Site, ler_amostra

QUANTIDADE = 10


def sortear(sites: list[Site], semente: int, fora: set[str] = frozenset()) -> list[Site]:
    """Fila completa, sem os excluídos da amostra e sem os municípios em "fora"."""
    desconhecidos = fora - {s.municipio for s in sites}
    if desconhecidos:
        raise ValueError(f"Fora da amostra: {', '.join(sorted(desconhecidos))}")
    # A ordem de partida não pode depender da ordem das linhas do arquivo.
    fila = sorted((s for s in sites if not s.excluido), key=lambda s: s.cod_ibge)
    random.Random(semente).shuffle(fila)
    return [s for s in fila if s.municipio not in fora]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="auditor.sorteio")
    p.add_argument("amostra", type=Path)
    p.add_argument("--semente", type=int, required=True, help="número que define a ordem; anote no método")
    p.add_argument("--fora", action="append", default=[], help="município sem coleta válida (pode repetir)")
    p.add_argument("--quantidade", type=int, default=QUANTIDADE)
    p.add_argument("--saida", type=Path, required=True)
    args = p.parse_args()

    fila = sortear(ler_amostra(args.amostra), args.semente, set(args.fora))
    nomes = [s.municipio for s in fila]
    dados = {
        "semente": args.semente,
        "fora": sorted(args.fora),
        "sorteados": nomes[: args.quantidade],
        "reservas": nomes[args.quantidade :],
    }
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Sorteados:", ", ".join(dados["sorteados"]))
    print("Primeiros reservas:", ", ".join(dados["reservas"][:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
