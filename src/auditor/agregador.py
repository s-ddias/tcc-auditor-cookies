"""Junta os resultados dos sites em números da amostra, sem identificar nenhum.

Daqui só saem contagens. Nomes de cookies, trechos de banner e endereços ficam de
fora; de terceiros, só o nome da empresa, se estiver no catálogo e em sites suficientes.
"""

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

from .coletor import Site, Status
from .fornecedores import buscar_dominio
from .normalizador import Situacao, dominio_registravel
from .regras import DESEMPENHO, PUBLICIDADE, Conclusao
from .regras_banner import FORMAS

# Empresa em menos sites que isto pode ajudar a reconhecer um deles.
MINIMO_DE_SITES = 3
# Com menos sites que isto, o resultado serve só para testar o programa.
MINIMO_DA_AMOSTRA = 10

ITENS_A = ("A1", "A2", "A3", "A4", "A6")
# Resumo da amostra: o que terceiros fazem antes da escolha (decisão de 16/12/2026).
ITENS_DO_RESUMO = ("A1", "A2", "A3")
ITENS_B = ("B2", "B3", "B4", "B11")

EXCLUIDO = "excluido"
VALIDO = "valido"
SEM_REGISTRO = "sem_registro"
SEM_AVALIACAO = "sem_avaliacao"

FAIXAS_DE_VALIDADE = ((30, "até 30 dias"), (180, "de 31 a 180 dias"), (365, "de 181 a 365 dias"))
MAIS_DE_UM_ANO = "mais de 365 dias"
FAIXAS_DE_TERCEIROS = ((0, "nenhum"), (5, "1 a 5"), (10, "6 a 10"), (20, "11 a 20"))
MAIS_DE_VINTE = "mais de 20"

# Duas empresas do mesmo grupo no catálogo contam como uma só.
MESMO_GRUPO = {"Google Brasil Internet Ltda.": "Google LLC"}


class ErroDeAgregacao(Exception):
    """Os dados não permitem um resultado confiável."""


class NomeNaSaida(ErroDeAgregacao):
    """A saída identificaria um site."""


@dataclass(frozen=True)
class Empresa:
    nome: str
    sites: int
    sites_com_medicao: int  # com rastreador ou cookie de medição ou de publicidade


@dataclass(frozen=True)
class Agregado:
    total: int  # sites conhecidos: amostra, registro ou só os JSONs
    validos: int
    situacoes: dict[str, int]
    itens_a: dict[str, dict[str, int]]
    resumo: dict[str, int]  # cada site conta uma vez, pelo pior resultado entre A1 e A3
    com_banner: int
    sem_consentimento: int  # sites sem indício de cookies que precisem de consentimento
    banners_na_conta: int  # com banner, menos os de cima
    presenca_do_banner: dict[str, int]
    formas: dict[str, int]
    itens_b: dict[str, dict[str, int]]
    cookies: int
    validades: dict[str, int]
    terceiros: dict[str, int]
    mediana_de_terceiros: float | None
    empresas: tuple[Empresa, ...]
    empresas_omitidas: int
    sites_com_dominio_publico: int
    sites_com_terceiro_fora_do_catalogo: int
    versoes: dict[str, tuple[str, ...]]
    avisos: tuple[str, ...] = ()
    corrigidos_a_mao: int = 0  # sites com correção manual (ver correcoes.py)
    banners_conferidos: bool = False  # informado por quem conferiu todas as capturas
    proibidos: frozenset[str] = field(default=frozenset(), repr=False)  # nunca vai para a saída


def ler_resultados(pasta: Path) -> list[dict]:
    """Lê os JSONs gravados por "avaliar --saida" nesta pasta, sem entrar nas subpastas."""
    if not pasta.is_dir():
        raise ErroDeAgregacao(f"{pasta}: não é uma pasta")
    resultados = []
    for caminho in sorted(pasta.glob("*.json")):
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except ValueError as erro:
            raise ErroDeAgregacao(f"{caminho}: JSON inválido ({erro})") from erro
        obrigatorios = {"site", "coleta", "versoes", "banner", "itens", "cookies", "rastreadores"}
        faltando = obrigatorios - set(dados if isinstance(dados, dict) else ())
        if faltando:
            raise ErroDeAgregacao(
                f"{caminho}: faltam os campos {', '.join(sorted(faltando))}. "
                'Refaça o arquivo com "avaliar --saida" (não precisa visitar o site de novo).'
            )
        resultados.append(dados)
    if not resultados:
        raise ErroDeAgregacao(f"{pasta}: nenhum JSON encontrado")
    return resultados


