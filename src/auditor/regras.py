"""Bloco A do checklist v0: o que acontece antes de qualquer clique.

A ferramenta aponta indícios. ATENCAO significa que uma pessoa precisa analisar.
"""

import json
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from .leitor import Coleta
from .normalizador import Cookie, Rastreador, Resultado, Situacao

SINAIS = Path(__file__).parents[2] / "dados" / "sinais-publicidade.json"

# Categorias da cookie-db-pt.json
NECESSARIO = "necessario"
AMBIGUO = "funcional_ou_necessario"  # revisada caso a caso
DESEMPENHO = "desempenho"
PUBLICIDADE = "publicidade"


class Conclusao(StrEnum):
    CONFORME = "conforme"
    NAO_CONFORME = "nao_conforme"
    ATENCAO = "atencao"
    NAO_VERIFICADO = "nao_verificado"
    DESCRITIVO = "descritivo"


@dataclass(frozen=True)
class Item:
    id: str
    titulo: str
    conclusao: Conclusao
    justificativa: str
    evidencias: tuple[str, ...]
    base_legal: tuple[str, ...]
    confirmar: bool = False  # True = sugestão; uma pessoa precisa confirmar


# Códigos da ficha do Guia de Cookies da ANPD (v1.0, 2022).
GUIA = {
    "B1": "Guia ANPD, p. 21 e 26: consentimento é a base mais adequada para não necessários",
    "B2": "Guia ANPD, p. 25-26: legítimo interesse pode amparar medição agregada; dificilmente publicidade",
    "B4": "Guia ANPD, p. 24 (nota 6) e 25: legítimo interesse no setor público",
    "BO1": "Guia ANPD, p. 30: botão fácil de ver para rejeitar não necessários",
    "BO3": "Guia ANPD, p. 31: segundo nível com cookies classificados em categorias",
    "BO6": "Guia ANPD, p. 31: cookies baseados em consentimento desligados por padrão",
    "C2": "Guia ANPD, p. 8-9: cookie pode identificar direta ou indiretamente",
    "C5": "Guia ANPD, p. 11-12: categorias por finalidade",
    "C6": "Guia ANPD, p. 12-13: cookies de sessão e persistentes",
    "EV1": "Guia ANPD, p. 33: evitar botão único no primeiro nível",
    "EV2": "Guia ANPD, p. 33: evitar destacar só o aceite",
    "EV3": "Guia ANPD, p. 33: evitar dificultar a rejeição",
    "EV4": "Guia ANPD, p. 33: evitar não necessários ligados por padrão",
    "EV5": "Guia ANPD, p. 33: evitar banner sem segundo nível",
    "P1": "Guia ANPD, p. 14-15: finalidade e necessidade",
    "P5": "Guia ANPD, p. 16: coleta indiscriminada é incompatível com a LGPD",
    "P6": "Guia ANPD, p. 17: retenção limitada ao necessário",
    "R3": "Guia ANPD, p. 19-20: consentimento inequívoco",
    "X4": "Guia ANPD, p. 26-27: exemplo do centro cultural municipal",
    "X5": "Guia ANPD, p. 34: exemplo da empresa Delta",
    "X7": "Guia ANPD, p. 36-37: política de cookies sozinha é insuficiente",
}

# id: (título, códigos do Guia, artigos da LGPD)
ITENS = {
    "A1": ("Cookies de terceiros não necessários", ("BO6", "EV4", "R3"), ("LGPD, art. 7º, I", "LGPD, art. 8º")),
    "A2": ("Publicidade ou redes sociais", ("C5", "B1", "B2"), ()),
    "A3": ("Analítico de terceiro", ("B2", "B4", "X4"), ()),
    "A4": ("Analítico próprio", ("X4", "B4"), ()),
    "A5": ("Validade dos cookies", ("P6", "C6"), ()),
    "A6": ("localStorage gravado por terceiro", ("P5", "C2"), ()),
    "A7": ("Terceiros contatados", ("P1", "P5"), ()),
}


