"""Robô dos itens que exigem clique: segundo nível do banner e o que sobra depois de recusar.

python -m auditor.robo amostra.csv --coleta saida/coleta --cookie-db cookie-db-pt.json --chrome chrome.exe --saida pasta [--executar]

Sem --executar, só lista os sites que seriam visitados. Nunca clica em "Aceitar".
A aplicação também usa este robô, no site que a pessoa analisa (aplicacao/cliques.py).
Cada resposta é uma sugestão, para uma pessoa confirmar nas capturas. Quando o
robô não reconhece a tela, responde "não verificado": a falha pode ser dele.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .banner import SELETOR_BOTOES, SELETOR_BOTOES_IMPROVISADOS, Acao, classificar_botao, detectar_banner
from .coletor import ColetaCancelada, ler_amostra
from .normalizador import FiltroEasyPrivacy, dominio_registravel
from .politicas import _simples, navegador_comum
from .regras import AMBIGUO, NECESSARIO, SINAIS, Conclusao, _tem_sinal, sem_parametros
from .robots import conferir_robots

BOTOES = f"{SELETOR_BOTOES}, {SELETOR_BOTOES_IMPROVISADOS}"
OPCOES = "input[type=checkbox], [role=switch], [role=checkbox]"
NECESSARIA = re.compile(r"(?<!nao )(?<!nao-)\b(estritamente|necessari|essencia|obrigatori|indispensave)\w*")
MUDAR_ESCOLHA = re.compile(r"cookie|consent|privacidade")
ABERTURA, RECARGA = "abertura", "recarga"  # quando o aviso apareceu
MUDOU_DE_IDEIA = "5-mudar"  # foto da escolha aberta de novo
# Só na aplicação: o que pode reabrir a escolha depois de rejeitar, como um ícone fixo sem texto.
SELETOR_MUDAR = (f"{BOTOES}, [onclick], [title], [aria-label], [id*=cookie i], [class*=cookie i], [id*=consent i], "
                 "[class*=consent i]")
PARA_MUDAR = re.compile(r"cookie|consent|privacidade|preferencia|lgpd")
TENTATIVAS_DE_MUDAR = 4
# Só na aplicação: o que abre a explicação recolhida de cada tipo de cookie.
# Sem depender de aberto ou fechado: a lista não muda de ordem enquanto o robô clica.
SELETOR_RECOLHIDO = f"details > summary, [aria-expanded], {BOTOES}"
ABRE_EXPLICACAO = re.compile(r"^\+$|^(ver|mostrar|exibir|saiba) (mais|detalhes)|^detalhes|^descricao|^mais informac"
                             r"|^\W*\d+ (servico|cookie|fornecedor|parceiro)s?\b|^(ver|mostrar|exibir) (os )?(servicos|cookies)")
# Só na aplicação: no painel, o botão de salvar pode vir sem complemento. A regra da pesquisa pede "salvar preferências".
SO_SALVAR = re.compile(r"^(salvar|confirmar|gravar|guardar)( e fechar| escolhas?| alteracoes| configuracoes)?$")
# Para ver que a escolha voltou, e não um painel qualquer com interruptores (modo escuro, acessibilidade).
TIPO_DE_COOKIE = re.compile(r"cookie|necessari|essencia|funciona|analit|estatistic|desempenho|marketing|publicidade|anuncio"
                            r"|personaliza|terceiros|rastreamento")
TIPOS = {"xhr": "xmlhttprequest", "fetch": "xmlhttprequest", "document": "subdocument", "script": "script", "image": "image"}

# Um elemento só interessa se estiver num bloco pequeno que fala de cookies.
JS_COMUM = """
const visivel = e => e.checkVisibility({opacityProperty: true, visibilityProperty: true})
  && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0;
const pai = e => e.parentElement || (e.getRootNode().host ?? null);
const deCookies = e => {
  for (let p = e; p && p !== document.body; p = pai(p)) {
    const t = p.innerText || '';
    if (t.length > 3000) return false;
    if (/cookie|consent|lgpd/i.test(`${t} ${p.id} ${p.getAttribute('class') || ''}`)) return true;
  }
  return false;
};
"""
# Um grupo de botões tem o texto de todos: clicar no meio dele poderia aceitar.
JS_BOTOES = "(es, seletor) => {" + JS_COMUM + """
return es.map(e => ({
  texto: (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').trim().slice(0, 200),
  atributos: [e.id, e.getAttribute('class'), e.getAttribute('aria-label'), e.title].filter(Boolean).join(' '),
  serve: !e.querySelector(seletor) && visivel(e) && deCookies(e),
}))}"""
JS_OPCOES = "(es, seletor) => {" + JS_COMUM + """
return es.map(e => {
  const rotulo = e.labels?.[0]?.innerText || e.getAttribute('aria-label')
    || document.getElementById(e.getAttribute('aria-labelledby'))?.innerText || '';
  let bloco = e;
  for (let p = pai(e); p && p !== document.body; p = pai(p)) {
    if (p.querySelectorAll(seletor).length > 1 || (p.innerText || '').length > 1500) break;
    bloco = p;
  }
  const limpar = t => (t || '').trim().replace(/\\s+/g, ' ');
  const titulo = limpar(bloco.innerText);
  let texto = titulo;
  // Há painel em que o bloco só tem o título, e a explicação vem logo depois dele.
  const depois = bloco.nextElementSibling;
  if (texto.length < 80 && depois && visivel(depois) && !depois.matches(seletor) && !depois.querySelector(seletor))
    texto = limpar(`${titulo} ${depois.innerText || ''}`);
  // A caixa original costuma ficar invisível, com um desenho no lugar.
  const aparece = [e, e.labels?.[0], pai(e)].some(x => x && visivel(x));
  return {
    nome: (rotulo.trim() || titulo).replace(/\\s+/g, ' ').slice(0, 80), texto: texto.slice(0, 600),
    marcada: e.checked ?? e.getAttribute('aria-checked') === 'true',
    travada: !!e.disabled || e.getAttribute('aria-disabled') === 'true',
    serve: aparece && deCookies(e),
  };
})}"""
JS_MUDAR = "es => {" + JS_COMUM + """
const preso = e => { for (let p = e; p && p !== document.body; p = pai(p))
  if (['fixed', 'sticky'].includes(getComputedStyle(p).position)) return true; return false; };
