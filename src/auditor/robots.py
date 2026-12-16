"""Confere se o robots.txt permite a visita, pelo grupo "User-agent: *".

Segue a RFC 9309: vale a regra mais específica (a mais longa) e, no empate,
a que permite. O urllib.robotparser do Python usa a primeira regra que combina
e não entende curingas, por isso não serve aqui.
"""

import http.client
import re
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

TEMPO_LIMITE = 30
TAMANHO_MAXIMO = 512 * 1024


@dataclass(frozen=True)
class Robots:
    permitido: bool | None  # None = não deu para conferir
    detalhe: str


def conferir_robots(url: str) -> Robots:
    partes = urlsplit(url)
    endereco = f"{partes.scheme}://{partes.netloc}/robots.txt"
    caminho = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
    observacao = ""
    try:
        try:
            texto = _baixar(endereco)
        except urllib.error.URLError as erro:
            if not isinstance(erro.reason, ssl.SSLCertVerificationError):
                raise
            # Há sites com a cadeia de certificado incompleta, que o navegador
            # abre normalmente. Só lemos um texto público e nada é enviado.
            texto = _baixar(endereco, verificar_certificado=False)
            observacao = " (certificado do site não verificado)"
    except urllib.error.HTTPError as erro:
        if 400 <= erro.code < 500:
            return Robots(True, f"sem arquivo (HTTP {erro.code})")
        return Robots(None, f"erro ao ler o robots.txt (HTTP {erro.code})")
    except (OSError, ValueError, http.client.HTTPException) as erro:
        return Robots(None, f"erro ao ler o robots.txt ({erro})")

    if permite(texto, caminho):
        return Robots(True, "permitido" + observacao)
    return Robots(False, "bloqueado para User-agent: *" + observacao)


def permite(texto: str, caminho: str) -> bool:
    melhor = (-1, True)  # (tamanho da regra, permite?); sem regra, é permitido
    for permitido, regra in _regras_gerais(texto):
        if _combina(regra, caminho):
            melhor = max(melhor, (len(regra), permitido))
    return melhor[1]


def _regras_gerais(texto: str) -> list[tuple[bool, str]]:
    """Regras de todos os grupos que valem para "*"."""
    regras = []
    agentes: list[str] = []
    lendo_agentes = False
    for linha in texto.lstrip("﻿").splitlines():
        campo, separador, valor = linha.split("#")[0].partition(":")
        if not separador:
            continue
        campo, valor = campo.strip().lower(), valor.strip()
        if campo == "user-agent":
            if not lendo_agentes:
                agentes = []
            agentes.append(valor)
            lendo_agentes = True
        elif campo in ("allow", "disallow"):
            lendo_agentes = False
            if "*" in agentes and valor:  # "Disallow:" vazio não proíbe nada
                regras.append((campo == "allow", valor))
    return regras


def _combina(regra: str, caminho: str) -> bool:
    fim = regra.endswith("$")
    partes = regra.removesuffix("$").split("*")
    padrao = ".*".join(map(re.escape, partes)) + ("$" if fim else "")
    return re.match(padrao, caminho) is not None


def _baixar(endereco: str, verificar_certificado: bool = True) -> str:
    contexto = ssl.create_default_context()
    # O Python recusa cifras antigas que os navegadores ainda aceitam. Sem isto, um
    # site que abre normalmente ficaria fora da amostra. O certificado segue conferido.
    contexto.set_ciphers("DEFAULT")
    if not verificar_certificado:
        contexto.check_hostname = False
        contexto.verify_mode = ssl.CERT_NONE
    pedido = urllib.request.Request(endereco, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE, context=contexto) as resposta:
        return resposta.read(TAMANHO_MAXIMO).decode("utf-8", errors="replace")
