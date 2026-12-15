"""Aplica as regras técnicas 1 a 3 do projeto aos dados lidos do WEC.

1. Próprio x terceiro: pelo domínio registrável (Public Suffix List).
2. Tentativas rejeitadas: cookie em sufixo público que o navegador recusou.
3. Rastreador: URL de origem do cookie (ou, na falta, domínio) na EasyPrivacy.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

import adblock
from publicsuffixlist import PublicSuffixList

from .leitor import Coleta, CookieBruto

EASYPRIVACY = Path(__file__).parents[2] / "dados" / "easyprivacy.txt"
LISTA_ACEITA = "easyprivacy.txt"  # a Fanboy fica de fora: dá falsos positivos

# Muitas regras da EasyPrivacy só valem para um tipo de requisição. O WEC não
# informa o tipo quando o cookie vem de uma resposta HTTP; nesse caso, testamos todos.
TIPOS_DE_REQUISICAO = ("script", "image", "xmlhttprequest", "subdocument", "other")

_psl = PublicSuffixList()


class Situacao(StrEnum):
    GRAVADO = "gravado"
    # Domínio é sufixo público (ex.: sp.gov.br): o navegador recusou.
    REJEITADO = "rejeitado"
    # Um script tentou criar, mas o cookie não estava no navegador no fim da
    # coleta (ex.: cookie de teste criado e apagado em seguida).
    TEMPORARIO = "temporario"


@dataclass(frozen=True)
class Cookie:
    nome: str
    dominio: str
    situacao: Situacao
    dominio_proprio: bool
    origem: str | None
    origem_propria: bool | None  # None = origem desconhecida
    rastreador: bool
    categoria: str | None
    sessao: bool
    validade_dias: float | None


@dataclass(frozen=True)
class Rastreador:
    """Requisição que o WEC encontrou na EasyPrivacy."""

    url: str
    dominio: str
    proprio: bool


@dataclass(frozen=True)
class ItemArmazenado:
    """Chave gravada no localStorage."""

    chave: str
    origem: str | None
    origem_propria: bool | None  # None = origem desconhecida


@dataclass(frozen=True)
class Resultado:
    dominios_do_site: tuple[str, ...]
    cookies: tuple[Cookie, ...]
    rastreadores: tuple[Rastreador, ...]
    hosts_de_terceiros: tuple[str, ...]
    local_storage: tuple[ItemArmazenado, ...]

    def com_situacao(self, situacao: Situacao) -> list[Cookie]:
        return [c for c in self.cookies if c.situacao == situacao]


class FiltroEasyPrivacy:
    def __init__(self, caminho: Path = EASYPRIVACY):
        filtros = adblock.FilterSet()
        filtros.add_filter_list(caminho.read_text(encoding="utf-8"))
        self._motor = adblock.Engine(filtros)

    def contem(self, url: str, pagina: str, tipos: tuple[str, ...] = TIPOS_DE_REQUISICAO) -> bool:
        return any(self._motor.check_network_urls(url, pagina, t).matched for t in tipos)


def dominio_registravel(host: str) -> str:
    """www3.cidade.sp.gov.br -> cidade.sp.gov.br.

    Um host sem domínio registrável (sufixo público) volta como está.
    """
    return _psl.privatesuffix(host) or host


def normalizar(coleta: Coleta, filtro: FiltroEasyPrivacy | None = None) -> Resultado:
    filtro = filtro or FiltroEasyPrivacy()
    # Os dois endereços contam como do site: alguns redirecionam para outro domínio.
    site = {_dominio_da_url(coleta.url_inicial), _dominio_da_url(coleta.url_final)}
    return Resultado(
        dominios_do_site=tuple(sorted(site)),
        cookies=tuple(_normalizar_cookie(c, site, coleta.url_final, filtro) for c in coleta.cookies),
        rastreadores=tuple(
            Rastreador(b.url, _dominio_da_url(b.url), _dominio_da_url(b.url) in site)
            for b in coleta.beacons
            if b.lista == LISTA_ACEITA
        ),
        hosts_de_terceiros=tuple(
            h for h in coleta.hosts_contatados if dominio_registravel(h) not in site
        ),
        local_storage=tuple(
            ItemArmazenado(i.chave, i.origem, _origem_propria(i.origem, site))
            for i in coleta.local_storage
        ),
    )


def _normalizar_cookie(
    c: CookieBruto, site: set[str], pagina: str, filtro: FiltroEasyPrivacy
) -> Cookie:
    if _e_endereco_web(c.origem):
        tipos = ("script",) if c.via_script else TIPOS_DE_REQUISICAO
        rastreador = filtro.contem(c.origem, pagina, tipos)
    else:
        rastreador = filtro.contem(f"https://{c.dominio}/", pagina)
    return Cookie(
        nome=c.nome,
        dominio=c.dominio,
        situacao=_situacao(c),
        dominio_proprio=dominio_registravel(c.dominio) in site,
        origem=c.origem,
        origem_propria=_origem_propria(c.origem, site),
        rastreador=rastreador,
        categoria=c.categoria,
        sessao=c.expira == -1,
        validade_dias=c.validade_dias,
    )


def _situacao(c: CookieBruto) -> Situacao:
    if c.tamanho is not None or c.expira is not None:
        return Situacao.GRAVADO
    if _psl.is_public(c.dominio):
        return Situacao.REJEITADO
    return Situacao.TEMPORARIO


def _e_endereco_web(origem: str | None) -> bool:
    # A origem às vezes não é um endereço web (ex.: app:///plugin.js).
    return bool(origem) and origem.startswith(("http://", "https://"))


def _origem_propria(origem: str | None, site: set[str]) -> bool | None:
    return _dominio_da_url(origem) in site if _e_endereco_web(origem) else None


def _dominio_da_url(url: str) -> str:
    return dominio_registravel(urlsplit(url).hostname or "")