def avaliar_bloco_a(coleta: Coleta, resultado: Resultado) -> list[Item]:
    if coleta.paginas_com_falha:
        # Página que não carregou não tem cookies: pareceria conforme.
        motivo = "A página não carregou por completo na coleta."
        return [_item(id_, Conclusao.NAO_VERIFICADO, motivo) for id_ in ITENS]

    sinais = json.loads(SINAIS.read_text(encoding="utf-8"))
    # Rejeitados e temporários não estavam ativos no navegador.
    cookies = resultado.com_situacao(Situacao.GRAVADO)
    itens = [
        _a1(cookies),
        _a2(cookies, resultado, sinais, coleta.usou_base_de_cookies),
        _a3(cookies, resultado, sinais, coleta.usou_base_de_cookies),
        _a4(cookies, resultado, coleta.usou_base_de_cookies),
        _a5(cookies),
        _a6(resultado),
        _a7(resultado),
    ]
    return [_sem_conformidade(i) for i in itens] if coleta.incompleta else itens


def _sem_conformidade(item: Item) -> Item:
    """Em página incompleta, o que foi achado vale; o que não foi, não prova nada."""
    if item.conclusao != Conclusao.CONFORME:
        return item
    return replace(
        item, conclusao=Conclusao.NAO_VERIFICADO,
        justificativa="Nada encontrado, mas a página carregou incompleta: repetir a coleta.",
    )


def cookies_a_classificar(resultado: Resultado) -> list[Cookie]:
    """Cookies gravados que uma pessoa precisa classificar."""
    return [
        c for c in resultado.com_situacao(Situacao.GRAVADO) if c.categoria in (None, AMBIGUO)
    ]


def _a1(cookies: list[Cookie]) -> Item:
    # Analítico de terceiro fica só no A3, que tem regra própria: com ele aqui,
    # o mesmo cookie receberia "não conforme" no A1 e "atenção" no A3.
    de_terceiro = [
        c for c in cookies if not c.dominio_proprio and c.categoria not in (NECESSARIO, DESEMPENHO)
    ]
    certos = [c for c in de_terceiro if c.categoria not in (None, AMBIGUO)]
    if certos:
        return _item(
            "A1", Conclusao.NAO_CONFORME,
            "Há cookies de terceiros não necessários ativos antes da escolha do usuário.",
            _nomes(certos),
        )
    if de_terceiro:
        return _item(
            "A1", Conclusao.ATENCAO,
            "Há cookies de terceiros sem finalidade definida. É preciso classificá-los.",
            _nomes(de_terceiro),
        )
    return _item("A1", Conclusao.CONFORME, "Nenhum encontrado, fora os analíticos tratados no A3.")


def _a2(cookies: list[Cookie], r: Resultado, sinais: dict, com_base: bool) -> Item:
    achados = _nomes(c for c in cookies if c.categoria == PUBLICIDADE)
    for grupo in ("publicidade", "redes_sociais"):
        achados += _enderecos_com_sinal(r, sinais[grupo])
    if achados:
        return _item(
            "A2", Conclusao.NAO_CONFORME,
            "Há publicidade ou redes sociais ativas antes da escolha do usuário.",
            achados,
        )
    return _sem_achados("A2", cookies, com_base)


def _a3(cookies: list[Cookie], r: Resultado, sinais: dict, com_base: bool) -> Item:
    # O _ga fica no domínio do site, mas é criado por terceiro: vale a origem.
    analiticos = [c for c in cookies if c.categoria == DESEMPENHO and _de_terceiro(c)]
    sinal = sinais["analitico_que_alimenta_publicidade"]
    cookies_de_anuncio = [c for c in cookies if _cookie_com_sinal(c, cookies, r, sinal["cookies"])]
    publicitarios = _enderecos_com_sinal(r, sinal) + _nomes(cookies_de_anuncio)
    medicao = [x for x in r.rastreadores if not x.proprio and not _tem_sinal(x.url, sinais["publicidade"])
               and not _tem_sinal(x.url, sinais["redes_sociais"])]
    if publicitarios:
        return _item(
            "A3", Conclusao.NAO_CONFORME,
            "A ferramenta de medição também alimenta publicidade.",
            publicitarios + _nomes(analiticos) + _enderecos(medicao),
        )
    if analiticos or medicao:
        return _item(
            "A3", Conclusao.ATENCAO,
            "Há medição por terceiro, sem sinal de publicidade. Depende da base legal declarada (ver E1).",
            _nomes(analiticos) + _enderecos(medicao),
        )
    return _sem_achados("A3", cookies, com_base)


def _a4(cookies: list[Cookie], r: Resultado, com_base: bool) -> Item:
    analiticos = [c for c in cookies if c.categoria == DESEMPENHO and not _de_terceiro(c)]
    proprios = [x for x in r.rastreadores if x.proprio]
    if analiticos or proprios:
        return _item(
            "A4", Conclusao.ATENCAO,
            "Possivelmente compatível por legítimo interesse, se agregado e com oposição (ver E1).",
            _nomes(analiticos) + _enderecos(proprios),
        )
    return _sem_achados("A4", cookies, com_base)