def ler_registro(caminho: Path) -> list[dict]:
    """Última tentativa de cada site no registro.jsonl."""
    linhas = [json.loads(x) for x in caminho.read_text(encoding="utf-8").splitlines() if x.strip()]
    return list({x["cod_ibge"]: x for x in linhas}.values())


def agregar(
    resultados: list[dict],
    amostra: list[Site] | None = None,
    registro: list[dict] | None = None,
    corrigidos_a_mao: int = 0,
    banners_conferidos: bool = False,
) -> Agregado:
    por_site = _por_dominio(resultados, lambda r: r["site"]["url_inicial"], "JSON")
    tentativas = _por_dominio(registro or [], lambda r: r["url"], "registro")
    na_amostra = _por_dominio(amostra or [], lambda s: s.url, "amostra")
    if amostra is not None:
        fora = (set(por_site) | set(tentativas)) - set(na_amostra)
        if fora:
            raise ErroDeAgregacao(f"Fora da amostra: {', '.join(sorted(fora))}")

    situacoes, validos = Counter(), []
    for dominio in na_amostra or (por_site | tentativas):
        site = na_amostra.get(dominio)
        situacao = (
            EXCLUIDO if site and site.excluido
            else _situacao(por_site.get(dominio), tentativas.get(dominio))
        )
        situacoes[situacao] += 1
        if situacao == VALIDO:
            validos.append(por_site[dominio])

    com_banner = [r for r in validos if (r["banner"] or {}).get("encontrado")]
    na_conta = [r for r in com_banner if not _dispensa_consentimento(r)]
    cookies = [c for r in validos for c in _gravados(r)]
    quantos_terceiros = [len(_terceiros(r)) for r in validos]
    empresas, omitidas = _empresas(validos)
    versoes = _versoes(validos)
    return Agregado(
        total=situacoes.total(),
        validos=len(validos),
        situacoes=dict(situacoes),
        itens_a={i: _conclusoes(validos, i) for i in ITENS_A},
        resumo=_resumo(validos),
        com_banner=len(com_banner),
        sem_consentimento=sum(map(_dispensa_consentimento, validos)),
        banners_na_conta=len(na_conta),
        presenca_do_banner=_presenca_do_banner(validos),
        formas=_contar((r["banner"]["forma"] for r in na_conta), FORMAS),
        itens_b={i: _conclusoes(na_conta, i) for i in ITENS_B},
        cookies=len(cookies),
        validades=_contar(
            map(_faixa_de_validade, cookies),
            ("sessão", *(nome for _, nome in FAIXAS_DE_VALIDADE), MAIS_DE_UM_ANO, "não informada"),
        ),
        terceiros=_contar(
            (_faixa(n, FAIXAS_DE_TERCEIROS, MAIS_DE_VINTE) for n in quantos_terceiros),
            (*(nome for _, nome in FAIXAS_DE_TERCEIROS), MAIS_DE_VINTE),
        ),
        mediana_de_terceiros=median(quantos_terceiros) if quantos_terceiros else None,
        empresas=empresas,
        empresas_omitidas=omitidas,
        sites_com_dominio_publico=sum(any(map(_dominio_publico, _terceiros(r))) for r in validos),
        sites_com_terceiro_fora_do_catalogo=sum(
            any(not _dominio_publico(h) and not buscar_dominio(h) for h in _terceiros(r)) for r in validos
        ),
        versoes=versoes,
        avisos=_avisos(validos, situacoes, versoes, amostra, registro),
        corrigidos_a_mao=corrigidos_a_mao,
        banners_conferidos=banners_conferidos,
        proibidos=_proibidos(resultados, amostra or [], registro or []),
    )


