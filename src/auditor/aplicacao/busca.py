"""Procura no próprio site o que a política precisa dizer: órgão, encarregado, canais e políticas.

Lê a página que a visita já salvou e até cinco páginas de privacidade do mesmo
site, uma de cada vez e só se o robots.txt permitir. Tudo vira sugestão, com o
endereço de onde saiu: quem confirma é a pessoa.
"""

import re
import ssl
import sys
import threading
import unicodedata
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from functools import cache
from http.client import HTTPException
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from ..coletor import ColetaCancelada
from ..normalizador import dominio_registravel
from ..politicas import PISTAS, escolher_links
from ..robots import conferir_robots
from .navegador import abrir_contextos

MAXIMO_DE_PAGINAS = 5  # como na pesquisa
TEMPO_LIMITE = 15
TAMANHO_MAXIMO = 3 * 1024 * 1024
ESPERA_MAXIMA = 6  # segundos
MARCA_DE_FORA = "data-fora-da-pagina"
# O aviso de cookies e os botões de acessibilidade ficam presos à tela, por cima do texto.
JS_MARCAR_O_QUE_FLUTUA = """marca => {
  const inteiro = document.body.innerText.length;
  for (const e of document.body.querySelectorAll('*'))
    if (getComputedStyle(e).position === 'fixed' && e.innerText?.length < inteiro / 2) e.setAttribute(marca, '');
}"""
INTERVALO = 1  # segundos entre uma página e outra, para não pesar no site

NOME = re.compile(
    r"(?:[A-ZÀ-Ý][a-zà-ÿ]+|[A-ZÀ-Ý]{2,})(?:[ \t]+(?:d[aeo]s?|D[AEO]S?|e|E|[A-ZÀ-Ý]\.|[A-ZÀ-Ý][a-zà-ÿ]+|[A-ZÀ-Ý]{2,})){1,7}")
# Palavras com inicial maiúscula que não fazem parte de nome de gente.
NAO_E_NOME = set(
    "acesso administracao administrativo agencia anpd aqui artigo autoridade avenida brasil camara canal centro chefe cidadao cidade "
    "comite conforme contato controlador controladoria cookies coordenador coordenadoria cpf dados data decreto departamento "
    "diario diretor direitos dpo email encarregada encarregado endereco entre estado estadual estrutura executivo fale federal "
    "fone geral gestao gestor governo horario identidade informacao informacoes inicio instrucao lei lgpd mail mapa menu "
    "ministerio municipal municipio nacional nome norma noticias officer oficial ouvidor ouvidoria paulo pela pelo pessoais "
    "pessoal poder politica portal portaria praca prefeito prefeitura privacidade privacy procurador procuradoria protecao "
    "protection publica publicas publico quem registre responsabilidade responsavel rua sao secretaria secretario seguranca "
    "servico servicos site sobre solicite suplente tecnologia telefone termo termos titular titulares transparencia tratamento "
    "uso voltar whatsapp".split())
ENCARREGADO = re.compile(r"\bencarregad[oa]\b|\bDPO\b|data protection officer", re.I)
ROTULO_DO_NOME = re.compile(r"^(?:o |a )?(?:nome(?: completo)?(?: d[oa] encarregad[oa])?|titular|encarregad[oa][^:]{0,90})\s*:\s*", re.I)
APRESENTACAO = re.compile(
    r"encarregad[oa][^.:]{0,90}?(?:\bé\b|:|,|[-–—])\s*(?:[oa]\s+)?(?:sr\.?ª?|sra\.?|servidora?|senhora?|dr\.?ª?|dra\.?)?\s*", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TELEFONE = re.compile(r"\(\s?\d{2}\s?\)\s?\d{4,5}[-. ]?\d{4}\b")
CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}\s?/\s?\d{4}-\d{2}\b")
CEP = re.compile(r"\b\d{2}\.?\d{3}-\d{3}\b")
LOGRADOURO = re.compile(
    r"(?:\b(?:Rua|Avenida|Praça|Rodovia|Travessa|Alameda|Largo|Estrada|Viela|Parque)\b|\b(?:R|Av|Pça|Pç|Rod)\.)\s*[A-ZÀ-Ý0-9]", re.I)
PREFEITURA = re.compile(
    r"\bPrefeitura(?: Municipal)?(?: d[ao] (?:Município|Cidade|Estância(?: Turística| Climática| Balneária| Hidromineral)?))?"
    r" d[aeo]s? ([A-ZÀ-Ý][\wÀ-ÿ'’-]*(?: (?:d[aeo]s?|[A-ZÀ-Ý][\wÀ-ÿ'’-]*)){0,5})")
