"""Testa os botões do aviso de cookies do site, com o mesmo robô da pesquisa.

Clica só em "Configurar" e em "Rejeitar" (decisão da Sabrina, 16/12/2026). Nunca em
"Aceitar". O que ele vê fica em um campo separado da auditoria, como sugestão: as
conclusões da auditoria não mudam. Se ele falhar, o resto da análise continua valendo.
"""

import json
import re
import sys
import threading
from pathlib import Path

from ..bloqueio import DADOS
from ..coletor import ColetaCancelada
from ..normalizador import FiltroEasyPrivacy
from ..regras import GUIA, SINAIS, Conclusao
from ..robo import MUDOU_DE_IDEIA, Ferramentas, categorias_da_base, examinar
from .navegador import SemNavegador, abrir_contextos

# id: (título, códigos que a auditoria já descreve, outras fontes do checklist)
ITENS = {
    "B5": ("Categorias descritas por finalidade", ("BO3",), ("Guia ANPD, p. 31: descrever usos e finalidades de forma simples",)),
    "B6": ("Escolha por finalidade", (), ("Guia ANPD, p. 31: consentimento por finalidade, quando couber",)),
    "B7": ("Categorias não necessárias já ligadas", ("R3", "EV4", "BO6"), ()),
    "B8": ("Acesso ao site sem aceitar tudo", (), (
        "Guia ANPD, p. 18-19: consentimento livre", "Guia ANPD, p. 34: evitar condicionar o consentimento ao aceite de tudo")),
    "B9": ("Mudar a escolha depois", (), ("Guia ANPD, p. 20 e 33: revogação simples e gratuita",)),
    "B10": ("Lista de opções longa demais", ("BO3",), ("Guia ANPD, p. 34: evitar lista que cansa quem usa",)),
    "C1": ("Cookies depois de rejeitar", ("BO6",), ("Guia ANPD, p. 18-19: consentimento livre",)),
    "C2": ("Rastreadores depois de rejeitar", ("B2",), ("Guia ANPD, p. 18-19: consentimento livre",)),
}
GUARDA_A_ESCOLHA = re.compile(r"cookie|consent|lgpd|gdpr|privac|escolha", re.I)  # nome de cookie
A_ENTRADA, A_CONFIGURACAO, RECUSADO, RECARREGADO = "1-antes", "2-configurar", "3-recusado", "4-recarregado"
MUDOU = MUDOU_DE_IDEIA


def testar_aviso(url: str, pasta: Path, cancelar: threading.Event) -> tuple[dict, dict[str, bytes]]:
    """O que o robô viu e as fotos da tela, pelo nome."""
    try:
        with abrir_contextos() as novo_contexto:
            registro = examinar(url, pasta, Ferramentas(
                novo_contexto, FiltroEasyPrivacy(), categorias_da_base(DADOS / "cookie-db-pt.json"),
                json.loads(SINAIS.read_text(encoding="utf-8")), cancelado=cancelar.is_set, guarda_a_escolha=GUARDA_A_ESCOLHA,
                testes_da_aplicacao=True))
    except ColetaCancelada:
        raise
    except SemNavegador as erro:
        return {"erro": str(erro)}, {}
    except Exception as erro:  # a análise da página já está pronta e vale sem esta parte
        print(f"O robô não terminou: {erro!r}", file=sys.stderr)
        return {"erro": "O teste dos botões não terminou."}, {}
    if "erro" in registro:
        return {"erro": registro["erro"]}, {}
    campos = ("cliques", "itens", "opcoes", "aviso", "botoes", "abriu_outra_pagina", "destaque", "mudar", "explicacoes_abertas",
              "pelo_painel", "painel")
    return {c: registro[c] for c in campos if c in registro}, {f.stem: f.read_bytes() for f in pasta.glob("*.png")}


def itens_do_robo(auditoria: dict) -> list[dict]:
    """No formato dos itens da auditoria, com a ressalva do checklist para site que só tem cookies necessários."""
    conclusoes = {i["id"]: i["conclusao"] for i in auditoria["itens"]}
    so_necessarios = all(conclusoes.get(a) == Conclusao.CONFORME for a in ("A1", "A2", "A3", "A4"))
    saida = []
    for item in (auditoria.get("robo") or {}).get("itens") or []:
        titulo, codigos, outras = ITENS[item["id"]]
        item = item | {"titulo": titulo, "base_legal": [*(GUIA[c] for c in codigos), *outras]}
        if so_necessarios and item["id"][0] == "B" and item["conclusao"] == Conclusao.NAO_CONFORME:
            item |= {"conclusao": Conclusao.ATENCAO,
                     "justificativa": item["justificativa"] + " Como só há cookies necessários, o banner é desnecessário ou impreciso."}
        saida.append(item)
    return saida
