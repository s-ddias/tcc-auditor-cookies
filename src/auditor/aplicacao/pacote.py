"""Junta o que a prefeitura baixa: banner, política, código e a folha para a TI.

Com pendência, tudo sai marcado como incompleto: nome do arquivo, folha,
política e código.
"""

import io
import re
import zipfile
from datetime import date
from html import escape

from ..rascunho import AVISO, NOMES
from . import pendencias
from .recursos import TODAS
from .trabalho import Trabalho

FOLHA = "1-instrucoes-para-a-TI.html"
BLOQUEIO = "2-codigo-do-bloqueio.txt"
BANNER = "3-codigo-do-banner.txt"
POLITICA = "4-politica-de-cookies.html"
O_QUE_FALTA = "0-INCOMPLETO-leia-o-que-falta.txt"
SITUACOES = {pendencias.DEPOIS: "deixada para depois", pendencias.NOVA: "sem resposta"}


def nome_do_pacote(trabalho: Trabalho) -> str:
    site = re.sub(r"[^\w.-]", "-", trabalho.site.removeprefix("www.")) or "site"
    return f"cookies-{site}{'' if trabalho.completo else '-INCOMPLETO'}.zip"


def arquivos(trabalho: Trabalho) -> dict[str, str]:
    prontos = {FOLHA: gerar_folha(trabalho)}
    if trabalho.categorias:
        prontos[BLOQUEIO] = trabalho.bloqueio.html + "\n"
        prontos[BANNER] = trabalho.banner + "\n"
    prontos[POLITICA] = trabalho.politica(_quadro_da_politica(trabalho))
    if not trabalho.completo:
        prontos = {O_QUE_FALTA: listar_o_que_falta(trabalho)} | prontos
    return prontos


def compactar(trabalho: Trabalho) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as zip_:
        for nome, texto in arquivos(trabalho).items():
            # A marca no começo faz o Bloco de Notas mostrar os acentos certos. Num HTML ela não faz falta.
            zip_.writestr(nome, texto.encode("utf-8-sig" if nome == O_QUE_FALTA else "utf-8"))
    return memoria.getvalue()


def listar_o_que_falta(trabalho: Trabalho) -> str:
    linhas = [
        f"PACOTE INCOMPLETO: {trabalho.site}", "",
        "Não publique ainda. Falta responder:", "",
    ]
    for p in trabalho.faltam:
        linhas.append(f"- {p.pergunta}")
        linhas.append(f"  Situação: {SITUACOES[trabalho.situacao(p)]}. Quem costuma saber: {p.quem_sabe}.")
    if trabalho.sem_classificacao:
        linhas += [
            "", "Enquanto estes recursos não forem classificados, eles carregam sem pedir permissão:",
            *(f"- {r.nome} ({', '.join(r.hosts)})" for r in trabalho.sem_classificacao),
        ]
    linhas += ["", "Para continuar, abra a ferramenta no mesmo navegador: o trabalho fica guardado nele.", "", AVISO, ""]
    return "\r\n".join(linhas)


def _quadro_da_politica(trabalho: Trabalho) -> str:
    """Aviso que o cidadão veria se alguém publicasse antes da hora."""
    if trabalho.completo:
        return (
            "<!-- Publique esta página só depois que o bloqueio estiver funcionando no site. Antes disso, o texto "
            "seria falso (LGPD, art. 9º, § 1º). Mantenha o banner nesta página: os botões dependem dele. -->"
        )
    return (
        '<div class="aviso"><h2>Política incompleta: não publique</h2>'
        "<p>Os trechos em amarelo e em azul ainda dependem de resposta. "
        "Quando não faltar nada, baixe o pacote de novo: a política vem sem este aviso.</p></div>"
    )


# Folha para a TI


def gerar_folha(trabalho: Trabalho) -> str:
    partes = [
        "<h1>Como instalar o banner de cookies</h1>",
        f'<p class="suave">Site: {escape(trabalho.site)}. Gerado em {date.today():%d/%m/%Y}. '
        "Para a equipe que mantém o site.</p>",
        _incompleto(trabalho),
    ]
    partes += _com_banner(trabalho) if trabalho.categorias else [
        ("<p>Por enquanto, nada no site depende de permissão, mas há recursos sem resposta. "
         if trabalho.sem_classificacao else "<p>Pelas respostas dadas, o site só usa cookies necessários. ")
        + f"Por isso, não há banner nem código para instalar: só a página <code>{POLITICA}</code>.</p>"
    ]
    partes.append(f'<p class="suave">{AVISO}</p>')
    return (
        '<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Instruções para a TI</title>\n<style>{_ESTILO}</style>\n</head>\n<body>\n"
        + "\n".join(p for p in partes if p) + "\n</body>\n</html>\n"
    )