CONTATO_GERAL = re.compile(r"^(?:atendimento|contato|falecom|faleconosco|gabinete|ouvidoria\w*|prefeitura\w*|relacionamento|sac)@", re.I)
# Do mais ao menos próprio para um pedido sobre dados pessoais.
CANAIS = (
    ("Pedido sobre dados pessoais", re.compile(
        r"(?:requisic|solicita|requer|pedido|formulario)\w*.{0,40}(?:titular|lgpd|dados pessoais)|direitos? do titular")),
    ("Ouvidoria", re.compile(r"\bouvidoria\b")),
    ("e-SIC ou Fala.BR", re.compile(r"\be-?sic\b|\bfala ?br\b|falabr")),
    ("Fale conosco", re.compile(r"\bfale conosco\b|\bcontatos?\b")),
)

Links = list[tuple[str, str]]


def procurar(
    html: str, links: Links, endereco: str, agente: str, cancelar: threading.Event, baixar: Callable[[str, str], str] | None = None
) -> dict:
    """Devolve {"valores": {campo: {"valor", "onde"}}, "canais": [{"nome", "endereco"}], "paginas": as que politica_publicada.py lê}."""
    linhas = separar_linhas(html)
    do_site = do_orgao(linhas, _titulo(html), urlsplit(endereco).hostname or "")
    valores = {campo: {"valor": valor, "onde": endereco} for campo, valor in do_site.items()}
    todos, politicas = list(links), escolher_links(links, endereco)
    achados, paginas = {}, []
    vistas, fila = {endereco.rstrip("/")}, list(politicas)
    if pagina := encarregado(linhas):
        achados = pagina, endereco
    while fila and len(paginas) < MAXIMO_DE_PAGINAS:
        nome, url = fila.pop(0)
        if url.rstrip("/") in vistas:
            continue
        vistas.add(url.rstrip("/"))
        paginas.append({"endereco": url, "titulo": nome, "situacao": "pdf", "html": ""})
        if urlsplit(url).path.lower().endswith(".pdf"):
            continue
        if cancelar.wait(INTERVALO):
            raise ColetaCancelada
        texto = (baixar or baixar_pagina)(url, agente)
        paginas[-1] |= {"situacao": "lida" if texto else "nao_abriu", "html": texto}
        if not texto:
            continue
        if not achados and (pagina := encarregado(separar_linhas(texto))):
            achados = pagina, url
        novos = _links(texto, url)
        todos += novos
        # Às vezes o primeiro link é só um índice das políticas. A página do encarregado só interessa se ele ainda não apareceu.
        fila += [(t, u) for t, u in escolher_links(novos, url) if not achados or e_politica(t, u)]
        fila.sort(key=lambda x: not e_politica(*x))
    if achados:
        valores |= {campo: {"valor": valor, "onde": achados[1]} for campo, valor in achados[0].items()}
    for campo, palavra in (("privacidade.endereco", "privacidade"), ("politica.endereco", "cookies")):
        if url := _politica(politicas, palavra):
            valores[campo] = {"valor": url, "onde": endereco}
    return {"valores": valores, "canais": canais(todos, endereco), "paginas": paginas}


def e_politica(texto: str, url: str) -> bool:
    """Política de cookies ou de privacidade, e não uma página qualquer sobre a LGPD."""
    alvo = simples(f"{texto} | {re.sub(r'[-_/.+]', ' ', unquote(urlsplit(url).path))}")
    return any(pista.search(alvo) for _, pista in PISTAS[:2])


def baixar_pagina(url: str, agente: str) -> str:
    """O HTML da página, ou vazio: não achar é normal, e a pessoa preenche."""
    return _baixar(url, agente) if conferir_robots(url).permitido else ""


@contextmanager
def leitor(cancelar: threading.Event) -> Iterator[Callable[[str, str], str]]:
    """Abre as páginas no navegador, porque há política montada por programa. Sem ele, baixa só o que o servidor entrega."""
    with ExitStack() as abertos:
        @cache  # só abre o navegador se houver o que ler, e uma vez só
        def janela():
            try:
                pagina = abertos.enter_context(abrir_contextos())().new_page()
                pagina.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "media", "font") else r.continue_())
                return pagina
            except Exception as erro:
                print(f"As políticas serão lidas sem o navegador: {erro!r}", file=sys.stderr)

        def ler(url: str, agente: str) -> str:
            if not conferir_robots(url).permitido:
                return ""
            texto = _abrir_no_navegador(janela(), url, cancelar) if janela() else None
            return _baixar(url, agente) if texto is None else texto
        yield ler


