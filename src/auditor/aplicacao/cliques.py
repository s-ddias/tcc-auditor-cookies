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
from ..politicas import _simples
from ..regras import GUIA, SINAIS, Conclusao
from ..robo import MUDOU_DE_IDEIA, Ferramentas, avaliar_opcoes, categorias_da_base, examinar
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
# A explicação diz que o site precisa da categoria: "Necessários para o funcionamento do site".
O_SITE_PRECISA = re.compile(
    r"(?<!nao )(?<!nao sao )(?<!nao e )\b(estritamente |absolutamente )?(necessari|essencia|indispensave)\w* (para|ao|a)\b"
    r"[^.!?]{0,60}\b(site|portal|pagina|funcionamento|funcionar|navegacao)\b")
# Nome que costuma depender de escolha. Aqui a explicação do site não basta.
DEPENDE_DE_ESCOLHA = re.compile(
    r"analit|analis|estatistic|desempenho|marketing|publici|anuncio|propaganda|personaliza|rastrea|terceir|redes? socia")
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


def _necessaria_pela_explicacao(opcao: dict) -> bool:
    """Categoria com outro nome, como "Funcionais", que o site trava ligada e explica como necessária.

    As três condições juntas: só a trava, ou só a palavra "necessário", deixaria passar categoria opcional.
    """
    return bool(opcao["travada"] and not DEPENDE_DE_ESCOLHA.search(_simples(opcao["nome"]))
                and O_SITE_PRECISA.search(_simples(opcao["texto"])))


def _reler_b7(item: dict, opcoes: list[dict]) -> dict:
    """A regra da pesquisa lê só o nome da categoria. A aplicação lê também a explicação."""
    if item["id"] != "B7" or item["conclusao"] != Conclusao.NAO_CONFORME:
        return item
    necessarias = [o["nome"] for o in opcoes if _necessaria_pela_explicacao(o)]
    if not necessarias:
        return item
    novo = next(i for i in avaliar_opcoes([o for o in opcoes if o["nome"] not in necessarias]) if i["id"] == "B7")
    if novo["conclusao"] == Conclusao.NAO_CONFORME:  # as outras ligadas continuam apontadas
        return novo
    return novo | {"evidencias": [*(f"{n}: o site explica que é necessária" for n in necessarias), *novo["evidencias"]]}


def itens_do_robo(auditoria: dict) -> list[dict]:
    """No formato dos itens da auditoria, com a ressalva do checklist para site que só tem cookies necessários."""
    conclusoes = {i["id"]: i["conclusao"] for i in auditoria["itens"]}
    so_necessarios = all(conclusoes.get(a) == Conclusao.CONFORME for a in ("A1", "A2", "A3", "A4"))
    saida = []
    robo = auditoria.get("robo") or {}
    for item in robo.get("itens") or []:
        item = _reler_b7(item, robo.get("opcoes") or [])
        titulo, codigos, outras = ITENS[item["id"]]
        item = item | {"titulo": titulo, "base_legal": [*(GUIA[c] for c in codigos), *outras]}
        if so_necessarios and item["id"][0] == "B" and item["conclusao"] == Conclusao.NAO_CONFORME:
            item |= {"conclusao": Conclusao.ATENCAO,
                     "justificativa": item["justificativa"] + " Como só há cookies necessários, o banner é desnecessário ou impreciso."}
        saida.append(item)
    return saida
