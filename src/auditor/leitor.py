"""Lê o inspection.json do WEC v5 e guarda só o que o auditor usa.

O valor dos cookies e do localStorage não é lido: pode identificar uma pessoa e não é necessário.
"""

import json
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path

from .carga import Carga, ler_carga


class ErroDeLeitura(ValueError):
    """O arquivo não é um inspection.json que o auditor saiba ler."""


@dataclass(frozen=True)
class CookieBruto:
    nome: str
    dominio: str
    tamanho: int | None
    expira: float | None  # -1 = cookie de sessão
    validade_dias: float | None
    categoria: str | None  # só existe quando o WEC roda com --cookie-db
    origem: str | None  # URL do script ou da resposta que criou o cookie
    via_script: bool  # True = JavaScript; False = resposta HTTP


@dataclass(frozen=True)
class Beacon:
    url: str
    lista: str


@dataclass(frozen=True)
class ItemLocalStorage:
    chave: str
    origem: str | None  # URL do script que gravou


@dataclass(frozen=True)
class Coleta:
    url_inicial: str
    url_final: str
    inicio: str | None
    versao_wec: str | None
    versao_navegador: str | None
    versao_node: str | None
    cookies: tuple[CookieBruto, ...]
    beacons: tuple[Beacon, ...]
    hosts_contatados: tuple[str, ...] = ()
    local_storage: tuple[ItemLocalStorage, ...] = ()
    paginas_com_falha: int = 0
    usou_base_de_cookies: bool = False
    carga: Carga | None = None

    @property
    def incompleta(self) -> bool:
        return self.carga is not None and self.carga.incompleta


def ler_inspecao(caminho: str | Path) -> Coleta:
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except json.JSONDecodeError as erro:
        raise ErroDeLeitura(f"{caminho}: JSON inválido ({erro})") from erro

    # Sem estes campos, um arquivo incompleto pareceria um site sem cookies.
    obrigatorios = ("targetUrl", "destinationUri", "cookies", "beacons", "hosts", "localStorage")
    faltando = [c for c in obrigatorios if not isinstance(dados, dict) or dados.get(c) is None]
    if faltando:
        raise ErroDeLeitura(f"{caminho}: faltam os campos {', '.join(faltando)}")

    script = dados.get("script") or {}
    return Coleta(
        url_inicial=dados["targetUrl"],
        url_final=dados["destinationUri"],
        inicio=dados.get("start_time"),
        versao_wec=(script.get("version") or {}).get("npm"),
        versao_navegador=(dados.get("browser") or {}).get("version"),
        versao_node=script.get("node_version"),
        cookies=tuple(_ler_cookie(c) for c in dados["cookies"]),
        beacons=tuple(Beacon(b["url"], b["listName"]) for b in dados["beacons"]),
        hosts_contatados=_ler_hosts(dados["hosts"]),
        local_storage=tuple(
            ItemLocalStorage(chave, _ler_origem(item))
            for itens in dados["localStorage"].values()
            for chave, item in itens.items()
        ),
        paginas_com_falha=len(dados.get("failed_pages") or []),
        usou_base_de_cookies="--cookie-db" in (script.get("cmd_args") or ""),
        carga=ler_carga(
            Path(caminho).with_name("requests.har"), (dados["targetUrl"], dados["destinationUri"])
        ),
    )


def aplicar_base(coleta: Coleta, caminho: Path) -> Coleta:
    """Refaz as categorias com outra versão da base, sem visitar o site de novo.

    Segue a regra do WEC: vale a primeira entrada que combina com o nome e o domínio.
    """
    entradas = json.loads(caminho.read_text(encoding="utf-8"))["database"]

    def categoria(c: CookieBruto) -> str | None:
        return next(
            (e["category"] for e in entradas
             if fnmatchcase(c.nome, e["name"]) and fnmatchcase(c.dominio, e["domain"])),
            None,
        )

    cookies = tuple(replace(c, categoria=categoria(c)) for c in coleta.cookies)
    return replace(coleta, cookies=cookies, usou_base_de_cookies=True)


def _ler_hosts(hosts: dict) -> tuple[str, ...]:
    # A separação do WEC entre próprio e terceiro é ignorada: usamos a nossa regra.
    pedidos = hosts.get("requests") or {}
    return tuple(sorted({h for grupo in pedidos.values() for h in grupo}))


def _primeiro_log(item: dict) -> dict:
    return (item.get("logs") or [{}])[0]


def _ler_origem(item: dict) -> str | None:
    pilha = _primeiro_log(item).get("stack") or [{}]
    return pilha[0].get("fileName")


def _ler_cookie(c: dict) -> CookieBruto:
    return CookieBruto(
        nome=c["name"],
        dominio=c["domain"].lstrip(".").lower(),
        tamanho=c.get("size"),
        expira=c.get("expires"),
        validade_dias=c.get("expiresDays"),
        categoria=c.get("category"),
        origem=_ler_origem(c),
        via_script=_primeiro_log(c).get("type") == "Cookie.JS",
    )
