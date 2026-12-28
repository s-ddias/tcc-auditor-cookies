"""Lê a política que o site já publica e sugere respostas para os quesitos D, por regras fixas.

Só entra o que dá para verificar de forma objetiva (decisão da Sabrina, 19/12/2026): se ela existe, fala
de cookies e está em português (D1 e D2), se diz o prazo (D4) e se cita as empresas e os cookies vistos na
visita (D5 e D9). Dizer se o texto está bom depende de uma pessoa. Toda resposta vem com o trecho que a
sustenta. Nenhum texto sai do computador, e só os trechos ficam guardados.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from bs4 import BeautifulSoup

from ..servicos import vistos
from .busca import MARCA_DE_FORA, separar_linhas, simples

CERTO, CORRIGIR, ANALISAR, A_MAO, NAO_SE_APLICA = "certo", "corrigir", "analisar", "a_mao", "nao_se_aplica"
QUESITOS = ("D1", "D2", "D4", "D5", "D9")  # na tela, o D2 entra no D1, e o D9, no D5: ver juntar_respostas
LIDA, PDF, NAO_ABRIU = "lida", "pdf", "nao_abriu"
MAXIMO_DE_TRECHOS, TAMANHO_DO_TRECHO = 4, 320
DEPOIS_DE_COOKIE = 2  # frases seguintes que ainda contam como sendo sobre cookies

# O que não é texto da política: aviso de cookies, leitor de tela, tradutor de Libras.
FORA = re.compile(r"cookie|consent|lgpd|gdpr|privacy|rybena|handtalk|hand-talk|\bht-|vlibras|vw-|leitor|acessib", re.I)
PDF_DENTRO = re.compile(r"<(?:iframe|embed|object)\b[^>]*\.pdf", re.I)
POUCO_TEXTO = 150  # palavras. Com mais do que isso, o bloco pode ser a própria política

FIM_DE_FRASE = re.compile(r"(?<=[.!?;])\s+(?=[\"“(]?[A-ZÀ-Ý])")
PALAVRA_SEM_FIM = re.compile(r"(?<!\S)(?!https?://)\S{60,}")
PALAVRAS_COLADAS = re.compile(r"[a-zà-ÿ][A-ZÀ-Ý]")  # "informaçãoDiário OficialOuvidoria": é menu
PORTUGUES = set("de a o que e do da em um para com nao uma os no se na por mais as dos como mas ao das seu sua ou quando".split())
INGLES = set("the of and to in is you that it for on are with as they be at this have from or by we your".split())
PRAZO = re.compile(r"\b\d+\s*(?:\([a-z ]+\)\s*)?(?:dias?|mes(?:es)?|anos?|horas?|minutos?|semanas?)\b")
IDADE = re.compile(r"\bidade\b|menor(?:es)? de|crianca|adolescente")
GUARDAR = re.compile(r"\b(?:armazen|guard|mantid|conserv|ret(?:id|enc)|elimin|exclu)")
PARTILHA = re.compile(r"compartilh|terceiros?\b|parceir")
NOME_COMUM = {"governo", "ministerio", "meta", "hand"}  # começo de nome de empresa que também é palavra qualquer
NAVEGADORES = re.compile(r"google chrome|microsoft edge|https?://\S+")

SEM_POLITICA = "Não achamos uma política para ler. Abra o site e olhe."
SEM_COOKIES = "As páginas que lemos não falam de cookies."
SO_PDF = "A política está em PDF, que a ferramenta não lê. Abra e olhe."
NAO_LIDA = "Não conseguimos abrir a política. Abra e olhe."
FALTOU_LER = " Há um documento que não conseguimos ler: confira nele também."


@dataclass(frozen=True)
class Frase:
    texto: str
    onde: str
    de_cookies: bool  # fala de cookies ou vem logo depois: a finalidade geral do site não vale para eles

    @property
    def simples(self) -> str:
        return simples(self.texto)


@dataclass(frozen=True)
class Resposta:
    resultado: str
    visto: str
    trechos: tuple[Frase, ...] = ()
    faltam: tuple[str, ...] = ()


def ler_politica(paginas: list[dict], dados: dict) -> dict:
    """paginas: {"endereco", "titulo", "situacao", "html"}, as que o site liga como política ou LGPD."""
    frases, conferidas = [], []
    for p in paginas:
        dela = separar_frases(p["html"], p["endereco"], p["titulo"]) if p["situacao"] == LIDA else []
        frases += dela
        conferidas.append(p if dela or p["situacao"] != LIDA else p | {"situacao": NAO_ABRIU})  # abriu, mas sem texto
    paginas = conferidas
    respostas = _responder(frases, dados) if frases else _sem_texto(paginas)
    if frases and any(p["situacao"] != LIDA or PDF_DENTRO.search(p["html"]) for p in paginas):
        respostas = {id_: _com_ressalva(id_, r) for id_, r in respostas.items()}
    return {
        "paginas": [{c: p[c] for c in ("endereco", "titulo", "situacao")} for p in paginas],
        "respostas": {id_: {"resultado": r.resultado, "visto": r.visto, "trechos": _cortar(r.trechos), "faltam": list(r.faltam)}
                      for id_, r in respostas.items()},
    }


def _sem_texto(paginas: list[dict]) -> dict[str, Resposta]:
    visto = SEM_POLITICA if not paginas else SO_PDF if all(p["situacao"] == PDF for p in paginas) else NAO_LIDA
    return {id_: Resposta(A_MAO, visto) for id_ in QUESITOS}


def _com_ressalva(id_: str, r: Resposta) -> Resposta:
    """Dizer que algo falta exige ter lido tudo. No D2, "Não se aplica" também diz: falta falar de cookies."""
    falta = r.resultado == CORRIGIR or id_ == "D2" and r.resultado == NAO_SE_APLICA
    return replace(r, resultado=ANALISAR, visto=r.visto + FALTOU_LER) if falta else r


def _cortar(trechos: Iterable[Frase]) -> list[dict]:
    unicos = {t.texto: t for t in trechos}
    return [{"texto": texto if len(texto) <= TAMANHO_DO_TRECHO else texto[:TAMANHO_DO_TRECHO].rsplit(" ", 1)[0] + "…", "onde": t.onde}
            for texto, t in list(unicos.items())[:MAXIMO_DE_TRECHOS]]


# Do HTML às frases


def separar_frases(html: str, onde: str, titulo: str = "") -> list[Frase]:
    pagina = BeautifulSoup(html, "html.parser")
    _tirar_o_que_nao_e_da_politica(pagina)
    das_tabelas = _juntar_celulas(pagina)
    frases = [f for linha in separar_linhas(pagina) for f in ([linha] if linha in das_tabelas else FIM_DE_FRASE.split(linha))
              if f.strip() and not PALAVRA_SEM_FIM.search(f) and len(PALAVRAS_COLADAS.findall(f)) < 3]
    nome = simples(f"{titulo} {onde}")
    citam = sum("cookie" in simples(f) for f in frases)
    # O título promete, e o texto confirma: há "política de cookies" que só fala do cadastro no portal.
    so_de_cookies = "cookie" in nome and "privacidade" not in nome and citam >= len(frases) / 10
    perto = {j for i, f in enumerate(frases) if "cookie" in simples(f) for j in range(i, i + 1 + DEPOIS_DE_COOKIE)}
    return [Frase(f, onde, so_de_cookies or i in perto or f in das_tabelas) for i, f in enumerate(frases)]


def _tirar_o_que_nao_e_da_politica(pagina: BeautifulSoup) -> None:
    for sobra in pagina(["script", "style", "noscript", "template", "nav", "header", "footer"]):
        sobra.decompose()
    for e in pagina.find_all(True):
        if e.decomposed or e.name in ("html", "body", "main", "article"):
            continue
        nomes = " ".join([e.get("id") or "", *(e.get("class") or [])])
        escondido = re.search(r"display:\s*none", e.get("style") or "")
        if e.has_attr(MARCA_DE_FORA) or escondido or FORA.search(nomes) and len(e.get_text(" ").split()) < POUCO_TEXTO:
            e.decompose()
    for lista in pagina(["ul", "ol"]):
        if not lista.decomposed and len(links := lista("a")) >= 4:
            # Lista em que quase tudo é link: é menu.
            if sum(len(a.get_text()) for a in links) > 0.8 * len(lista.get_text()):
                lista.decompose()


def _juntar_celulas(pagina: BeautifulSoup) -> set[str]:
    """Nas tabelas de cookies, a linha inteira é uma informação só: nome, finalidade e prazo."""
    linhas = set()
    for tabela in pagina("table"):
        if tabela.find("table") or "cookie" not in simples(tabela.get_text(" ")):
            continue  # há página que usa tabela só para arrumar a tela
        for linha in tabela("tr"):
            texto = " | ".join(x for c in linha(["td", "th"]) if (x := " ".join(c.get_text(" ").split())))
            if texto and len(texto) < 600:
                linha.clear()
                linha.append(pagina.new_string(texto))
                linhas.add(texto)
    return linhas


# As regras


def _responder(frases: list[Frase], dados: dict) -> dict[str, Resposta]:
    citam = [f for f in frases if "cookie" in f.simples]
    fala = sum(len(re.findall(r"\bcookies?\b", f.simples)) for f in citam) >= 2
    return {
        "D1": Resposta(CERTO, "Sim, e ela fala de cookies.", tuple(sorted(citam, key=_e_titulo)[:2])) if fala
        else Resposta(ANALISAR, SEM_COOKIES, tuple(citam)),
        "D2": _idioma(frases, citam, fala),
        "D4": _prazo(frases, fala),
        "D5": _com_quem(frases, dados),
        "D9": _cookies_citados(frases, dados),
    }


def _idioma(frases: list[Frase], citam: list[Frase], fala: bool) -> Resposta:
    palavras = " ".join(f.simples for f in frases).split()
    portugues, ingles = (sum(p in comuns for p in palavras) for comuns in (PORTUGUES, INGLES))
    if max(portugues, ingles) < 10:
        return Resposta(A_MAO, "A página tem pouco texto para dizer o idioma. Abra e olhe.")
    if ingles > portugues:
        return Resposta(CORRIGIR, "O texto parece estar em outro idioma.", tuple(frases[:2]))
    if not citam:  # questão 62, decidida em 19/12/2026: sem política de cookies, não há idioma para avaliar (ver D1)
        return Resposta(NAO_SE_APLICA, "A página está em português, mas não fala de cookies.")
    if not fala:
        return Resposta(ANALISAR, "A página está em português, mas só cita cookies uma vez. Veja se isso basta como política.", tuple(citam))
    return Resposta(CERTO, "A política está em português.")


def _e_titulo(frase: Frase) -> bool:
    return len(frase.texto.split()) < 6


def _prazo(frases: list[Frase], fala: bool) -> Resposta:
    com_prazo = [f for f in frases if PRAZO.search(f.simples) and not IDADE.search(f.simples)]
    if dos_cookies := [f for f in com_prazo if f.de_cookies and fala]:
        return Resposta(CERTO, "A política traz um prazo perto do texto sobre cookies.", tuple(dos_cookies))
    if dos_dados := [f for f in com_prazo if GUARDAR.search(f.simples)]:
        return Resposta(ANALISAR, "Há um prazo, mas não parece ser dos cookies.", tuple(dos_dados))
    return Resposta(CORRIGIR, "Não achamos por quanto tempo os cookies ou os dados ficam guardados.")


def _com_quem(frases: list[Frase], dados: dict) -> Resposta:
    partilha = [f for f in frases if PARTILHA.search(f.simples)]
    empresas = _empresas_vistas(dados)
    if not empresas:
        return Resposta(NAO_SE_APLICA, "Não vimos empresa conhecida recebendo dados nesta visita.")
    onde = {empresa: next((f for f in frases if _cita(f, nomes)), None) for empresa, nomes in empresas.items()}
    citadas, faltam = [e for e, f in onde.items() if f], [e for e, f in onde.items() if not f]
    trechos = tuple(f for f in onde.values() if f)
    if not faltam:
        return Resposta(CERTO, f"A política cita quem vimos receber dados: {', '.join(citadas)}.", trechos)
    if citadas:
        return Resposta(ANALISAR, f"A política cita {', '.join(citadas)}, mas não cita {', '.join(faltam)}.", trechos)
    return Resposta(CORRIGIR, f"Não cita quem vimos receber dados: {', '.join(faltam)}.", tuple(partilha))


def _empresas_vistas(dados: dict) -> dict[str, set[str]]:
    """As empresas do catálogo que receberam dados na visita: {como mostrar: nomes que uma política costuma usar}."""
    servicos: dict[str, list[str]] = {}
    for servico in vistos(dados):
        if servico.conhecido and servico.empresa:
            servicos.setdefault(servico.empresa, []).append(servico.chave)
    saida = {}
    for empresa, chaves in servicos.items():
        marca = re.match(r"\w+", empresa)[0]
        nomes = {simples(chave) for chave in chaves} | ({simples(marca)} - NOME_COMUM)
        # "Google", e não "Google Fonts": a política costuma citar a empresa, e não cada serviço.
        saida[marca if simples(marca) not in NOME_COMUM and (len(chaves) > 1 or marca in chaves[0]) else " e ".join(chaves)] = nomes
    return saida


def _cita(frase: Frase, nomes: set[str]) -> bool:
    texto = NAVEGADORES.sub(" ", frase.simples)  # "Google Chrome" é o navegador, e não quem recebe dados
    return any(re.search(rf"(?<![\w/-]){re.escape(n)}(?![\w/-])", texto) for n in nomes)


def _cookies_citados(frases: list[Frase], dados: dict) -> Resposta:
    nomes = list(dict.fromkeys(c["nome"] for c in dados["cookies"] if c["situacao"] == "gravado"))
    if not nomes:
        return Resposta(NAO_SE_APLICA, "Nenhum cookie foi gravado nesta visita.")
    onde = {nome: next((f for f in frases if _cita_cookie(f, nome)), None) for nome in nomes}
    faltam = [nome for nome, f in onde.items() if not f]
    trechos = tuple(f for f in onde.values() if f)
    if not faltam:
        return Resposta(CERTO, "A política cita todos os cookies que vimos.", trechos)
    citados = len(nomes) - len(faltam)
    visto = f"Cita {citados} dos {len(nomes)} cookies que vimos." if citados else (
        f"Não cita nenhum dos {len(nomes)} cookies que vimos." if len(nomes) > 1 else f"Não cita o cookie que vimos: {nomes[0]}.")
    return Resposta(ANALISAR, visto, trechos, tuple(faltam) if len(nomes) > 1 else ())


def _cita_cookie(frase: Frase, nome: str) -> bool:
    if nome.startswith("_ga_"):  # o final é o código da conta, e a política costuma escrever _ga_<código>
        return "_ga_" in frase.texto
    return bool(re.search(rf"(?<!\w){re.escape(nome)}(?!\w)", frase.texto))


# De cinco leituras a três quesitos


def juntar_respostas(publicada: dict) -> dict[str, dict]:
    """O que vai para a tela. Na leitura, "corrigir" quer dizer que não achamos. Como um texto pode dizer o mesmo
    de outro jeito, o que falta sai "Analisar" (19/12/2026). Na pesquisa, conferida por uma pessoa, continua sendo falha."""
    lidas = publicada.get("respostas") or {}
    juntas = {"D1": _existe_e_fala(lidas.get("D1"), lidas.get("D2")), "D4": lidas.get("D4"),
              "D5": _cita_quem_e_o_que(lidas.get("D5"), lidas.get("D9"))}
    return {id_: r | {"resultado": ANALISAR} if id_ != "D1" and r["resultado"] == CORRIGIR else r for id_, r in juntas.items() if r}


def _trechos(*partes: dict) -> list[dict]:
    return list({t["texto"]: t for r in partes for t in r["trechos"]}.values())[:MAXIMO_DE_TRECHOS]


def _existe_e_fala(fala: dict | None, idioma: dict | None) -> dict | None:
    if not fala or not idioma or fala["resultado"] == A_MAO:
        return fala
    if idioma["resultado"] == A_MAO:
        return fala | {"resultado": ANALISAR, "visto": f"{fala['visto']} {idioma['visto']}"}
    if fala["resultado"] == idioma["resultado"] == CERTO:
        return fala | {"visto": "Sim: ela existe, fala de cookies e está em português."}
    # Em português, mas sem falar de cookies: o que falta é a política de cookies.
    resultado = ANALISAR if idioma["resultado"] in (NAO_SE_APLICA, CERTO) else idioma["resultado"]
    return idioma | {"resultado": resultado, "trechos": _trechos(fala, idioma)}


def _cita_quem_e_o_que(empresas: dict | None, cookies: dict | None) -> dict | None:
    partes = [r for r in (empresas, cookies) if r and r["resultado"] != NAO_SE_APLICA]
    if not partes:
        return {"resultado": NAO_SE_APLICA, "visto": "Não vimos cookies nem empresas conhecidas nesta visita.", "trechos": [],
                "faltam": []} if empresas or cookies else None
    resultados = {r["resultado"] for r in partes}
    return {
        "resultado": resultados.pop() if len(resultados) == 1 else ANALISAR,
        "visto": " ".join(dict.fromkeys(r["visto"] for r in partes)),
        "trechos": _trechos(*partes),
        "faltam": [f for r in partes for f in r["faltam"]],
    }