def conferir_nomes(texto: str, proibidos: frozenset[str]) -> None:
    """Última barreira antes de gravar: nenhum nome ou domínio pode estar no texto."""
    # Sem as marcas, um nome quebrado em duas linhas do gráfico também é achado.
    simples = _simplificar(texto) + " " + _simplificar(re.sub(r"<[^>]*>", " ", texto))
    achados = {p for p in proibidos if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", simples)}
    achados |= set(re.findall(r"[\w.-]+\.gov\.br\b", simples))
    if achados:
        raise NomeNaSaida(
            f"Nada foi gravado: a saída traria {', '.join(sorted(achados))}. É um erro do programa."
        )


def _por_dominio(lista: list, url, origem: str) -> dict:
    resposta = {}
    for item in lista:
        dominio = _dominio(url(item))
        if dominio in resposta:
            raise ErroDeAgregacao(f"{dominio} aparece mais de uma vez ({origem}): contaria em dobro.")
        resposta[dominio] = item
    return resposta


def _situacao(resultado: dict | None, tentativa: dict | None) -> str:
    """Quando o registro e o JSON discordam, vale o mais restritivo."""
    if tentativa and tentativa["status"] != Status.COLETADO:
        return tentativa["status"]
    if resultado is None:
        return SEM_AVALIACAO if tentativa else SEM_REGISTRO
    if resultado["coleta"]["paginas_com_falha"]:
        return Status.PAGINA_COM_ERRO
    if resultado["coleta"]["pagina_incompleta"]:
        return Status.PAGINA_INCOMPLETA
    return VALIDO


def _conclusoes(resultados: list[dict], id_: str) -> dict[str, int]:
    return _contar(
        (_item(r, id_)["conclusao"] for r in resultados),
        (Conclusao.NAO_CONFORME, Conclusao.ATENCAO, Conclusao.CONFORME, Conclusao.NAO_VERIFICADO),
    )


def _resumo(resultados: list[dict]) -> dict[str, int]:
    """Cada site uma vez. Sem um dos itens, só dá para afirmar o "não conforme"."""
    nomes = {
        Conclusao.NAO_CONFORME: "ao menos um não conforme",
        Conclusao.NAO_VERIFICADO: "não verificado",
        Conclusao.ATENCAO: "só pontos de atenção",
        Conclusao.CONFORME: "nada encontrado",
    }

    def pior(r: dict) -> str:
        achadas = {_item(r, i)["conclusao"] for i in ITENS_DO_RESUMO}
        return next(nome for conclusao, nome in nomes.items() if conclusao in achadas)

    return _contar(
        map(pior, resultados),
        tuple(nomes[c] for c in (
            Conclusao.NAO_CONFORME, Conclusao.ATENCAO, Conclusao.CONFORME, Conclusao.NAO_VERIFICADO
        )),
    )


def _dispensa_consentimento(r: dict) -> bool:
    """Decisão de 15/12/2026: sem cookie não necessário, o site sai da conta dos itens de consentimento.

    Um banner com "Recusar" ou "Configurar" indica cookies opcionais, que talvez só
    apareçam depois do aceite: nesse caso, o site continua na conta.
    """
    if any(_item(r, i)["conclusao"] != Conclusao.CONFORME for i in ("A1", "A2", "A3", "A4")):
        return False
    tem_banner = (r["banner"] or {}).get("encontrado")
    return not (tem_banner and any(_item(r, i)["conclusao"] == Conclusao.CONFORME for i in ("B2", "B4")))


def _presenca_do_banner(resultados: list[dict]) -> dict[str, int]:
    """O B1 "conforme" tem dois sentidos: há banner, ou ele é dispensável. Aqui ficam separados."""
    sem_banner = {
        Conclusao.CONFORME: "sem banner, e parece dispensável",
        Conclusao.NAO_CONFORME: "sem banner, com não necessários ativos",
        Conclusao.ATENCAO: "sem banner, depende de análise jurídica",
        Conclusao.NAO_VERIFICADO: "não verificado",
    }
    return _contar(
        ("com banner" if (r["banner"] or {}).get("encontrado") else sem_banner[_item(r, "B1")["conclusao"]]
         for r in resultados),
        ("com banner", *sem_banner.values()),
    )


def _empresas(resultados: list[dict]) -> tuple[tuple[Empresa, ...], int]:
    contatadas, com_medicao = Counter(), Counter()
    for r in resultados:
        medicao = _empresas_dos(_hosts_de_medicao(r))
        contatadas.update(_empresas_dos(_terceiros(r)) | medicao)
        com_medicao.update(medicao)
    mostradas = sorted(
        (Empresa(nome, n, com_medicao[nome]) for nome, n in contatadas.items() if n >= MINIMO_DE_SITES),
        key=lambda e: (-e.sites, e.nome),
    )
    return tuple(mostradas), len(contatadas) - len(mostradas)


def _empresas_dos(hosts) -> set[str]:
    # Domínio público fica de fora mesmo no catálogo: empresa municipal aponta a cidade.
    achadas = (buscar_dominio(h) for h in hosts if not _dominio_publico(h))
    return {MESMO_GRUPO.get(a["empresa"], a["empresa"]) for a in achadas if a}


def _hosts_de_medicao(r: dict) -> set[str]:
    hosts = {urlsplit(x["url"]).hostname or "" for x in r["rastreadores"] if not x["proprio"]}
    for c in _gravados(r):
        if c["categoria"] in (DESEMPENHO, PUBLICIDADE):
            if not c["dominio_proprio"]:
                hosts.add(c["dominio"])
            elif c["origem_propria"] is False:
                hosts.add(urlsplit(c["origem"]).hostname or "")
    return hosts


def _versoes(resultados: list[dict]) -> dict[str, tuple[str, ...]]:
    chaves = sorted({k for r in resultados for k in r["versoes"]})
    return {
        k: tuple(sorted({str(r["versoes"].get(k) or "não informada") for r in resultados})) for k in chaves
    }


def _avisos(validos, situacoes, versoes, amostra, registro) -> tuple[str, ...]:
    avisos = []
    if len(validos) < MINIMO_DA_AMOSTRA:
        avisos.append(
            f"Teste, sem valor estatístico: só {len(validos)} site(s) com coleta válida "
            f"(mínimo: {MINIMO_DA_AMOSTRA}). Não publique."
        )
    if amostra is None or registro is None:
        avisos.append(
            "Sem a amostra e o registro da coleta, sites excluídos ou com falha podem faltar na contagem."
        )
    if situacoes[SEM_AVALIACAO]:
        avisos.append(f"{situacoes[SEM_AVALIACAO]} site(s) coletado(s) ainda sem avaliação nesta pasta.")
    diferentes = [k.replace("_", " ") for k, v in versoes.items() if len(v) > 1]
    if diferentes:
        avisos.append(f"Os sites foram avaliados com versões diferentes de: {', '.join(diferentes)}.")
    sem_carga = sum(r["coleta"]["scripts_e_estilos"] is None for r in validos)
    if sem_carga:
        avisos.append(f"Em {sem_carga} site(s), não deu para conferir se a página carregou por inteiro.")
    return tuple(avisos)


def _proibidos(resultados: list[dict], amostra: list[Site], registro: list[dict]) -> frozenset[str]:
    urls = [u for r in resultados for u in r["site"].values()]
    urls += [s.url for s in amostra] + [t["url"] for t in registro]
    urls += [t["url_final"] for t in registro if t.get("url_final")]
    nomes = {s.municipio for s in amostra} | {t["municipio"] for t in registro}
    for url in urls:
        dominio = _dominio(url)
        nomes.add(dominio)
        rotulo = dominio.split(".")[0]
        if len(rotulo) > 3 and rotulo != "prefeitura":  # curtos e genéricos dariam alarme falso
            nomes.add(rotulo)
    # Terceiros que não estão no catálogo: podem ser de um fornecedor só daquela cidade.
    nomes |= {dominio_registravel(h) for r in resultados for h in _terceiros(r) if not buscar_dominio(h)}
    return frozenset(_simplificar(n) for n in nomes if n)


def _item(r: dict, id_: str) -> dict:
    return next(i for i in r["itens"] if i["id"] == id_)


def _gravados(r: dict) -> list[dict]:
    return [c for c in r["cookies"] if c["situacao"] == Situacao.GRAVADO]


def _terceiros(r: dict) -> list[str]:
    return _item(r, "A7")["evidencias"]


def _dominio_publico(host: str) -> bool:
    return host == "gov.br" or host.endswith(".gov.br")


def _faixa_de_validade(c: dict) -> str:
    if c["sessao"]:
        return "sessão"
    if c["validade_dias"] is None:
        return "não informada"
    return _faixa(c["validade_dias"], FAIXAS_DE_VALIDADE, MAIS_DE_UM_ANO)


def _faixa(valor: float, faixas: tuple, acima: str) -> str:
    return next((nome for limite, nome in faixas if round(valor) <= limite), acima)


def _contar(valores, ordem: tuple[str, ...]) -> dict[str, int]:
    """Na ordem dada e com os zeros: um zero também é resultado."""
    contagem = Counter(valores)
    return {str(chave): contagem[chave] for chave in ordem}


def _dominio(url: str) -> str:
    return dominio_registravel(urlsplit(url).hostname or "")


def _simplificar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())
