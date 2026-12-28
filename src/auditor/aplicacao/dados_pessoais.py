"""Aponta se o que cada cookie guarda pode ser dado pessoal.

A coleta (WEC) não responde isso: só registra nome, valor e validade. Esta é uma
estimativa pelo tipo do conteúdo, para uma pessoa confirmar. Um código sem nome
também pode ser dado pessoal, se permitir reconhecer alguém, ainda que de forma
indireta (LGPD, art. 5º, I; Guia de Cookies da ANPD, p. 8-9).
"""

import re

from ..normalizador import Situacao
from ..rascunho import Preenchimento, chave_do_cookie, descrever, descrever_item, empresa_do_endereco, quem_gravou
from ..regras import PUBLICIDADE

SIM, PROVAVEL, DEPENDE, POUCO, SEM_PISTA = "sim", "provavel", "depende", "pouco", "sem_pista"
MOTIVOS = {
    SIM: "O conteúdo aponta direto para uma pessoa.",
    PROVAVEL: "Ajuda a reconhecer a pessoa ou o aparelho dela, mesmo sem o nome.",
    DEPENDE: "É um código que dura só a visita. Vira dado pessoal se o sistema ligar esse código a alguém.",
    POUCO: "Sozinho, não aponta para ninguém.",
    SEM_PISTA: "Não deu para saber o que ele guarda.",
}
PISTAS = (
    (SIM, re.compile(r"identificam a pessoa|\be-mail\b|\bCPF\b|informações: .*\bnome\b|telefone", re.I)),
    (PROVAVEL, re.compile(r"localização|endereço IP|páginas visitadas|páginas que a pessoa", re.I)),
    (DEPENDE, re.compile(r"código|número (?:aleatório|único)|visitante", re.I)),
    (POUCO, re.compile(
        r"sim ou não|preferência|data|\bum número\.|marca de que|nome de uma config|partes da página|resposta dada|vazio|sinal|"
        r"contador|palavra|idioma|endereço de página|tipos que", re.I)),
)


def avaliar(guarda: str, dura_so_a_visita: bool, publicidade: bool = False) -> str:
    """Código de publicidade é provável mesmo durando só a visita: o Guia diz que esses cookies permitem
    identificar a pessoa e montar perfis (questão 58, decidida em 28/12/2026)."""
    dentro = guarda.split("Enviado a")[0]  # o que vai junto com o cookie é outro assunto
    grau = next((grau for grau, pista in PISTAS if pista.search(dentro)), SEM_PISTA)
    return PROVAVEL if grau == DEPENDE and (publicidade or not dura_so_a_visita) else grau


def avaliar_conteudos(dados: dict, p: Preenchimento) -> list[dict]:
    """Um item por cookie ou informação guardada. Vale primeiro o que a pessoa respondeu.

    "campo" é o id do campo "O que guarda", para a tela mostrar a estimativa junto dele.
    """
    linhas = []
    for c in dados["cookies"]:
        if c["situacao"] != Situacao.GRAVADO:
            continue
        dono = "Este site" if c["origem_propria"] else empresa_do_endereco(c["origem"] or f"https://{c['dominio']}/")
        campo = f"{chave_do_cookie(c)}.dados"
        guarda = p.resposta(campo, descrever(c, dados).get("dados") or "")
        linhas.append(_linha(campo, c["nome"], dono, guarda, c["sessao"], c["categoria"] == PUBLICIDADE))
    for i in dados["local_storage"]:
        quem = quem_gravou(i)
        campo = f"armazenamento:{i['chave']}.dados"
        guarda = p.resposta(campo, descrever_item(i, dados).get("dados") or "")
        linhas.append(_linha(campo, i["chave"], None if quem.startswith("[") else quem, guarda, False))
    ordem = (SIM, PROVAVEL, DEPENDE, SEM_PISTA, POUCO)
    return sorted(linhas, key=lambda x: ordem.index(x["grau"]))


def _linha(campo: str, nome: str, dono: str | None, guarda: str, dura_so_a_visita: bool, publicidade: bool = False) -> dict:
    grau = avaliar(guarda, dura_so_a_visita, publicidade)
    return {"campo": campo, "nome": nome, "dono": dono or "Não identificado", "guarda": guarda, "grau": grau, "motivo": MOTIVOS[grau]}