def _a5(cookies: list[Cookie]) -> Item:
    return _item(
        "A5", Conclusao.DESCRITIVO,
        "Só descreve: o Guia não fixa prazo máximo.",
        tuple(f"{_nome(c)}: {_validade(c)}" for c in cookies),
    )


def _a6(r: Resultado) -> Item:
    achados = [i for i in r.local_storage if i.origem_propria is not True]
    if achados:
        return _item(
            "A6", Conclusao.ATENCAO,
            "Há dados gravados por script de terceiro ou de origem desconhecida. "
            "É preciso conferir se identificam o usuário.",
            tuple(f"{i.chave} ({sem_parametros(i.origem) if i.origem else 'origem desconhecida'})" for i in achados),
        )
    return _item("A6", Conclusao.CONFORME, "Nenhum encontrado.")


def _a7(r: Resultado) -> Item:
    return _item(
        "A7", Conclusao.DESCRITIVO,
        f"Endereços de terceiros contatados: {len(r.hosts_de_terceiros)}.",
        r.hosts_de_terceiros,
    )


def _sem_achados(id_: str, cookies: list[Cookie], com_base: bool) -> Item:
    if not com_base and cookies:
        return _item(
            id_, Conclusao.NAO_VERIFICADO,
            "A coleta foi feita sem a base de cookies; não dá para saber a finalidade deles.",
        )
    duvidosos = [c for c in cookies if c.categoria is None and _de_terceiro(c)]
    if duvidosos and id_ != "A4":
        return _item(
            id_, Conclusao.ATENCAO,
            "Há cookies criados por terceiros sem classificação. É preciso classificá-los.",
            _nomes(duvidosos),
        )
    return _item(id_, Conclusao.CONFORME, "Nenhum encontrado.")


def _item(id_: str, conclusao: Conclusao, justificativa: str, evidencias: tuple[str, ...] = ()) -> Item:
    titulo, guia, lgpd = ITENS[id_]
    return Item(id_, titulo, conclusao, justificativa, evidencias, (*(GUIA[g] for g in guia), *lgpd))


def _de_terceiro(c: Cookie) -> bool:
    return not c.dominio_proprio or c.origem_propria is False


def _enderecos_com_sinal(r: Resultado, sinal: dict) -> tuple[str, ...]:
    rastreadores = [x for x in r.rastreadores if _tem_sinal(x.url, sinal)]
    ja_citados = {urlsplit(x.url).hostname for x in rastreadores}
    hosts = [h for h in r.hosts_de_terceiros if h not in ja_citados and _tem_sinal(f"https://{h}/", sinal)]
    return _enderecos(rastreadores) + tuple(hosts)


def _cookie_com_sinal(c: Cookie, cookies: list[Cookie], r: Resultado, sinais: list[dict]) -> bool:
    """O cookie só conta junto com o serviço: sozinho, pode vir de outro recurso da empresa."""
    hosts = {
        *r.hosts_de_terceiros,
        *(urlsplit(x.url).hostname or "" for x in r.rastreadores),
        *(x.dominio for x in cookies),
    }
    return any(
        c.nome == s["nome"] and any(h == s["com_o_servico"] or h.endswith(f".{s['com_o_servico']}") for h in hosts)
        for s in sinais
    )


def _tem_sinal(url: str, sinal: dict) -> bool:
    partes = urlsplit(url)
    host = partes.hostname or ""
    return any(host == d or host.endswith(f".{d}") for d in sinal["dominios"]) or any(
        partes.path.startswith(c) for c in sinal["caminhos"]
    )


def _enderecos(rastreadores: list[Rastreador]) -> tuple[str, ...]:
    return tuple(sem_parametros(x.url) for x in rastreadores)


def sem_parametros(url: str) -> str:
    """Tira o que vem depois do "?": pode ter identificador do visitante."""
    return url.split("?")[0].split("#")[0]


def _nome(c: Cookie) -> str:
    return f"{c.nome} ({c.dominio})"


def _nomes(cookies) -> tuple[str, ...]:
    return tuple(_nome(c) for c in cookies)


def _validade(c: Cookie) -> str:
    if c.sessao:
        return "sessão"
    return f"{c.validade_dias:g} dias" if c.validade_dias is not None else "não informada"