def _abrir_no_navegador(pagina, url: str, cancelar: threading.Event) -> str | None:
    """Vazio: o site não mostrou a página. None: o navegador falhou, e vale tentar de outro jeito."""
    try:
        resposta = pagina.goto(url, wait_until="domcontentloaded", timeout=30_000)
        # O Chrome abre um PDF em um leitor próprio, que parece uma página vazia.
        if not resposta or not resposta.ok or not _mesmo_site(pagina.url, url) or "html" not in resposta.headers.get("content-type", "html"):
            return ""
        antes = -1
        for _ in range(ESPERA_MAXIMA):  # até o texto parar de crescer
            if cancelar.is_set():
                raise ColetaCancelada
            pagina.wait_for_timeout(1000)
            agora = pagina.evaluate("document.body?.innerText.length ?? 0")
            if agora == antes and agora > 500:
                break
            antes = agora
        pagina.evaluate(JS_MARCAR_O_QUE_FLUTUA, MARCA_DE_FORA)
        return pagina.content()[:TAMANHO_MAXIMO]
    except ColetaCancelada:
        raise
    except Exception as erro:
        # Erro com a página vazia: o site respondeu, e a resposta foi não.
        return "" if "ERR_HTTP_RESPONSE_CODE_FAILURE" in str(erro) else None


def _mesmo_site(url: str, outra: str) -> bool:
    return dominio_registravel(urlsplit(url).hostname or "") == dominio_registravel(urlsplit(outra).hostname or "")


def _baixar(url: str, agente: str) -> str:
    pedido = urllib.request.Request(url, headers={"User-Agent": agente, "Accept-Language": "pt-BR"})
    contexto = ssl.create_default_context()
    contexto.set_ciphers("DEFAULT")  # cifras antigas que os navegadores ainda aceitam, como em robots.py
    try:
        with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE, context=contexto) as resposta:
            if not _mesmo_site(resposta.url, url) or "html" not in resposta.headers.get("Content-Type", "").lower():
                return ""
            return str(BeautifulSoup(resposta.read(TAMANHO_MAXIMO), "html.parser", from_encoding=resposta.headers.get_content_charset()))
    except (OSError, ValueError, HTTPException):
        return ""


# Encarregado


def encarregado(linhas: list[str]) -> dict[str, str]:
    """Nome e contato, se a página disser. Sem nome, não sugere nada: o contato poderia ser de outra pessoa."""
    for i, linha in enumerate(linhas):
        if not (citado := ENCARREGADO.search(linha)):
            continue
        for j, trecho in enumerate((linha[citado.start():], *linhas[i + 1 : i + 8])):
            nome = _nome(trecho, na_frase=j == 0)
            if not nome:
                continue
            # Um nome solto só vale logo depois do título; mais longe, precisa estar escrito "Nome:".
            if j > 3 and not ROTULO_DO_NOME.match(trecho):
                continue
            perto = " ".join(linhas[i : i + 25])
            depois = perto[max(perto.find(nome), 0):][:900]
            contato = _primeiro(EMAIL, depois) or _primeiro(EMAIL, " ".join(linhas[max(i - 6, 0) : i])) or _primeiro(TELEFONE, depois)
            return {"encarregado.nome": _capitalizar(nome)} | ({"encarregado.contato": contato} if contato else {})
    return {}


def _nome(trecho: str, na_frase: bool) -> str:
    if na_frase:
        for apresentado in APRESENTACAO.finditer(trecho):
            if nome := _comeca_com_nome(trecho[apresentado.end():]):
                return nome
        return ""
    return _comeca_com_nome(ROTULO_DO_NOME.sub("", trecho))


def _comeca_com_nome(texto: str) -> str:
    if not (achado := NOME.match(texto.strip())):
        return ""
    palavras = achado[0].split()
    for n, palavra in enumerate(palavras):
        if simples(palavra) in NAO_E_NOME:
            palavras = palavras[:n]
            break
    while palavras and simples(palavras[-1]) in {"da", "de", "do", "das", "dos", "e"}:
        palavras.pop()
    return " ".join(palavras) if len([p for p in palavras if len(p) > 2]) >= 2 else ""


def _capitalizar(nome: str) -> str:
    if not nome.isupper():
        return nome
    return " ".join(p.lower() if p.lower() in {"da", "de", "do", "das", "dos", "e"} else p.capitalize() for p in nome.split())


# Órgão


def do_orgao(linhas: list[str], titulo: str, host: str) -> dict[str, str]:
    texto = "\n".join(linhas)
    achados = {
        "orgao.nome": _nome_do_orgao(titulo + "\n" + texto, host),
        "orgao.endereco": _endereco_do_orgao(linhas),
        "orgao.cnpj": next((re.sub(r"\s", "", m[0]) for m in CNPJ.finditer(texto) if cnpj_valido(m[0])), ""),
        "orgao.contato": _contato_do_orgao(linhas),
    }
    return {campo: valor for campo, valor in achados.items() if valor}