def _incompleto(trabalho: Trabalho) -> str:
    if trabalho.completo:
        return ""
    itens = "".join(f"<li>{escape(p.pergunta)}</li>" for p in trabalho.faltam)
    return (
        '<div class="alerta"><h2>Pacote incompleto: ainda não publique</h2>'
        "<p>Serve para testar em um ambiente separado. Antes de publicar, falta responder:</p>"
        f"<ul>{itens}</ul></div>"
    )


def _com_banner(trabalho: Trabalho) -> list[str]:
    numeros = iter(range(1, 10))
    return [
        "<h2>Em resumo</h2><ol>"
        "<li>Faça tudo primeiro em uma cópia de teste do site.</li>"
        "<li>Cole o código do bloqueio, troque as linhas indicadas e cole o código do banner.</li>"
        "<li>Faça o teste do fim desta folha.</li>"
        "<li>Só então publique o site e a política, juntos.</li></ol>",
        f"<h2>Mudança {next(numeros)}: cole o bloqueio no começo da página</h2>"
        f"<p>Abra <code>{BLOQUEIO}</code>, copie tudo e cole dentro do <code>&lt;head&gt;</code>, logo depois da linha "
        "<code>meta charset</code> e <strong>antes de qualquer outro código</strong>. Faça isso no modelo que todas as "
        "páginas usam.</p>"
        + _antes_e_depois(
            '<head>\n  <meta charset="utf-8">\n  <title>Prefeitura</title>',
            '<head>\n  <meta charset="utf-8">\n  [cole aqui o código do bloqueio]\n  <title>Prefeitura</title>',
            "[cole aqui o código do bloqueio]"),
        f"<h2>Mudança {next(numeros)}: troque <code>src</code> por <code>data-cookies-src</code></h2>"
        "<p>Nas linhas abaixo, o navegador busca o arquivo antes que o bloqueio consiga agir. Com a troca, ele espera "
        "a escolha da pessoa. Os endereços no seu site podem ter outros códigos: procure pelo trecho indicado.</p>"
        + _trocas(trabalho)
        + "<p>A regra vale também para <code>iframe</code> e <code>img</code>. Em "
        "<code>&lt;link rel=\"stylesheet\"&gt;</code>, troque <code>href</code> por <code>data-cookies-src</code>.</p>",
        f"<h2>Mudança {next(numeros)}: cole o banner no fim da página</h2>"
        f"<p>Abra <code>{BANNER}</code>, copie tudo e cole logo antes de <code>&lt;/body&gt;</code>.</p>"
        + _antes_e_depois(
            "  </footer>\n</body>", "  </footer>\n  [cole aqui o código do banner]\n</body>",
            "[cole aqui o código do banner]"),
        f"<h2>Mudança {next(numeros)}: publique a política</h2>"
        + _onde_publicar(trabalho)
        + " Essa página também precisa do bloqueio e do banner: os botões dela dependem deles. Se já existe outro "
        "banner de cookies no site, retire o antigo.</p>",
        _teste(trabalho),
        _limites(trabalho),
    ]


def _onde_publicar(trabalho: Trabalho) -> str:
    endereco = escape(trabalho.preenchimento.resposta("politica.endereco", ""))
    if trabalho.preenchimento.resposta("politica.mesma", "") == pendencias.SIM and endereco:
        return (f"<p>Acrescente o conteúdo de <code>{POLITICA}</code> na página da Política de Privacidade, em "
                f"<code>{endereco}</code>.")
    return f"<p>Use o conteúdo de <code>{POLITICA}</code> em uma página do site" + (
        f", no endereço <code>{endereco}</code>" if endereco else "") + "."


def _antes_e_depois(antes: str, depois: str, destaque: str) -> str:
    marcado = escape(depois).replace(escape(destaque), f"<mark>{escape(destaque)}</mark>")
    return (
        f'<div class="par"><div><h4>Antes</h4><pre>{escape(antes)}</pre></div>'
        f"<div><h4>Depois</h4><pre>{marcado}</pre></div></div>"
    )


def _trocas(trabalho: Trabalho) -> str:
    vistos, blocos = set(), []
    for s in trabalho.servicos:
        chave = (s["nome"], s["trecho"])
        # Um serviço pode ter vários endereços: a linha para trocar é uma só.
        if chave in vistos or (not s["trecho"] and any(nome == s["nome"] for nome, _ in vistos)):
            continue
        vistos.add(chave)
        quando = ("só quando a pessoa aceita todos os opcionais" if s["categoria"] == TODAS
                  else f"quando a pessoa permite “{NOMES[s['categoria']]}”")
        linhas = [f"<h3>{escape(s['nome'])}</h3><p>Liga {quando}."]
        if s["trecho"]:
            procure = s["dominios"][0] + (s.get("caminho") or "")
            linhas.append(f" Procure por <code>{escape(procure)}</code>.</p>")
            atributo = re.search(r"\ssrc=", s["trecho"])
            depois = s["trecho"].replace(" src=", " data-cookies-src=", 1) if atributo else s["trecho"]
            linhas.append(_antes_e_depois(s["trecho"], depois, "data-cookies-src"))
        else:
            linhas.append(" O trecho comum dele não precisa de mudança: o bloqueio já segura.</p>")
        if s.get("cuidado"):
            linhas.append(f"<p><strong>Cuidado:</strong> {escape(s['cuidado'])}</p>")
        blocos.append("".join(linhas))
    return "\n".join(blocos) or "<p>Nenhuma linha para trocar com o que a auditoria viu.</p>"


