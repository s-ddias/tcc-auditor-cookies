"""Correções feitas à mão, aplicadas só na hora de somar os números.

Os JSONs dos sites não mudam: a correção fica em um arquivo à parte, com motivo,
autor e data, para qualquer pessoa conferir o que foi alterado.

[
  {"site": "https://www.cidade.sp.gov.br/", "banner": {"encontrado": true, "forma": "só aceitar"},
   "itens": {"B1": "conforme"}, "motivo": "...", "por": "...", "quando": "2026-12-15"}
]
"""

import copy
import json
from pathlib import Path

from .agregador import ErroDeAgregacao, _dominio
from .regras import Conclusao
from .regras_banner import FORMAS, TITULOS


def ler_correcoes(caminho: Path) -> list[dict]:
    try:
        correcoes = json.loads(caminho.read_text(encoding="utf-8"))
    except ValueError as erro:
        raise ErroDeAgregacao(f"{caminho}: JSON inválido ({erro})") from erro
    if not isinstance(correcoes, list):
        raise ErroDeAgregacao(f"{caminho}: o arquivo precisa ser uma lista de correções")
    for n, c in enumerate(correcoes, 1):
        if problema := _problema(c):
            raise ErroDeAgregacao(f"{caminho}, correção {n}: {problema}")
    return correcoes


def aplicar_correcoes(resultados: list[dict], correcoes: list[dict]) -> list[dict]:
    """Devolve cópias corrigidas; os resultados recebidos ficam como estavam."""
    corrigidos = copy.deepcopy(resultados)
    por_site = {_dominio(r["site"]["url_inicial"]): r for r in corrigidos}
    vistos = set()
    for c in correcoes:
        dominio = _dominio(c["site"])
        if dominio not in por_site:
            raise ErroDeAgregacao(f"Correção para {dominio}, que não está nos resultados.")
        if dominio in vistos:
            raise ErroDeAgregacao(f"{dominio} tem mais de uma correção: junte em uma só.")
        vistos.add(dominio)
        r = por_site[dominio]
        if "banner" in c:
            r["banner"] = dict(c["banner"])
        for item in r["itens"]:
            if item["id"] in c["itens"]:
                item["conclusao"] = c["itens"][item["id"]]
                item["justificativa"] = f"Corrigido à mão: {c['motivo']}"
    return corrigidos


def _problema(c) -> str | None:
    if not isinstance(c, dict):
        return "precisa ser um objeto"
    faltando = [k for k in ("site", "itens", "motivo", "por", "quando") if not c.get(k)]
    if faltando:
        return f"falta preencher {', '.join(faltando)}"
    if not isinstance(c["itens"], dict):
        return "itens precisa ser um objeto, como {\"B1\": \"conforme\"}"
    if fora := set(c["itens"]) - set(TITULOS):
        return f"só os itens do banner podem ser corrigidos, não {', '.join(sorted(fora))}"
    if erradas := set(map(str, c["itens"].values())) - {str(x) for x in Conclusao}:
        return f"conclusão desconhecida: {', '.join(sorted(erradas))}"
    if "banner" not in c:
        return None
    b = c["banner"]
    if not isinstance(b, dict) or set(b) != {"encontrado", "forma"} or not isinstance(b["encontrado"], bool):
        return "banner precisa ter encontrado (true ou false) e forma"
    if b["encontrado"] and b["forma"] not in FORMAS:
        return f"forma desconhecida: {b['forma']}"
    # Sem isto, um banner novo herdaria as respostas de "sem banner".
    if b["encontrado"] and (sem_resposta := set(TITULOS) - set(c["itens"])):
        return f"com banner encontrado, responda também {', '.join(sorted(sem_resposta))}"
    return None