def _nome_do_orgao(texto: str, host: str) -> str:
    """O nome mais repetido, até onde a cidade combina com o endereço: o menu costuma vir colado no nome."""
    nomes = Counter()
    for achado in PREFEITURA.finditer(texto):
        inicio, palavras = achado[0][: achado.start(1) - achado.start()], achado[1].split()
        certo = next((n for n in range(len(palavras), 0, -1) if re.sub(r"\W", "", simples(" ".join(palavras[:n]))) in host.replace("-", "")), 0)
        if certo:
            nomes[inicio + " ".join(palavras[:certo])] += 1
    return max(nomes, key=lambda n: (nomes[n], len(n))) if nomes else ""


def _endereco_do_orgao(linhas: list[str]) -> str:
    """A linha com CEP e a da rua, que às vezes vêm separadas."""
    for i, linha in enumerate(linhas):
        if not CEP.search(linha):
            continue
        for j in range(i, max(i - 5, -1), -1):
            if rua := LOGRADOURO.search(linhas[j]):
                inteiro = ", ".join(x.strip(" ,-–|") for x in (linhas[j][rua.start():], *linhas[j + 1 : i + 1]))
                fim = CEP.search(inteiro)
                return inteiro[: fim.end()] if fim and len(inteiro) < 260 else ""
    return ""


def _contato_do_orgao(linhas: list[str]) -> str:
    # O rodapé costuma ter o contato geral: procura de baixo para cima.
    telefone = next((t for x in reversed(linhas) if (t := _primeiro(TELEFONE, x))), "")
    email = next((e for x in reversed(linhas) if (e := _primeiro(EMAIL, x)) and CONTATO_GERAL.match(e)), "")
    return ", ".join(filter(None, (telefone, email)))


def cnpj_valido(texto: str) -> bool:
    n = [int(d) for d in re.sub(r"\D", "", texto)]
    if len(n) != 14 or len(set(n)) == 1:
        return False
    for tamanho in (12, 13):
        pesos = [*range(tamanho - 7, 1, -1), *range(9, 1, -1)]
        resto = sum(a * b for a, b in zip(n, pesos)) % 11
        if n[tamanho] != (0 if resto < 2 else 11 - resto):
            return False
    return True


# Links


def canais(links: Links, pagina: str) -> list[dict[str, str]]:
    """O primeiro link de cada tipo de atendimento."""
    achados = {}
    for texto, href in links:
        url = urljoin(pagina, href)
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or url.split("#")[0].rstrip("/") == pagina.rstrip("/") or "/noticia" in partes.path:
            continue
        alvo = f"{simples(texto)} | {simples(re.sub(r'[-_/.+]', ' ', partes.path))} | {partes.hostname}"
        for nome, pista in CANAIS:
            if pista.search(alvo):
                achados.setdefault(nome, url)
                break
    return [{"nome": nome, "endereco": achados[nome]} for nome, _ in CANAIS if nome in achados]


def _politica(politicas: Links, palavra: str) -> str:
    """Só um link que se apresente assim: a página geral da LGPD não é a política."""
    return next((url for texto, url in politicas if palavra in simples(texto) or palavra in simples(url)), "")


def _links(html: str, pagina: str) -> Links:
    return [(" ".join(a.get_text(" ").split())[:120], urljoin(pagina, a["href"]))
            for a in BeautifulSoup(html, "html.parser").select("a[href]")]


# Texto


def _titulo(html: str) -> str:
    achado = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    return BeautifulSoup(achado[1], "html.parser").get_text() if achado else ""


def separar_linhas(html: str | BeautifulSoup) -> list[str]:
    pagina = BeautifulSoup(html, "html.parser") if isinstance(html, str) else html
    for sobra in pagina(["script", "style", "noscript", "template", "svg", "select"]):
        sobra.decompose()
    # Só um bloco quebra a linha: "<b>Nome:</b> Fulana" continua junto.
    for bloco in pagina(["p", "div", "li", "br", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section", "footer", "address", "dt", "dd"]):
        bloco.insert_before("\n")
        bloco.append("\n")
    return [x for linha in pagina.get_text().replace("\xa0", " ").split("\n") if (x := " ".join(linha.split()))]


def _primeiro(padrao: re.Pattern, texto: str) -> str:
    achado = padrao.search(texto)
    return achado[0] if achado else ""


def simples(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())