def _teste(trabalho: Trabalho) -> str:
    nomes = ", ".join(dict.fromkeys(escape(s["nome"]) for s in trabalho.servicos)) or "os recursos opcionais"
    return (
        "<h2>Teste antes de publicar</h2><ol>"
        "<li>Abra a página em uma janela anônima. O banner precisa aparecer.</li>"
        "<li>Aperte F12, abra a aba “Rede” (Network) e recarregue a página. Antes da escolha, não pode haver "
        f"pedido para: {nomes}.</li>"
        "<li>Clique em “Rejeitar” e recarregue. Continua sem esses pedidos.</li>"
        "<li>Clique em “Preferências de cookies” e aceite. Agora os pedidos aparecem.</li>"
        "<li>Volte em “Preferências de cookies” e rejeite. Os pedidos param, e os cookies conhecidos somem "
        "da aba “Aplicativo” (Application).</li>"
        "<li>Na aba “Console”, veja se há avisos que começam com “[Bloqueio de cookies]”. Eles dizem o que "
        "ainda precisa mudar.</li></ol>"
        "<p>Depois de publicar, peça uma nova auditoria: ela confirma se o site faz o que a política promete.</p>"
    )


def _limites(trabalho: Trabalho) -> str:
    proprios = [
        c["nome"] for c in trabalho.dados["cookies"]
        if c["situacao"] == "gravado" and c["origem_propria"] and c["categoria"] in trabalho.categorias
    ]
    aviso = (
        f"<li><strong>Cookies criados pelo próprio site ({escape(', '.join(proprios))}):</strong> o código apaga os que "
        "conhece, mas o sistema do site pode criá-los de novo. Mude o sistema para só criá-los depois do aceite.</li>"
        if proprios else ""
    )
    return (
        "<h2>O que este código não faz</h2><ul>" + aviso
        + "<li>Não segura pedidos que outro script faz em segundo plano (<code>fetch</code>, <code>sendBeacon</code>), "
        "só os arquivos que a página carrega.</li>"
        "<li>Não apaga cookies guardados no endereço de outras empresas nem os marcados como <code>HttpOnly</code>.</li>"
        "<li>Se o site usa uma política de segurança de conteúdo (CSP) que proíbe código dentro da página, "
        "será preciso liberar estes dois trechos.</li>"
        "<li>A auditoria viu só a página inicial. Outras páginas podem ter outros recursos.</li></ul>"
        "<h2>Quando o banner volta a aparecer para todos</h2>"
        "<p>Não precisa fazer nada. Quando a prefeitura mudar o uso dos dados e gerar o pacote de novo, os dois códigos vêm "
        "com outra versão, e o banner pergunta outra vez. Correção de texto não muda a versão. Por isso, troque sempre os "
        "dois códigos e a política juntos.</p>"
    )


_ESTILO = """
body { font: 16px/1.55 system-ui, "Segoe UI", sans-serif; max-width: 56rem; margin: 2rem auto; padding: 0 1.25rem; color: #1f2933; }
h1, h2, h3, h4 { line-height: 1.3; } h2 { margin-top: 2.25rem; } h3 { margin: 1.5rem 0 .25rem; } h4 { margin: 0 0 .25rem; font-size: .9rem; }
li { margin: .35rem 0; } code, pre { font-family: Consolas, monospace; font-size: .9rem; } code { background: #eef2f6; padding: .05rem .25rem; overflow-wrap: anywhere; }
pre { margin: 0; padding: .75rem; background: #f5f7f9; border: 1px solid #d9dee4; white-space: pre-wrap; overflow-wrap: anywhere; }
.par { display: grid; gap: .75rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr)); margin: .75rem 0 1rem; }
mark { background: #ffe9a8; } .suave { color: #52606d; }
.alerta { border: 2px solid #b7791f; background: #fffaf0; padding: .25rem 1.25rem .75rem; margin: 1.25rem 0; } .alerta h2 { margin-top: .75rem; font-size: 1.2rem; }
@media print { body { margin: 0; max-width: none; } .par, li, .alerta { break-inside: avoid; } }
"""
