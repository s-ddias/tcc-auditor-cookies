"""O que se sabe dos serviços comuns: para que servem, de quem são, onde ficam e por quanto tempo guardam dados.

Consulta dados/servicos-conhecidos.json, em que cada afirmação tem a fonte. Serve
aos textos e às sugestões da aplicação: não muda as regras nem as conclusões da
auditoria.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from urllib.parse import SplitResult, parse_qs, urlsplit

from .fornecedores import buscar_cookie, buscar_dominio
from .normalizador import dominio_registravel
from .regras import DESEMPENHO, NECESSARIO, PUBLICIDADE

CATALOGO = Path(__file__).parents[2] / "dados" / "servicos-conhecidos.json"
BRASIL = "Brasil"
OPERADOR, CONTROLADOR = "Operador", "Controlador"
SEM_PRAZO = "A empresa não informa um prazo fixo"
# O mesmo endereço entrega o Analytics e a etiqueta de anúncios: o código da conta diz qual é.
CONTA_DE_ANUNCIOS = re.compile(r"^(?:AW|DC)-")
ANUNCIOS = "Anúncios do Google"
SO_CONTEUDO = {"image", "font", "media", "stylesheet", "manifest"}  # tipos de arquivo que não executam nada
PRAZO_DA_EMPRESA = "Definido pela empresa"  # não achamos um prazo, mas também não dá para dizer que ela não informa
SEM_PAIS = "Não identificado"
PREVISAO_DO_TEMPO, PROGRAMAS = "Mostrar a previsão do tempo", "Entregar programas que o site usa"
# Pistas no endereço de quem não está no catálogo: (pista, categoria, uso, motivo). Sem categoria, a pista só ajuda a dizer o uso.
PELO_ENDERECO = tuple((re.compile(padrao), *resto) for padrao, *resto in (
    (r"analytic|metric|measure|track|pixel|telemetr|estatistic", DESEMPENHO, "Contar visitas", "O endereço fala em medir ou acompanhar visitas."),
    (r"font|icon|texture", NECESSARIO, "Mostrar letras, ícones ou fundos", "O endereço é de letras, ícones ou fundos da página."),
    (r"clima|weather|forecast|previsao", None, PREVISAO_DO_TEMPO, ""),
    (r"chat|\bbot\b", None, "Atendimento por conversa (chat)", ""),
    (r"^(?:cdn|assets?|static|code|libs?|src\d*)\.", NECESSARIO, PROGRAMAS, "O endereço é do tipo que entrega programas para montar a página."),
))
# Um quadro (iframe) chama outros endereços da mesma empresa, e a visita não registra qual quadro chamou.
COM_QUADRO = ("YouTube", "Google Maps", "reCAPTCHA")


@dataclass(frozen=True)
class Servico:
    """Um serviço de outra empresa, ou de outro órgão, visto no site."""

    chave: str
    enderecos: tuple[str, ...]  # "host" ou "host/caminho", quando o endereço serve para várias coisas
    entrada: dict = field(default_factory=dict)  # o que o catálogo diz; vazio se não conhece
    tipos: tuple[str, ...] = ()
    rastreador: bool = False  # está na EasyPrivacy, a lista que a auditoria usa

    @property
    def conhecido(self) -> bool:
        return bool(self.entrada)

    @property
    def hosts(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(e.split("/")[0] for e in self.enderecos))

    @property
    def dados_da_empresa(self) -> dict:
        return catalogo()["empresas"].get(self.entrada.get("empresa"), {})

    @property
    def empresa(self) -> str | None:
        return self.dados_da_empresa.get("nome") or (buscar_dominio(self.hosts[0]) or {}).get("empresa")

    @property
    def pais(self) -> str | None:
        # Registrar um endereço .br exige CPF, CNPJ ou representante no Brasil.
        return self.dados_da_empresa.get("pais") or (BRASIL if all(h.endswith(".br") for h in self.hosts) else None)

    @property
    def para_que(self) -> str | None:
        return self.entrada.get("para_que") or (buscar_dominio(self.hosts[0]) or {}).get("servico")

    @property
    def sugestao(self) -> tuple[str, str] | None:
        """(categoria, motivo), ou None quando não há base para sugerir."""
        if self.conhecido:
            return (self.entrada["categoria"], self.entrada["motivo"]) if "categoria" in self.entrada else None
        if self.rastreador:
            return DESEMPENHO, "Está em uma lista pública de endereços que acompanham visitas (EasyPrivacy)."
        if self.tipos and SO_CONTEUDO.issuperset(self.tipos):
            return NECESSARIO, "Na visita, só trouxe imagens, letras ou estilos da página."
        if "stylesheet" in self.tipos:
            return NECESSARIO, "Na visita, trouxe a aparência da página. Parece ser de quem fez o site."
        return next(((tipo, motivo) for tipo, _, motivo in self._pistas if tipo), None)

    @property
    def _pistas(self) -> list[tuple]:
        return [tuple(resto) for padrao, *resto in PELO_ENDERECO if any(padrao.search(h) for h in self.hosts)]

    @property
    def palpite_do_uso(self) -> str:
        """O que um serviço fora do catálogo parece fazer. Vazio quando não há pista."""
        if self._pistas:
            return self._pistas[0][1]
        if self.rastreador:
            return "Contar visitas"
        if self.tipos and SO_CONTEUDO.issuperset(self.tipos) or "stylesheet" in self.tipos:
            return "Mostrar imagens e a aparência da página"
        return ""


@cache
def catalogo() -> dict:
    return json.loads(CATALOGO.read_text(encoding="utf-8"))


def pertence(host: str, dominio: str) -> bool:
    return host == dominio or host.endswith("." + dominio)


def reconhecer(url: SplitResult) -> tuple[dict, str] | None:
    """O serviço de um endereço e o trecho do catálogo que combinou. Vale o mais específico."""
    host, caminho = url.hostname or "", url.path or "/"
    if pertence(host, "googletagmanager.com") and CONTA_DE_ANUNCIOS.match(parse_qs(url.query).get("id", [""])[0]):
        return next(s for s in catalogo()["servicos"] if s["nome"] == ANUNCIOS), "googletagmanager.com/gtag/"
    achados = [
        (s, endereco) for s in catalogo()["servicos"] for endereco in s["enderecos"]
        if pertence(host, endereco.split("/")[0]) and caminho.startswith(_caminho(endereco))
    ]
    return max(achados, key=lambda a: (len(_caminho(a[1])), len(a[1])), default=None)


def _caminho(endereco: str) -> str:
    """O caminho de "host/caminho"; "/" quando vale o endereço inteiro."""
    return "/" + endereco.partition("/")[2]


DO_VLIBRAS, DO_SITE = "vlibras", "site"  # quem pediu um arquivo ao jsDelivr


def usos(urls_e_tipos: Iterable[tuple[str, str]]) -> dict[str, dict[str, list[str]]]:
    """Para que o site usou cada endereço. Guarda só o nome do serviço e o tipo do arquivo, sem códigos de conta."""
    achados: dict[str, dict[str, set]] = {}
    for url, tipo in urls_e_tipos:
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.hostname:
            continue
        uso = achados.setdefault(partes.hostname, {"servicos": set(), "tipos": set()})
        uso["tipos"].add(tipo)
        if pertence(partes.hostname, "jsdelivr.net"):
            # O VLibras busca os próprios arquivos no jsDelivr: a TI só pôs no site os outros.
            uso.setdefault("origens", set()).add(DO_VLIBRAS if "vlibras" in partes.path.lower() else DO_SITE)
        if achado := reconhecer(partes):
            uso["servicos"].add(f"{achado[0]['nome']}|{achado[1]}")
    return {host: {k: sorted(v) for k, v in uso.items()} for host, uso in sorted(achados.items())}


def vistos(dados: dict) -> list[Servico]:
    """Os serviços de fora que a auditoria viu, juntando os endereços de cada um."""
    grupos: dict[str, dict] = {}
    de_dentro = []
    rastreadores = [urlsplit(r["url"]) for r in dados.get("rastreadores", []) if not r["proprio"]]
    for host in terceiros(dados):
        uso = dados.get("enderecos", {}).get(host, {})
        nomes = [tuple(x.split("|", 1)) for x in uso.get("servicos", [])]
        # Sem o detalhe dos pedidos, ou num endereço geral como www.google.com, valem os rastreadores ou o endereço inteiro.
        if not uso or (not nomes and geral(host)):
            rastreado = [u for u in rastreadores if u.hostname == host]
            urls = rastreado or [urlsplit(f"https://{host}/")]
            nomes = list(dict.fromkeys((a[0]["nome"], a[1]) for u in urls if (a := reconhecer(u))))
            if not nomes and ((geral(host) and not rastreado) or (not uso and dados.get("enderecos"))):
                de_dentro.append(host)
                continue
        for nome, trecho in nomes or [(chave_do_endereco(host), host)]:
            grupo = grupos.setdefault(nome, {"enderecos": [], "tipos": [], "rastreador": False})
            caminho = trecho.partition("/")[2]
            grupo["enderecos"].append(f"{host}/{caminho}" if caminho else host)
            grupo["tipos"] += uso.get("tipos", [])
            grupo["rastreador"] |= any(u.hostname == host for u in rastreadores)
    if any(geral(h) for h in de_dentro) and any(c["nome"] == "_GRECAPTCHA" for c in dados.get("cookies", [])):
        grupos.setdefault("reCAPTCHA", {"enderecos": [], "tipos": [], "rastreador": False})  # o cookie entrega quem chamou
    for host in de_dentro:
        quem_chamou = _mesma_empresa(host, list(grupos))
        if geral(host) and quem_chamou not in COM_QUADRO:
            quem_chamou = geral(host)
        grupos.setdefault(quem_chamou or chave_do_endereco(host), {"enderecos": [], "tipos": [], "rastreador": False})[
            "enderecos"].append(host)
    entradas = {s["nome"]: s for s in catalogo()["servicos"]}
    return [
        Servico(nome, tuple(dict.fromkeys(g["enderecos"])), entradas.get(nome, {}), tuple(sorted(set(g["tipos"]))), g["rastreador"])
        for nome, g in grupos.items()
    ]


def geral(host: str) -> str | None:
    """O serviço que responde por um endereço geral da empresa, quando nenhum outro combina."""
    return next((s["nome"] for s in catalogo()["servicos"] if any(pertence(host, d) for d in s.get("reserva", ()))), None)


def _mesma_empresa(host: str, nomes: list[str]) -> str | None:
    """O serviço já visto que deve ter chamado este endereço, da mesma empresa."""
    empresa = (buscar_dominio(host) or {}).get("empresa")
    entradas = {s["nome"]: s for s in catalogo()["servicos"]}
    iguais = [n for n in nomes if n in entradas and catalogo()["empresas"][entradas[n]["empresa"]]["nome"] == empresa]
    return min(iguais, key=lambda n: COM_QUADRO.index(n) if n in COM_QUADRO else len(COM_QUADRO), default=None)


def terceiros(dados: dict) -> list[str]:
    return next((i["evidencias"] for i in dados["itens"] if i["id"] == "A7"), [])


def chave_do_endereco(host: str) -> str:
    """Sem serviço no catálogo, junta pelo domínio registrado."""
    return dominio_registravel(host)


# Cookies e informações guardadas no navegador

UM_CODIGO = "Um código, sem significado visível."
IDENTIFICA = "Dados que identificam a pessoa, como nome ou e-mail."
UM_SIM_OU_NAO = "Só a marca de que isso já aconteceu."
A_PREFERENCIA = "A preferência escolhida."
# (parte do nome, categoria, para que serve, o que guarda)
PELO_NOME = tuple((re.compile(padrao, re.I), *resto) for padrao, *resto in (
    (r"^samesite$", NECESSARIO, "Não tem uso: parece sobra de uma configuração do servidor. A TI pode retirar.", "O nome de uma configuração."),
    (r"cache|checksum", NECESSARIO, "Guarda uma cópia de partes da página, para abrir mais rápido.", "Partes da página e a data da cópia."),
    (r"csrf|xsrf|antiforgery|requestverification", NECESSARIO, "Protege os formulários contra envios falsos.", UM_CODIGO),
    (r"consent|lgpd|cookie.?(?:aceit|accept|notice|polic|law|banner)|aceit\w*.?cookie", NECESSARIO,
     "Lembra a resposta ao banner de cookies.", "A resposta dada ao banner."),
    (r"popup|pop.?up|modal|banner|aviso|splash", NECESSARIO, "Lembra que um aviso da página já foi mostrado.", UM_SIM_OU_NAO),
    (r"contrast|font.?size|fonte|acessib|a11y|accessib|zoom", "funcionalidade", "Lembra o ajuste de acessibilidade escolhido.", A_PREFERENCIA),
    (r"(?:^|[^a-z])(?:lang|language|idioma|locale)(?:$|[^a-z])|googtrans", "funcionalidade", "Lembra o idioma escolhido.", A_PREFERENCIA),
    (r"theme|tema(?:$|[^a-z])|dark.?mode", "funcionalidade", "Lembra a aparência escolhida.", A_PREFERENCIA),
    (r"sess(?:ion|ao|id)|^sid$", NECESSARIO, "Mantém a visita aberta enquanto a pessoa navega.", UM_CODIGO),
    (r"analytic|visit(?:or|as|ante)|pageview|contador|statist", DESEMPENHO, "Conta visitas.", "Um código do visitante ou a quantidade de visitas."),
    (r"share|facebook|twitter|insta", PUBLICIDADE, "Serve para o conteúdo de redes sociais.", UM_CODIGO),
))


def descrever_cookie(cookie: dict) -> dict:
    """O que se sabe de um cookie: categoria, finalidade, dados e fonte. Campo ausente: não se sabe.

    "certa": a finalidade vem de uma página do fabricante, já conferida. "pelo_nome": a base é só o nome do cookie.
    """
    conhecido = {k: v for k, v in (buscar_cookie(cookie) or {}).items() if v and k in ("finalidade", "dados", "fonte", "sugestao")}
    if "sugestao" in conhecido:
        conhecido["categoria"] = conhecido.pop("sugestao")
    if "finalidade" in conhecido:
        conhecido["certa"] = True
    return descrever_nome(cookie["nome"], so_catalogo=bool(conhecido)) | conhecido


def descrever_nome(nome: str, so_catalogo: bool = False) -> dict:
    """O catálogo ou, sem ele, a pista do nome. Serve também para o armazenamento local."""
    nosso = next((c for c in catalogo()["cookies"] if fnmatchcase(nome.lower(), c["nome"].lower())), None)
    if nosso:
        return {k: nosso[k] for k in ("categoria", "finalidade", "dados", "fonte") if nosso[k]}
    if so_catalogo:
        return {}
    for padrao, categoria, finalidade, dados in PELO_NOME:
        if padrao.search(nome):
            return {"categoria": categoria, "finalidade": finalidade, "dados": dados, "pelo_nome": True}
    return {}
