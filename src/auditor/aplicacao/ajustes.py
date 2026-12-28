"""O que a aplicação vê além das regras da pesquisa, em dois itens que a auditoria já responde: B3 e B11.

A auditoria guardada não muda. Sai uma cópia do item, marcada como sugestão, para a lista de
quesitos e os pontos de atenção. A pesquisa terminou com as regras de antes.
"""

import re

from ..banner import _procurar, detectar_banner
from ..regras import Conclusao
from ..robo import avaliar_destaque

CONSENTE = (
    r"[^.!?]{0,120}\b((concorda|aceita|autoriza)(ndo|ra)?|consente|consentindo|consentira|assum\w+ (que )?concorda\w*|de acordo"
    r"|(implica|significa|representa|equivale)\b.{0,30}\b(aceitacao|concordancia|consentimento))\b")
# Mais formas de dizer que continuar no site é um "sim": "Ao utilizá-los, você concorda", "ou continuar navegando, você aceita".
CONSENTIMENTO_TACITO = re.compile(
    r"\b((ao|se) (voce )?(continuar|prosseguir|seguir|navegar|permanecer|utilizar|usar|acessar)(-(o|a|os|as|lo|la|los|las))?"
    r"|(ao|se) (voce )?(utiliza|usa|aceita)-(lo|la|los|las)"
    r"|continuando|permanecendo|uso continuado|navegacao continuada"
    r"|ou (continuar|seguir|prosseguir) (navegando|a navegar|a navegacao|no site|no portal|nesta pagina))\b" + CONSENTE)


def tacito_no_aviso(html: str) -> str:
    """O trecho do aviso que trata continuar no site como um "sim", ou vazio."""
    banner = detectar_banner(html).banner
    return (_procurar(CONSENTIMENTO_TACITO, banner.texto) or "") if banner else ""


def itens_da_auditoria(auditoria: dict) -> list[dict]:
    return [_ajustar(auditoria, item) for item in auditoria["itens"]]


def _ajustar(auditoria: dict, item: dict) -> dict:
    if item["id"] == "B3" and (medido := avaliar_destaque((auditoria.get("robo") or {}).get("destaque") or {})):
        # A tela vale mais que o código: em um site da pesquisa, botões iguais na tela tinham estilos diferentes no código.
        return item | {k: medido[k] for k in ("conclusao", "justificativa", "evidencias")} | {
            "sugestao": True, "acontece": medido["justificativa"].split(" Pela sua regra")[0]}
    if item["id"] == "B11" and item["conclusao"] == Conclusao.CONFORME and (trecho := auditoria.get("consentimento_tacito")):
        conclusoes = {i["id"]: i["conclusao"] for i in auditoria["itens"]}
        so_necessarios = all(conclusoes.get(a) == Conclusao.CONFORME for a in ("A1", "A2", "A3", "A4"))
        return item | {
            "conclusao": Conclusao.ATENCAO if so_necessarios else Conclusao.NAO_CONFORME,
            "justificativa": "O texto do banner trata continuar no site como um “sim”.", "evidencias": [f"trecho: {trecho}"],
            "sugestao": True}
    return item
