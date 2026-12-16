"""Procura o banner de cookies no source.html salvo pelo WEC.

Parte dos botões: acha "Aceitar", "Recusar" ou "Configurar" dentro de um bloco
que fala de cookies. Só aponta indícios, para uma pessoa conferir na captura.

Não enxerga banners dentro de iframe ou shadow DOM, nem elementos escondidos
por folha de estilo (só os escondidos no próprio elemento).
"""

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

from bs4 import BeautifulSoup, Tag

PLATAFORMAS = Path(__file__).parents[2] / "dados" / "plataformas-banner.json"

# Um bloco maior que isso é a própria página, não um banner.
TAMANHO_MAXIMO = 3000
TAMANHO_MAXIMO_BOTAO = 60
# O painel de preferências explica cada categoria: é maior que o banner.
TAMANHO_MAXIMO_PAINEL = 10_000

SELETOR_BOTOES = "button, a, [role=button], input[type=button], input[type=submit]"
# Alguns sites fazem o botão com um bloco comum, reconhecível só pela classe
# ou pelo cursor de clique.
SELETOR_BOTOES_IMPROVISADOS = ", ".join(
    f"{tag}[{marca}]"
    for tag in ("div", "span")
    for marca in ("class*=btn", "class*=button", "class*=botao", 'style*="cursor: pointer"')
)
MARCA_DE_BANNER = re.compile(r"cookie|consent|lgpd|gdpr", re.I)
FALA_DE_COOKIES = re.compile(r"\bcookies?\b")
CONSENTIMENTO_TACITO = re.compile(
    r"\b((ao|se) (voce )?(continuar|prosseguir|navegar|permanecer|utilizar|usar|acessar)"
    r"|continuando|uso continuado|navegacao continuada)\b"
    r"[^.!?]{0,120}\b((concorda|aceita|autoriza)(ndo|ra)?|consente|consentindo|consentira|assum\w+ (que )?concorda\w*|de acordo"
    r"|(implica|significa|representa|equivale)\b.{0,30}\b(aceitacao|concordancia|consentimento))\b"
)


class Acao(StrEnum):
    ACEITAR = "aceitar"
    RECUSAR = "recusar"
    CONFIGURAR = "configurar"
    SALVAR = "salvar"  # confirma as categorias escolhidas


# A ordem importa: "Aceitar somente necessários" é recusar; "Não aceito" também.
PADROES = (
    (Acao.RECUSAR, re.compile(
        r"\b(recus\w+|rejeit\w+|negar|nego|discord\w+|nao (aceit|concord|permit)\w+|reject|decline|deny)\b"
        r"|\b(somente|apenas|so)\b.*\b(necessari|essencia|obrigatori)\w+")),
    (Acao.SALVAR, re.compile(
        r"\b(salvar|confirmar|aceitar|permitir)\b.*\b((preferencia|escolha|selec)\w*|opcao|opcoes)\b")),
    (Acao.ACEITAR, re.compile(
        r"\b(aceit\w+|concord\w+|permitir|autoriz\w+|entendi|ciente|de acordo|accept|agree|allow)\b"
        r"|^(ok|prosseguir|continuar)$")),
    (Acao.CONFIGURAR, re.compile(
        r"\b(configur\w+|personaliz\w+|preferencias?|gerenci\w+|ajust\w+|opcoes|definicoes"
        r"|customi[sz]e|settings|manage)\b")),
)


@dataclass(frozen=True)
class Botao:
    texto: str
    acao: Acao
    aparencia: tuple[str, ...]  # tag e classes: iguais = provável mesmo destaque


@dataclass(frozen=True)
class Banner:
    texto: str
    botoes: tuple[Botao, ...]
    opcoes_marcaveis: int  # caixas de seleção, prováveis categorias
    controle_deslizante: bool
    trecho_tacito: str | None
    categorias_no_painel: int = 0  # caixas no painel de cookies, fora do banner

    def com_acao(self, acao: Acao) -> list[Botao]:
        return [b for b in self.botoes if b.acao == acao]


@dataclass(frozen=True)
class Deteccao:
    plataformas: tuple[str, ...]
    banner: Banner | None
    escondido: bool = False  # há um banner no código, mas não visível


def detectar_banner(html: str) -> Deteccao:
    pagina = BeautifulSoup(html, "html.parser")
    plataformas = _plataformas(pagina)
    for tag in pagina(["script", "style", "noscript", "template"]):
        tag.decompose()

    blocos = _blocos_com_botao(pagina) or _blocos_sem_botao(pagina)
    visiveis = [b for b in blocos if not _escondido(b)]
    if not visiveis:
        return Deteccao(plataformas, None, escondido=bool(blocos))
    banner = max(map(_ler_banner, visiveis), key=lambda b: len(b.botoes))
    return Deteccao(plataformas, replace(banner, categorias_no_painel=_categorias_no_painel(pagina)))


def classificar_botao(texto: str) -> Acao | None:
    limpo = _simplificar(texto)
    if not limpo or len(limpo) > TAMANHO_MAXIMO_BOTAO:
        return None
    return next((acao for acao, padrao in PADROES if padrao.search(limpo)), None)


def _plataformas(pagina: BeautifulSoup) -> tuple[str, ...]:
    partes = []
    for tag in pagina.find_all(True):
        if tag.name == "script" and not tag.get("src"):
            partes.append(tag.get_text())  # a configuração do banner pode estar aqui
        partes += [f"id:{tag.get('id') or ''}", " ".join(tag.get("class") or []), tag.get("src") or ""]
        if tag.name == "link":
            partes.append(tag.get("href") or "")
    atributos = "\n".join(partes).lower()
    lista = json.loads(PLATAFORMAS.read_text(encoding="utf-8"))["plataformas"]
    return tuple(nome for nome, trechos in lista.items() if any(t.lower() in atributos for t in trechos))


