"""Robô dos itens que exigem clique: segundo nível do banner e o que sobra depois de recusar.

python -m auditor.robo amostra.csv --coleta saida/coleta --cookie-db cookie-db-pt.json --chrome chrome.exe --saida pasta [--executar]

Sem --executar, só lista os sites que seriam visitados. Nunca clica em "Aceitar".
Cada resposta é uma sugestão, para uma pessoa confirmar nas capturas. Quando o
robô não reconhece a tela, responde "não verificado": a falha pode ser dele.
"""

import argparse
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .banner import SELETOR_BOTOES, SELETOR_BOTOES_IMPROVISADOS, Acao, classificar_botao, detectar_banner
from .coletor import ler_amostra
from .normalizador import FiltroEasyPrivacy, dominio_registravel
from .politicas import _simples, navegador_comum
from .regras import AMBIGUO, NECESSARIO, SINAIS, Conclusao, _tem_sinal, sem_parametros
from .robots import conferir_robots

BOTOES = f"{SELETOR_BOTOES}, {SELETOR_BOTOES_IMPROVISADOS}"
OPCOES = "input[type=checkbox], [role=switch], [role=checkbox]"
NECESSARIA = re.compile(r"(?<!nao )(?<!nao-)\b(estritamente|necessari|essencia|obrigatori|indispensave)\w*")
MUDAR_ESCOLHA = re.compile(r"cookie|consent|privacidade")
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
  const texto = (bloco.innerText || '').trim().replace(/\\s+/g, ' ');
  // A caixa original costuma ficar invisível, com um desenho no lugar.
  const aparece = [e, e.labels?.[0], pai(e)].some(x => x && visivel(x));
  return {
    nome: (rotulo.trim() || texto).replace(/\\s+/g, ' ').slice(0, 80), texto: texto.slice(0, 600),
    marcada: e.checked ?? e.getAttribute('aria-checked') === 'true',
    travada: !!e.disabled || e.getAttribute('aria-disabled') === 'true',
    serve: aparece && deCookies(e),
  };
})}"""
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
        except Exception as erro:  # um site com problema não pode parar os outros
            motivo = f"O robô falhou: {str(erro).splitlines()[0]}"
            registro["itens"] += [_item(i, Conclusao.NAO_VERIFICADO, motivo) for i in ids]
        finally:
            contexto.close()
    return registro | {"fim": _agora()}


def _segundo_nivel(pagina, url: str, pasta: Path, f: Ferramentas, registro: dict) -> list[dict]:
    _abrir(pagina, url, f)
    pagina.screenshot(path=pasta / "1-antes.png")
    itens = [_b8(pagina.evaluate(JS_COBERTA))]
    antes = pagina.url.split("#")[0]
    texto = _clicar(pagina, Acao.CONFIGURAR)
    if texto is None:
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), "Nenhum botão de configurar à vista (ver B4).")
    registro["cliques"].append(texto)
    pagina.wait_for_timeout(min(f.espera_ms, 3_000))
    pagina.screenshot(path=pasta / "2-configurar.png")
    if pagina.url.split("#")[0] != antes:
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), f"O botão levou a outra página: {sem_parametros(pagina.url)}")
    opcoes = [o for quadro in pagina.frames for o in quadro.locator(OPCOES).evaluate_all(JS_OPCOES, OPCOES) if o["serve"]]
    registro["opcoes"] = [{k: v for k, v in o.items() if k != "serve"} for o in opcoes]
    if not opcoes:
        return itens + _sem_resposta(("B5", "B6", "B7", "B10"), "O robô não reconheceu opções depois do clique. Ver 2-configurar.png.")
    return itens + avaliar_opcoes(opcoes)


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
    _abrir(pagina, url, f)
    antes = _cookies(pagina, f)
    texto = _clicar(pagina, Acao.RECUSAR)
    if texto is None:
        return _sem_resposta(ids, "Nenhum botão de recusar à vista (ver B2).")
    registro["cliques"].append(texto)
    pagina.wait_for_timeout(min(f.espera_ms, 3_000))
    pagina.screenshot(path=pasta / "3-recusado.png")

    # Sai da página antes de escutar: ao fechar, ela ainda pode enviar dados.
    pagina.goto("about:blank")
    pagina.wait_for_timeout(min(f.espera_ms, 1_000))
    pedidos = []
    pagina.on("request", lambda r: pedidos.append((r.url, r.resource_type)))
    _abrir(pagina, url, f)
    pagina.screenshot(path=pasta / "4-recarregado.png")
    depois = _cookies(pagina, f)
    rastreadores, houve_envio = _rastreadores(pedidos, pagina.url, f)
    registro |= {"cookies_antes": antes, "cookies_depois": depois, "rastreadores_depois": rastreadores, "houve_envio": houve_envio}
    if _achar(pagina, Acao.RECUSAR):
        return _sem_resposta(ids, "O banner voltou depois de recarregar: a recusa pode não ter sido guardada. Ver 4-recarregado.png.")
    return [_b9(pagina), avaliar_c1(antes, depois), avaliar_c2(rastreadores, houve_envio)]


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


def avaliar_c1(antes: list[dict], depois: list[dict]) -> dict:
    existiam = {(c["nome"], c["dominio"]) for c in antes}

    def descrever(cookies):
        return [f"{c['nome']} ({c['dominio']}): {'já existia' if (c['nome'], c['dominio']) in existiam else 'novo'}" for c in cookies]

    certos = [c for c in depois if c["categoria"] not in (None, NECESSARIO, AMBIGUO)]
    duvidosos = [c for c in depois if c["categoria"] in (None, AMBIGUO)]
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
    pagina.wait_for_timeout(f.espera_ms)


def _sem_resposta(ids: tuple[str, ...], motivo: str) -> list[dict]:
    return [_item(i, Conclusao.NAO_VERIFICADO, motivo) for i in ids]


def _item(id_: str, conclusao: Conclusao, justificativa: str, evidencias: list[str] | None = None) -> dict:
    return {"id": id_, "conclusao": conclusao, "justificativa": justificativa, "evidencias": evidencias or [], "confirmar": True}


def _agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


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