return es.map(e => ({
  texto: (e.innerText || e.value || '').trim().replace(/\\s+/g, ' ').slice(0, 80),
  nome: (e.getAttribute('aria-label') || e.title || e.getAttribute('data-tooltip') || e.getAttribute('data-original-title')
    || e.querySelector('img')?.alt || '').trim().slice(0, 80),
  marcas: [e.id, e.getAttribute('class')].filter(Boolean).join(' ').slice(0, 200),
  href: e.getAttribute('href') || '', preso: preso(e), visivel: visivel(e),
  rodape: !!e.closest('footer, [id*=rodape i], [class*=rodape i], [id*=footer i], [class*=footer i]'),
}))}"""
JS_RECOLHIDO = "(es, caixas) => {" + JS_COMUM + """
return es.map(e => ({
  texto: (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 80),
  fechado: e.getAttribute('aria-expanded') === 'false' || e.matches('details:not([open]) > summary'),
  aberto: e.getAttribute('aria-expanded') === 'true' || e.matches('details[open] > summary'),
  href: e.getAttribute('href') || '', serve: visivel(e) && deCookies(e) && !e.querySelector(caixas) && !e.matches(caixas),
}))}"""
# O que se vê de um botão: a cor de fundo, a borda, o tamanho, a letra e o que fica atrás dele.
JS_MEDIR = """e => {
const cor = c => { const n = (c.match(/[\\d.]+/g) || []).map(Number); return n.length >= 3 && (n[3] ?? 1) > 0.1 ? n.slice(0, 3) : null; };
let atras = null;
for (let p = e.parentElement; p && !atras; p = p.parentElement) atras = cor(getComputedStyle(p).backgroundColor);
const s = getComputedStyle(e), r = e.getBoundingClientRect();
const borda = parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none' ? cor(s.borderTopColor) : null;
return { texto: (e.innerText || e.value || '').trim().replace(/\\s+/g, ' ').slice(0, 60), x: r.x, y: r.y, largura: r.width,
  altura: r.height, fundo: s.backgroundImage !== 'none' ? 'imagem' : cor(s.backgroundColor), borda, atras: atras || [255, 255, 255],
  letra: cor(s.color), tamanho_da_letra: parseFloat(s.fontSize), peso: parseInt(s.fontWeight) };
}"""
JS_COBERTA = "() => {" + JS_COMUM + """
for (let p = document.elementFromPoint(innerWidth / 2, innerHeight / 3); p && p !== document.body; p = pai(p)) {
  const r = p.getBoundingClientRect();
  if (getComputedStyle(p).position === 'fixed' && r.width * r.height > 0.8 * innerWidth * innerHeight)
    return /cookie|consent|lgpd/i.test(`${p.innerText} ${p.id} ${p.className}`) ? 'cookies' : 'outro aviso';
}
return '';
}"""


@dataclass
class Ferramentas:
    novo_contexto: Callable  # cada visita começa sem cookies, como a de uma pessoa nova
    filtro: FiltroEasyPrivacy
    categoria: Callable[[str, str], str | None]
    sinais: dict
    espera_ms: int = 7_000
    cancelado: Callable[[], bool] = lambda: False
    guarda_a_escolha: re.Pattern | None = None  # só na aplicação: a pesquisa terminou sem esta regra
    # Só na aplicação: medir o destaque dos botões (B3), abrir as explicações (B5) e testar como mudar de ideia (B9).
    # A pesquisa terminou sem estes testes, e o robô dela continua igual.
    testes_da_aplicacao: bool = False

    def esperar(self, pagina, ms: int) -> None:
        """Em pedaços, para a pessoa poder cancelar no meio."""
        for _ in range(max(1, ms // 250)):
            if self.cancelado():
                raise ColetaCancelada
            pagina.wait_for_timeout(min(ms, 250))


def categorias_da_base(caminho: Path) -> Callable[[str, str], str | None]:
    entradas = json.loads(caminho.read_text(encoding="utf-8"))["database"]
    return lambda nome, dominio: next(
        (e["category"] for e in entradas if fnmatchcase(nome, e["name"]) and fnmatchcase(dominio, e["domain"])), None
    )


def examinar(url: str, pasta: Path, f: Ferramentas) -> dict:
    """Duas visitas separadas: uma abre as configurações, a outra recusa e recarrega."""
    registro = {"url": url, "inicio": _agora(), "cliques": [], "itens": []}
    robots = conferir_robots(url)
    if not robots.permitido:
        return registro | {"erro": f"Não visitado: {robots.detalhe}"}
    pasta.mkdir(parents=True, exist_ok=True)
    for etapa, ids in ((_segundo_nivel, ("B5", "B6", "B7", "B8", "B10")), (_depois_de_recusar, ("B9", "C1", "C2"))):
        contexto = f.novo_contexto()
        try:
            registro["itens"] += etapa(contexto.new_page(), url, pasta, f, registro)
        except ColetaCancelada:
            raise
        except Exception as erro:  # um site com problema não pode parar os outros
            motivo = f"O robô falhou: {str(erro).splitlines()[0]}"
            registro["itens"] += [_item(i, Conclusao.NAO_VERIFICADO, motivo) for i in ids]
        finally:
            contexto.close()
    return registro | {"fim": _agora()}


def _segundo_nivel(pagina, url: str, pasta: Path, f: Ferramentas, registro: dict) -> list[dict]:
    _abrir(pagina, url, f)
    pagina.screenshot(path=pasta / "1-antes.png")
    registro |= _procurar_aviso(pagina, url, pasta, f)
    if f.testes_da_aplicacao:
        registro["destaque"] = _medir_destaque(pagina)
    itens = [_b8(pagina.evaluate(JS_COBERTA))]
    antes = pagina.url.split("#")[0]
    texto = _clicar(pagina, Acao.CONFIGURAR)
    if texto is None:
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), "Nenhum botão de configurar à vista (ver B4).")
    registro["cliques"].append(texto)
    f.esperar(pagina, min(f.espera_ms, 3_000))
    pagina.screenshot(path=pasta / "2-configurar.png")
    if pagina.url.split("#")[0] != antes:
        registro["abriu_outra_pagina"] = sem_parametros(pagina.url)
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), f"O botão levou a outra página: {sem_parametros(pagina.url)}")
    opcoes = _opcoes(pagina)
    if f.testes_da_aplicacao and opcoes and (abertos := _abrir_explicacoes(pagina, f)):
        registro["explicacoes_abertas"] = abertos
        # Pelo nome: há painel em que abrir a explicação mostra uma caixa para cada serviço do tipo.
        # O estado de cada caixa continua o de antes: o clique para abrir não pode mudar a resposta.
        textos = {a["nome"]: a["texto"] for a in _opcoes(pagina)}
        opcoes = [o | {"texto": max(o["texto"], textos.get(o["nome"], ""), key=len)} for o in opcoes]
        pagina.screenshot(path=pasta / "2-configurar.png")
    registro["opcoes"] = [{k: v for k, v in o.items() if k != "serve"} for o in opcoes]
    if not opcoes:
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), "O robô não reconheceu opções depois do clique. Ver 2-configurar.png.")
    return itens + avaliar_opcoes(opcoes)


def _opcoes(pagina) -> list[dict]:
    return [o for quadro in pagina.frames for o in quadro.locator(OPCOES).evaluate_all(JS_OPCOES, OPCOES) if o["serve"]]


def _abrir_explicacoes(pagina, f: Ferramentas) -> int:
    """Clica no que abre a explicação recolhida de cada tipo. Nunca numa caixa, nem em aceitar, rejeitar ou salvar."""
    abertos = 0
    for quadro in pagina.frames:
        local = quadro.locator(SELETOR_RECOLHIDO)
        for n, e in enumerate(local.evaluate_all(JS_RECOLHIDO, OPCOES)):
            outra_pagina = e["href"] and not e["href"].startswith(("#", "javascript"))
            acao = classificar_botao(e["texto"])
            if not e["serve"] or e["aberto"] or outra_pagina or acao in (Acao.ACEITAR, Acao.RECUSAR, Acao.SALVAR):
                continue
            if not e["fechado"] and not ABRE_EXPLICACAO.search(_simples(e["texto"])):
                continue
            try:
                local.nth(n).click(timeout=3_000)
            except Exception:  # coberto ou já sumiu: segue para o próximo
                continue
            abertos += 1
            f.esperar(pagina, 250)
            if abertos >= 15:
                return abertos
    return abertos


def _medir_destaque(pagina) -> dict:
    """Como aparecem, na tela, o primeiro aceitar e o primeiro rejeitar do aviso."""
    medidas = {}
    for acao in (Acao.ACEITAR, Acao.RECUSAR):
        if achado := _achar(pagina, acao):
            quadro, n, _ = achado
            medidas[str(acao)] = quadro.locator(BOTOES).nth(n).evaluate(JS_MEDIR) | {"quadro": pagina.frames.index(quadro)}
    return medidas


def _procurar_aviso(pagina, url: str, pasta: Path, f: Ferramentas) -> dict:
    """Há aviso que só aparece quando a página é aberta de novo."""
    botoes = _botoes_do_aviso(pagina)
    quando = ABERTURA if botoes else None
    if not botoes:
        _abrir(pagina, url, f)
        if botoes := _botoes_do_aviso(pagina):
            quando = RECARGA
            pagina.screenshot(path=pasta / "1-antes.png")
    return {"aviso": quando, "botoes": botoes}


def _botoes_do_aviso(pagina) -> dict[str, list[str]]:
    achados = {}
    for _, _, b in _botoes(pagina):
        if acao := classificar_botao(b["texto"]):
            achados.setdefault(str(acao), []).append(" ".join(b["texto"].split()))
    return achados


def avaliar_opcoes(opcoes: list[dict]) -> list[dict]:
    nao_necessarias = [o for o in opcoes if not NECESSARIA.search(_simples(o["nome"]))]
    livres = [o for o in opcoes if not o["travada"]]
    ligadas = [o for o in nao_necessarias if o["marcada"]]
    nomes = [f"{o['nome']}: {'ligada' if o['marcada'] else 'desligada'}{', travada' if o['travada'] else ''}" for o in opcoes]
    if ligadas:
        b7 = _item("B7", Conclusao.NAO_CONFORME, "Há categoria não necessária ligada antes da escolha.", [o["nome"] for o in ligadas])
    elif nao_necessarias:
        b7 = _item("B7", Conclusao.CONFORME, "As categorias não necessárias vêm desligadas.", nomes)
    else:
        b7 = _item("B7", Conclusao.NAO_VERIFICADO, "Só apareceram categorias necessárias.", nomes)
    return [
        _item("B5", Conclusao.NAO_VERIFICADO, "Leia as descrições: o robô não julga se são vagas.", [o["texto"] for o in opcoes]),
        _item("B6", Conclusao.CONFORME, "Há categorias que a pessoa pode ligar e desligar.", nomes) if livres
        else _item("B6", Conclusao.ATENCAO, "Nenhuma categoria pode ser mudada.", nomes),
        b7,
        _item("B10", Conclusao.DESCRITIVO, f"{len(opcoes)} opções na tela.", nomes),
    ]


def _b8(coberta: str) -> dict:
    if coberta == "cookies":
        return _item("B8", Conclusao.ATENCAO, "O banner cobre a página até a escolha. Confira se dá para usar o site sem aceitar tudo.")
    if coberta:
        return _item("B8", Conclusao.NAO_VERIFICADO, "Outro aviso cobre a página. Confira na captura.")
    return _item("B8", Conclusao.CONFORME, "O banner não cobre a página.")


def _depois_de_recusar(pagina, url: str, pasta: Path, f: Ferramentas, registro: dict) -> list[dict]:
    ids = ("B9", "C1", "C2")
    botoes = registro.get("botoes")
    # Só na aplicação (questão 60, decidida pela Sabrina em 18/12/2026): sem "Rejeitar", recusa pelo painel de opções.
    pelo_painel = (f.testes_da_aplicacao and botoes is not None and str(Acao.RECUSAR) not in botoes
                   and str(Acao.CONFIGURAR) in botoes and "abriu_outra_pagina" not in registro)
    if botoes is not None and str(Acao.RECUSAR) not in botoes and not pelo_painel:
        return _sem_resposta(ids, "Nenhum botão de recusar à vista (ver B2).")  # sem outra visita à toa
    _abrir(pagina, url, f)
    if registro.get("aviso") == RECARGA:
        _abrir(pagina, url, f)
    antes = _cookies(pagina, f)
    texto = _recusar_pelo_painel(pagina, f, registro) if pelo_painel else _clicar(pagina, Acao.RECUSAR)
    if texto is None:
        return _sem_resposta(ids, registro.get("painel") or "Nenhum botão de recusar à vista (ver B2).")
    registro["cliques"].append(texto)
    f.esperar(pagina, min(f.espera_ms, 3_000))
    pagina.screenshot(path=pasta / "3-recusado.png")

    # Sai da página antes de escutar: ao fechar, ela ainda pode enviar dados.
    pagina.goto("about:blank")
    f.esperar(pagina, min(f.espera_ms, 1_000))
    pedidos = []
    pagina.on("request", lambda r: pedidos.append((r.url, r.resource_type)))
    _abrir(pagina, url, f)
    pagina.screenshot(path=pasta / "4-recarregado.png")
    depois = _cookies(pagina, f)
    rastreadores, houve_envio = _rastreadores(pedidos, pagina.url, f)
    registro |= {"cookies_antes": antes, "cookies_depois": depois, "rastreadores_depois": rastreadores, "houve_envio": houve_envio}
    if str(Acao.ACEITAR) in _botoes_do_aviso(pagina) if pelo_painel else _achar(pagina, Acao.RECUSAR):
        return _sem_resposta(ids, "O banner voltou depois de recarregar: a recusa pode não ter sido guardada. Ver 4-recarregado.png.")
    b9 = _mudar_de_ideia(pagina, url, pasta, f, registro) if f.testes_da_aplicacao else _b9(pagina)
    return [b9, avaliar_c1(antes, depois, f.guarda_a_escolha), avaliar_c2(rastreadores, houve_envio)]


def _recusar_pelo_painel(pagina, f: Ferramentas, registro: dict) -> str | None:
    """Sem "Rejeitar" no aviso: abre o painel, desmarca o que não é necessário e salva. Nunca clica em "Aceitar"."""
    if not _achar(pagina, Acao.CONFIGURAR):  # há aviso que demora a aparecer
        f.esperar(pagina, 3_000)
    aberto = _clicar(pagina, Acao.CONFIGURAR)
    if aberto is None:
        registro["painel"] = "Nenhum botão de configurar à vista (ver B4)."
        return None
    registro["cliques"].append(aberto)
    f.esperar(pagina, min(f.espera_ms, 3_000))
    if _achar(pagina, Acao.RECUSAR):  # o painel tem "Rejeitar": basta ele
        registro["pelo_painel"] = []
        return _clicar(pagina, Acao.RECUSAR)
    desmarcadas = _desmarcar(pagina, f)
    if ainda := [o["nome"] for o in _opcoes(pagina) if _opcional_ligada(o)]:
        registro["painel"] = f"Não conseguimos desmarcar: {', '.join(ainda)}."
        return None
    # Nunca "Aceitar", nem "Aceitar selecionados", que só salva a seleção (questão 60).
    salvar = next((x for x in _botoes(pagina) if (classificar_botao(x[2]["texto"]) == Acao.SALVAR
                                                   or SO_SALVAR.search(_simples(x[2]["texto"])))
                   and not re.search(r"aceit|permit", _simples(x[2]["texto"]))), None)
    if salvar is None:
        registro["painel"] = "Não achamos o botão de salvar a escolha no painel."
        return None
    quadro, n, botao = salvar
    quadro.locator(BOTOES).nth(n).click(timeout=10_000)
    registro["pelo_painel"] = desmarcadas
    return f"{Acao.SALVAR}: {' '.join(botao['texto'].split())}"


def _opcional_ligada(o: dict) -> bool:
    return o["marcada"] and not o["travada"] and not NECESSARIA.search(_simples(o["nome"]))


def _desmarcar(pagina, f: Ferramentas) -> list[str]:
    """Uma caixa por vez, lendo de novo depois de cada clique: há interruptor desenhado sobre a caixa verdadeira."""
    desmarcadas, tentadas = [], set()
    for _ in range(30):
        alvo = next(((q, n, o) for i, q in enumerate(pagina.frames)
                     for n, o in enumerate(q.locator(OPCOES).evaluate_all(JS_OPCOES, OPCOES))
                     if o["serve"] and _opcional_ligada(o) and (i, n) not in tentadas), None)
        if alvo is None:
            break
        quadro, n, opcao = alvo
        tentadas.add((pagina.frames.index(quadro), n))
        quadro.locator(OPCOES).nth(n).evaluate("e => e.click()")
        desmarcadas.append(opcao["nome"])
        f.esperar(pagina, 250)
    return desmarcadas


def _b9(pagina) -> dict:
    achados = [
        b["texto"] or b["atributos"] for _, _, b in _botoes(pagina)
        if classificar_botao(b["texto"]) == Acao.CONFIGURAR
        or (not b["texto"] or len(b["texto"]) < 30) and MUDAR_ESCOLHA.search(_simples(f"{b['texto']} {b['atributos']}"))
        and "politica" not in _simples(b["texto"]) and classificar_botao(b["texto"]) is None
    ]
    if achados:
        return _item("B9", Conclusao.CONFORME, "Há um botão ou link que parece reabrir a escolha. Confira.", achados)
    return _item("B9", Conclusao.ATENCAO, "O robô não achou como mudar a escolha. Confirme no site antes de marcar ❌.")


def _mudar_de_ideia(pagina, url: str, pasta: Path, f: Ferramentas, registro: dict) -> dict:
    """Clica no que parece reabrir a escolha e vê se ela volta. Há site em que são dois cliques: um menu, depois a opção."""
    if _escolha_aberta(pagina):  # algo da escolha já está à vista: um clique não provaria nada
        return _b9(pagina)
    tentados, cobertos = [], []
    for _ in range(TENTATIVAS_DE_MUDAR):
        candidatos = [c for c in _para_mudar(pagina) if c[3] not in tentados]
        if not candidatos:
            break
        _, quadro, n, nome = min(candidatos, key=lambda c: c[0])
        tentados.append(nome)
        antes = pagina.url.split("#")[0]
        try:
            # Sem "force": se outra janela do site cobre o botão, o robô não a fecha (não é um clique autorizado).
            quadro.locator(SELETOR_MUDAR).nth(n).click(timeout=5_000)
        except Exception:
            cobertos.append(nome)
            continue
        f.esperar(pagina, 1_500)
        if _escolha_aberta(pagina):
            pagina.screenshot(path=pasta / f"{MUDOU_DE_IDEIA}.png")
            registro["mudar"] = {"tentados": tentados, "reabriu": True}
            return _item("B9", Conclusao.CONFORME, "Depois de recusar, a escolha abriu de novo com este clique.", tentados)
        if pagina.url.split("#")[0] != antes:  # levou a outra página: volta e tenta o próximo
            _abrir(pagina, url, f)
    registro["mudar"] = {"tentados": tentados, "reabriu": False}
    if tentados and cobertos == tentados:
        registro["mudar"]["coberto"] = True
        return _item("B9", Conclusao.ATENCAO, "Outra janela do site cobriu o que parecia reabrir a escolha: o robô não conseguiu clicar.",
                     tentados)
    if tentados:
        return _item("B9", Conclusao.ATENCAO, "O robô clicou no que parecia reabrir a escolha, mas ela não voltou.", tentados)
    return _item("B9", Conclusao.ATENCAO, "O robô não achou como mudar a escolha. Confirme no site antes de marcar ❌.")


def _para_mudar(pagina) -> list[tuple[int, object, int, str]]:
    """(prioridade, quadro, posição, nome). Primeiro o que fala de cookies e fica preso à tela; depois o rodapé."""
    achados = {}
    for quadro in pagina.frames:
        for n, e in enumerate(quadro.locator(SELETOR_MUDAR).evaluate_all(JS_MUDAR)):
            nome = e["texto"] if re.search(r"\w\w", e["texto"]) else e["nome"] or e["texto"]  # ícone: vale o nome escondido
            marca = next((m for m in e["marcas"].split() if re.search(r"cookie|consent", m, re.I)), "")
            if not nome and marca:  # ícone sem texto nem nome, só a marca no código
                nome = f"ícone sem texto ({marca[:40]})"
            acao = classificar_botao(nome)
            outra_pagina = e["href"] and not e["href"].startswith(("#", "javascript"))
            if not e["visivel"] or not nome or len(nome) > 60 or outra_pagina:
                continue
            if "politica" in _simples(nome) and not marca:  # link da política, e não da escolha
                continue
            if acao in (Acao.ACEITAR, Acao.RECUSAR, Acao.SALVAR):
                continue
            fala = PARA_MUDAR.search(_simples(f"{e['texto']} {e['nome']} {e['marcas']}"))
            if not fala and acao != Acao.CONFIGURAR:
                continue
            prioridade = (0 if e["preso"] else 1 if e["rodape"] else 2) if fala else 3
            if nome not in achados or prioridade < achados[nome][0]:
                achados[nome] = (prioridade, quadro, n, nome)
    return list(achados.values())


def _escolha_aberta(pagina) -> bool:
    if _achar(pagina, Acao.RECUSAR) or _achar(pagina, Acao.SALVAR):
        return True
    if {str(Acao.ACEITAR), str(Acao.CONFIGURAR)} <= set(_botoes_do_aviso(pagina)):  # o aviso sem "Rejeitar" voltou
        return True
    return any(TIPO_DE_COOKIE.search(_simples(o["nome"])) for o in _opcoes(pagina))


def avaliar_destaque(medidas: dict) -> dict | None:
    """B3 pela tela, com a regra da Sabrina (15/12/2026). Só sugere ✅ ou ⚠️: o ❌ fica com uma pessoa."""
    aceitar, recusar = medidas.get(str(Acao.ACEITAR)), medidas.get(str(Acao.RECUSAR))
    if not aceitar or not recusar or not recusar["largura"] or not aceitar["largura"]:
        return None
    diferencas, olhar = [], []
    if not _parece_botao(recusar):
        diferencas.append("o rejeitar não tem fundo nem borda: não parece um botão")
    elif _parece_botao(aceitar) and not _mesma_aparencia(aceitar, recusar):
        diferencas.append("os dois têm cores ou formatos diferentes")
    proporcao = recusar["largura"] * recusar["altura"] / (aceitar["largura"] * aceitar["altura"])
    if proporcao < 0.8:
        diferencas.append(f"o rejeitar ocupa {round(proporcao * 100)}% do espaço do aceitar")
        if proporcao < 0.5:
            olhar.append("bem menor")
    if recusar["tamanho_da_letra"] < 0.85 * aceitar["tamanho_da_letra"]:
        diferencas.append("a letra do rejeitar é menor")
    # O que conta é a diferença: se os dois têm o mesmo contraste fraco, o rejeitar não está escondido.
    contraste, do_aceitar = _contraste(recusar), _contraste(aceitar)
    minimo = 3 if recusar["tamanho_da_letra"] >= 24 or recusar["tamanho_da_letra"] >= 18.6 and recusar["peso"] >= 700 else 4.5
    if contraste is not None and contraste < minimo and (do_aceitar is None or contraste < 0.8 * do_aceitar):
        diferencas.append(f"o texto do rejeitar tem pouco contraste com o fundo ({contraste:.1f}:1)")
        olhar.append("difícil de ler")
    distancia = _distancia(aceitar, recusar)
    if distancia is None or distancia > max(2 * max(aceitar["altura"], recusar["altura"]), 40):
        diferencas.append("o rejeitar fica longe do aceitar")
        olhar.append("longe")
    evidencias = [_descrever(aceitar), _descrever(recusar)]
    if not diferencas:
        return _item("B3", Conclusao.CONFORME, "Na tela, aceitar e rejeitar têm o mesmo formato, tamanho e cor.", evidencias)
    ressalva = f" Pela sua regra, pode ser ❌ ({', '.join(olhar)}): confira na foto." if olhar else ""
    return _item("B3", Conclusao.ATENCAO, f"Na tela, {'; '.join(diferencas)}.{ressalva}", evidencias)


def _parece_botao(m: dict) -> bool:
    fundo, borda = m["fundo"], m["borda"]
    return fundo == "imagem" or bool(fundo) and _diferentes(fundo, m["atras"]) or bool(borda) and _diferentes(borda, m["atras"])


def _mesma_aparencia(a: dict, b: dict) -> bool:
    preenchido = lambda m: m["fundo"] == "imagem" or bool(m["fundo"]) and _diferentes(m["fundo"], m["atras"])
    if preenchido(a) != preenchido(b):
        return False
    if preenchido(a):
        return a["fundo"] == b["fundo"] == "imagem" or "imagem" not in (a["fundo"], b["fundo"]) and not _diferentes(a["fundo"], b["fundo"])
    return bool(a["borda"] and b["borda"]) and not _diferentes(a["borda"], b["borda"])


def _diferentes(c1: list, c2: list) -> bool:
    return sum((x - y) ** 2 for x, y in zip(c1, c2)) ** 0.5 > 30


def _contraste(m: dict) -> float | None:
    fundo = m["fundo"] if m["fundo"] and m["fundo"] != "imagem" else m["atras"]
    if m["fundo"] == "imagem" or not m["letra"]:
        return None

    def luz(c):
        canais = [x / 255 for x in c]
        return sum(p * (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4) for p, x in zip((0.2126, 0.7152, 0.0722), canais))
    claro, escuro = sorted((luz(m["letra"]), luz(fundo)), reverse=True)
    return (claro + 0.05) / (escuro + 0.05)


def _distancia(a: dict, b: dict) -> float | None:
    """O espaço vazio entre os dois. None: estão em quadros diferentes da página."""
    if a.get("quadro") != b.get("quadro"):
        return None
    dx = max(b["x"] - (a["x"] + a["largura"]), a["x"] - (b["x"] + b["largura"]), 0)
    dy = max(b["y"] - (a["y"] + a["altura"]), a["y"] - (b["y"] + b["altura"]), 0)
    return max(dx, dy)


def _descrever(m: dict) -> str:
    hexa = lambda c: "#{:02x}{:02x}{:02x}".format(*map(round, c))
    fundo = "imagem" if m["fundo"] == "imagem" else hexa(m["fundo"]) if m["fundo"] and _diferentes(m["fundo"], m["atras"]) else "nenhum"
    borda = hexa(m["borda"]) if m["borda"] else "nenhuma"
    return (f"{m['texto']}: fundo {fundo}, borda {borda}, {round(m['largura'])} × {round(m['altura'])} px, "
            f"letra de {m['tamanho_da_letra']:g} px")


def avaliar_c1(antes: list[dict], depois: list[dict], guarda_a_escolha: re.Pattern | None = None) -> dict:
    existiam = {(c["nome"], c["dominio"]) for c in antes}

    def descrever(cookies):
        return [f"{c['nome']} ({c['dominio']}): {'já existia' if (c['nome'], c['dominio']) in existiam else 'novo'}" for c in cookies]

    certos = [c for c in depois if c["categoria"] not in (None, NECESSARIO, AMBIGUO)]
    # O cookie que nasce com a recusa e fala de consentimento guarda a própria recusa.
    da_escolha = [c for c in depois if guarda_a_escolha and (c["nome"], c["dominio"]) not in existiam and guarda_a_escolha.search(c["nome"])]
    duvidosos = [c for c in depois if c["categoria"] in (None, AMBIGUO) and c not in da_escolha]
    if certos:
        return _item("C1", Conclusao.NAO_CONFORME, "Há cookies não necessários depois da recusa.", descrever(certos))
    if duvidosos:
        return _item("C1", Conclusao.ATENCAO, "Sobraram cookies sem finalidade definida. É preciso classificá-los.", descrever(duvidosos))
    return _item("C1", Conclusao.CONFORME, "Só cookies necessários depois da recusa.")


def avaliar_c2(rastreadores: list[str], houve_envio: bool) -> dict:
    if rastreadores and not houve_envio:  # decisão da Sabrina, 15/12/2026
        return _item("C2", Conclusao.ATENCAO, "O site carrega script de rastreador depois da recusa, mas não foi visto envio de dados.", rastreadores)
    if rastreadores:
        return _item("C2", Conclusao.NAO_CONFORME, "O site chama rastreadores de terceiros depois da recusa.", rastreadores)
    return _item("C2", Conclusao.CONFORME, "Nenhum rastreador de terceiros depois da recusa.")


def _rastreadores(pedidos: list[tuple[str, str]], pagina: str, f: Ferramentas) -> tuple[list[str], bool]:
    """Endereços chamados e se algum pedido foi além de baixar um script."""
    site = dominio_registravel(urlsplit(pagina).hostname or "")
    achados, houve_envio = [], False
    for url, tipo in pedidos:
        if not url.startswith("http") or dominio_registravel(urlsplit(url).hostname or "") == site:
            continue
        if f.filtro.contem(url, pagina, (TIPOS.get(tipo, "other"),)) or any(
            _tem_sinal(url, f.sinais[g]) for g in ("publicidade", "redes_sociais")
        ):
            # G100 = o Google foi avisado da recusa e mede sem cookies.
            aviso = parse_qs(urlsplit(url).query).get("gcs")
            houve_envio = houve_envio or tipo != "script"
            achados.append(sem_parametros(url) + (f" (gcs={aviso[0][:10]})" if aviso else ""))
    return list(dict.fromkeys(achados)), houve_envio


def _cookies(pagina, f: Ferramentas) -> list[dict]:
    """Sem os valores: podem identificar o visitante."""
    return [
        {"nome": c["name"], "dominio": (d := c["domain"].lstrip(".")), "categoria": f.categoria(c["name"], d)}
        for c in pagina.context.cookies()
    ]


def _botoes(pagina):
    for quadro in pagina.frames:
        for n, botao in enumerate(quadro.locator(BOTOES).evaluate_all(JS_BOTOES, BOTOES)):
            if botao["serve"]:
                yield quadro, n, botao


def _achar(pagina, acao: Acao):
    return next((x for x in _botoes(pagina) if classificar_botao(x[2]["texto"]) == acao), None)


def _clicar(pagina, acao: Acao) -> str | None:
    achado = _achar(pagina, acao)
    if achado is None:
        return None
    quadro, n, botao = achado
    # Sem "force": se outro aviso cobrir o botão, é melhor falhar do que clicar no lugar errado.
    quadro.locator(BOTOES).nth(n).click(timeout=10_000)
    return f"{acao}: {' '.join(botao['texto'].split())}"


def _abrir(pagina, url: str, f: Ferramentas) -> None:
    pagina.goto(url, wait_until="domcontentloaded", timeout=60_000)
    f.esperar(pagina, f.espera_ms)


def _sem_resposta(ids: tuple[str, ...], motivo: str) -> list[dict]:
    return [_item(i, Conclusao.NAO_VERIFICADO, motivo) for i in ids]


def _item(id_: str, conclusao: Conclusao, justificativa: str, evidencias: list[str] | None = None) -> dict:
    return {"id": id_, "conclusao": conclusao, "justificativa": justificativa, "evidencias": evidencias or [], "confirmar": True}


def _agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def localizar_chrome() -> Path | None:
    """O Chrome que o WEC instala, na versão mais nova."""
    cache = Path(os.environ.get("PUPPETEER_CACHE_DIR") or Path.home() / ".cache" / "puppeteer") / "chrome"
    nomes = ("chrome.exe", "chrome", "Google Chrome for Testing")
    achados = [p for nome in nomes for p in cache.glob(f"*/**/{nome}") if p.is_file()]
    return max(achados, key=lambda p: [int(n) for n in re.findall(r"\d+", p.relative_to(cache).parts[0])], default=None)


def tem_o_que_clicar(coleta: Path) -> list[str]:
    """Botões de recusar ou configurar na página salva pela coleta."""
    pagina = coleta / "output" / "source.html"
    banner = detectar_banner(pagina.read_text(encoding="utf-8", errors="replace")).banner if pagina.exists() else None
    return [b.texto for b in banner.botoes if b.acao in (Acao.RECUSAR, Acao.CONFIGURAR)] if banner else []


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="auditor.robo")
    p.add_argument("amostra", type=Path)
    p.add_argument("--coleta", type=Path, required=True)
    p.add_argument("--cookie-db", type=Path, required=True)
    p.add_argument("--chrome", type=Path, required=True, help="chrome.exe usado pelo WEC")
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--municipio", action="append", help="só este site (pode repetir)")
    p.add_argument("--executar", action="store_true", help="visita os sites e clica")
    args = p.parse_args()

    sites = [
        (s, botoes) for s in ler_amostra(args.amostra)
        if not s.excluido and (not args.municipio or s.municipio in args.municipio)
        and (botoes := tem_o_que_clicar(args.coleta / s.pasta))
    ]
    for s, botoes in sites:
        print(f"{s.municipio}: {' · '.join(botoes)}")
    if not args.executar:
        print(f"{len(sites)} sites. Nada foi visitado: falta --executar.")
        return 0

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        navegador, agente = navegador_comum(pw, args.chrome)
        ferramentas = Ferramentas(
            lambda: navegador.new_context(user_agent=agente, locale="pt-BR", viewport={"width": 1280, "height": 900}),
            FiltroEasyPrivacy(), categorias_da_base(args.cookie_db), json.loads(SINAIS.read_text(encoding="utf-8")),
        )
        for s, _ in sites:
            destino = args.saida / s.pasta / "robo.json"
            if destino.exists():
                print(f"{s.municipio}: já feito")
                continue
            registro = {"municipio": s.municipio} | examinar(s.url, destino.parent, ferramentas)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"{s.municipio}: " + (registro.get("erro") or " ".join(f"{i['id']}={i['conclusao']}" for i in registro["itens"])))
        navegador.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
