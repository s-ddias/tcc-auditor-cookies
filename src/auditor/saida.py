"""Monta e grava o JSON com o resultado de um site."""

import json
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from .fornecedores import FORNECEDORES
from .leitor import Coleta
from .banner import PLATAFORMAS, Deteccao
from .normalizador import EASYPRIVACY, Resultado, Situacao
from .regras import SINAIS, Item, cookies_a_classificar, sem_parametros
from .regras_banner import forma_de_consentimento

AVISO = "Indícios técnicos. Não é parecer jurídico; a avaliação final é do encarregado ou do jurídico."


def montar(coleta: Coleta, resultado: Resultado, itens: list[Item], deteccao: Deteccao | None = None) -> dict:
    situacoes = Counter(c.situacao for c in resultado.cookies)
    return {
        "aviso": AVISO,
        "site": {"url_inicial": coleta.url_inicial, "url_final": coleta.url_final},
        "coleta": {
            "inicio": coleta.inicio,
            "usou_base_de_cookies": coleta.usou_base_de_cookies,
            "paginas_com_falha": coleta.paginas_com_falha,
            "pagina_incompleta": coleta.incompleta,
            "scripts_e_estilos": asdict(coleta.carga) if coleta.carga else None,
        },
        "versoes": {
            "auditor": version("auditor-cookies"),
            "wec": coleta.versao_wec,
            "navegador": coleta.versao_navegador,
            "node": coleta.versao_node,
            "easyprivacy": _versao_easyprivacy(),
            "public_suffix_list": version("publicsuffixlist"),
            "sinais_publicidade": json.loads(SINAIS.read_text(encoding="utf-8"))["versao"],
            "fornecedores": json.loads(FORNECEDORES.read_text(encoding="utf-8"))["versao"],
            "plataformas_banner": json.loads(PLATAFORMAS.read_text(encoding="utf-8"))["versao"],
        },
        "cookies_por_situacao": {s.value: situacoes[s] for s in Situacao},
        "banner": _banner(deteccao),
        "itens": [asdict(i) for i in itens],
        "cookies_a_classificar": [f"{c.nome} ({c.dominio})" for c in cookies_a_classificar(resultado)],
        "cookies": [
            asdict(c) | {"origem": sem_parametros(c.origem) if c.origem else None}
            for c in resultado.cookies
        ],
        "local_storage": [
            asdict(i) | {"origem": sem_parametros(i.origem) if i.origem else None}
            for i in resultado.local_storage
        ],
        "rastreadores": [asdict(x) | {"url": sem_parametros(x.url)} for x in resultado.rastreadores],
    }


def _banner(deteccao: Deteccao | None) -> dict | None:
    """None: não havia página carregada onde procurar."""
    if deteccao is None:
        return None
    banner = deteccao.banner
    return {"encontrado": banner is not None, "forma": forma_de_consentimento(banner) if banner else None}


def gravar(dados: dict, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _versao_easyprivacy() -> str | None:
    with EASYPRIVACY.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            if linha.startswith("! Version:"):
                return linha.split(":", 1)[1].strip()
            if not linha.startswith(("!", "[")):
                break
    return None