def _blocos_com_botao(pagina: BeautifulSoup) -> list[Tag]:
    blocos = []
    for botao in _botoes(pagina):
        if classificar_botao(_texto_do_botao(botao)) is None:
            continue
        for pai in _ancestrais(botao):
            if _fala_de_cookies(pai):
                bloco = _bloco_inteiro(pai)
                if not any(bloco is b for b in blocos):
                    blocos.append(bloco)
                break
    return blocos


def _blocos_sem_botao(pagina: BeautifulSoup) -> list[Tag]:
    """Avisos que só informam, sem nenhuma opção."""
    return [
        t for t in pagina.find_all(_tem_marca)
        if t.name not in ("html", "body", "a")
        and len(t.get_text()) <= TAMANHO_MAXIMO
        and _fala_de_cookies(t)
    ]


def _categorias_no_painel(pagina: BeautifulSoup) -> int:
    """Maior número de caixas de seleção num mesmo painel que fala de cookies.

    O painel costuma estar escondido até o clique em "Personalizar". Só conta as
    caixas: se já vêm ligadas, é preciso conferir na tela.
    """
    maior = 0
    for caixa in pagina.select("input[type=checkbox], [role=switch], [role=checkbox]"):
        for pai in caixa.parents:
            if pai.name in ("html", "body", "[document]") or len(pai.get_text()) > TAMANHO_MAXIMO_PAINEL:
                break
            caixas = pai.select("input[type=checkbox], [role=switch], [role=checkbox]")
            if len(caixas) > maior and _fala_de_cookies(pai) and (
                _tem_marca(pai) or all(_caixa_de_cookies(c) for c in caixas)
            ):
                maior = len(caixas)
    return maior


def _caixa_de_cookies(caixa: Tag) -> bool:
    return _tem_marca(caixa) or bool(MARCA_DE_BANNER.search(caixa.get("name") or ""))


def _botoes(tag: Tag) -> list[Tag]:
    # O bloco que só agrupa botões também costuma ter "btn" na classe: fica o de dentro.
    todos = f"{SELETOR_BOTOES}, {SELETOR_BOTOES_IMPROVISADOS}"
    improvisados = [
        t for t in tag.select(SELETOR_BOTOES_IMPROVISADOS)
        if not t.select_one(todos) and not t.find_parent(["button", "a"])
    ]
    return tag.select(SELETOR_BOTOES) + improvisados


def _ancestrais(tag: Tag):
    for pai in tag.parents:
        if pai.name in ("html", "body", "[document]") or len(pai.get_text()) > TAMANHO_MAXIMO:
            return
        yield pai


def _bloco_inteiro(tag: Tag) -> Tag:
    """Sobe até o elemento mais externo que ainda parece ser o banner."""
    bloco = tag
    for pai in _ancestrais(tag):
        if _tem_marca(pai) or pai.get("role") in ("dialog", "alertdialog"):
            bloco = pai
    return bloco


def _tem_marca(tag: Tag) -> bool:
    atributos = [tag.get("id") or "", *(tag.get("class") or []), tag.get("aria-label") or ""]
    return any(MARCA_DE_BANNER.search(a) for a in atributos)


def _fala_de_cookies(tag: Tag) -> bool:
    # Links e botões não contam: um rodapé com o link "Política de Cookies"
    # perto de um botão "OK" não é um banner.
    textos = (
        t for t in tag.find_all(string=True)
        if not any(p.name in ("a", "button") for p in t.parents)
    )
    return bool(FALA_DE_COOKIES.search(_simplificar(" ".join(textos))))


def _ler_banner(bloco: Tag) -> Banner:
    botoes = []
    for tag in _botoes(bloco):
        texto = " ".join(_texto_do_botao(tag).split())
        acao = classificar_botao(texto)
        if acao and not _escondido(tag):
            botoes.append(Botao(texto, acao, (tag.name, *sorted(tag.get("class") or []))))
    texto = " ".join(bloco.get_text(" ").split())
    return Banner(
        texto=texto,
        botoes=tuple(dict.fromkeys(botoes)),
        opcoes_marcaveis=len(bloco.select("input[type=checkbox], [role=switch], [role=checkbox]")),
        controle_deslizante=bool(bloco.select("input[type=range], [role=slider]")),
        trecho_tacito=_procurar(CONSENTIMENTO_TACITO, texto),
    )


def _texto_do_botao(tag: Tag) -> str:
    return tag.get_text(" ").strip() or tag.get("value") or tag.get("aria-label") or tag.get("title") or ""


def _escondido(tag: Tag) -> bool:
    for t in (tag, *tag.parents):
        estilo = re.sub(r"\s", "", (t.get("style") or "").lower()) if t.attrs else ""
        if t.attrs and t.has_attr("hidden") or "display:none" in estilo or (
            "visibility:hidden" in estilo and not _entrando_na_tela(estilo)
        ):
            return True
    return False


def _entrando_na_tela(estilo: str) -> bool:
    """Banner fixo que desliza para dentro: o código pode ter sido salvo no meio da animação."""
    return all(x in estilo for x in ("position:fixed", "transform:translate", "transition:"))


def _procurar(padrao: re.Pattern, texto: str) -> str | None:
    """Compara sem acentos, mas devolve o trecho como está no original."""
    simples, posicoes = "", []
    for i, letra in enumerate(texto):
        for s in unicodedata.normalize("NFKD", letra).encode("ascii", "ignore").decode().lower():
            simples += s
            posicoes.append(i)
    achado = padrao.search(simples)
    return texto[posicoes[achado.start()] : posicoes[achado.end() - 1] + 1] if achado else None


def _simplificar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços simples."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())
