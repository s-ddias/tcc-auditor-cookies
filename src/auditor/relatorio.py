"""Gera o relatório de um site em HTML, a partir dos dados montados em saida.py.

O arquivo é único e não carrega nada de fora: abre sem internet e não contata
terceiros. Todo texto vindo do site passa por escape.
"""

import base64
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .normalizador import Situacao
from .regras import AMBIGUO, DESEMPENHO, NECESSARIO, PUBLICIDADE, Conclusao

ROTULOS = {
    Conclusao.NAO_CONFORME: ("❌", "Não conforme"),
    Conclusao.ATENCAO: ("⚠️", "Atenção"),
    Conclusao.CONFORME: ("✅", "Conforme"),
    Conclusao.NAO_VERIFICADO: ("➖", "Não verificado"),
    Conclusao.DESCRITIVO: ("📋", "Só informa"),
}

BLOCOS = {
    "A": ("Antes de qualquer clique", "O que o site já faz quando a página abre, antes de a pessoa escolher."),
    "B": ("Banner de cookies", "Sugestões a partir do código da página. Confirme cada item na captura de tela."),
}

O_QUE_FAZER = {
    "A1": "Carregar esses cookies só depois que a pessoa aceitar. Se vierem de vídeo ou mapa incorporado, "
          "carregar o conteúdo só após o aceite ou um clique.",
    "A2": "Remover o recurso, se não for necessário ao serviço público, ou ativá-lo só após o consentimento.",
    "A3": "Verificar a base legal da medição. Se houver ligação com publicidade, desligar esse recurso. "
          "Ferramenta própria, com dados agregados, é alternativa.",
    "A4": "Confirmar se os dados são agregados, se a base legal está informada e se há como se opor.",
    "A6": "Conferir se a informação gravada identifica a pessoa e se é necessária.",
    "B1": "Conferir se o banner aparece para quem visita o site. Se não houver, incluir um.",
    "B2": "Incluir um botão para rejeitar no primeiro nível do banner.",
    "B3": "Dar ao botão de rejeitar o mesmo destaque do botão de aceitar.",
    "B4": "Incluir um segundo nível, com escolha por categoria e não necessários desligados por padrão.",
    "B11": "Retirar do texto a ideia de que continuar navegando é concordar.",
}

# Quando a finalidade é incerta, corrigir o site seria precipitado.
O_QUE_FAZER_COM_ATENCAO = O_QUE_FAZER | {
    "A1": "Descobrir para que servem esses cookies e classificá-los, antes de decidir.",
    "A2": "Descobrir para que servem esses cookies e classificá-los, antes de decidir.",
    "B3": "Comparar os botões na captura. Se rejeitar tiver menos destaque, igualar os dois.",
}

CATEGORIAS = {
    NECESSARIO: ("Necessários", "Indispensáveis ao funcionamento ou à segurança do site."),
    "funcionalidade": ("Funcionalidade", "Guardam preferências da pessoa."),
    DESEMPENHO: ("Analíticos ou de desempenho", "Medem como o site é usado."),
    PUBLICIDADE: ("Publicidade", "Servem para anúncios ou perfil de interesse."),
    AMBIGUO: ("Funcional ou necessário (a revisar)", "A base de cookies não separa os dois: uma pessoa precisa decidir."),
    None: ("Sem classificação", "Não estão na base de cookies: uma pessoa precisa classificar."),
}

NAO_AVALIADOS = (
    "Banner: categorias por finalidade, caixas pré-marcadas, acesso sem aceitar, como mudar a escolha e "
    "excesso de opções (B5 a B10).",
    "O que acontece depois de recusar (C1 e C2).",
    "Política de cookies ou de privacidade (D1 a D9).",
    "Base legal declarada e consentimento não compulsório no serviço público (E1 e E2).",
)

ESTILO = """
:root { --texto: #1f2933; --suave: #52606d; --linha: #d9dee4; --fundo: #f5f7f9; --destaque: #0b5c8a;
  --nao_conforme: #b42318; --atencao: #8a5a00; --conforme: #1a7041; --neutro: #52606d; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--fundo); color: var(--texto); font: 16px/1.55 system-ui, "Segoe UI", sans-serif; }
main { max-width: 54rem; margin: 0 auto; padding: 2rem 1.25rem 4rem; }
h1 { font-size: 1.7rem; line-height: 1.25; margin: 0 0 .25rem; overflow-wrap: anywhere; }
h2 { font-size: 1.25rem; margin: 2.5rem 0 .25rem; }
h3 { font-size: 1rem; margin: 0; }
p { margin: .35rem 0; }
ul { margin: .35rem 0; padding-left: 1.25rem; }
li, td { overflow-wrap: anywhere; }
.suave { color: var(--suave); }
.aviso { background: #fff; border: 1px solid var(--linha); border-left: 4px solid var(--destaque); padding: .75rem 1rem; margin: 1rem 0; }
.aviso.alerta { border-left-color: var(--atencao); }
.item { background: #fff; border: 1px solid var(--linha); border-radius: 6px; padding: 1rem; margin: .75rem 0; }
.topo { display: flex; gap: .75rem; justify-content: space-between; align-items: baseline; flex-wrap: wrap; }
.selo { font-weight: 600; white-space: nowrap; color: var(--neutro); }
.nao_conforme { color: var(--nao_conforme); } .atencao { color: var(--atencao); } .conforme { color: var(--conforme); }
.base { font-size: .875rem; color: var(--suave); }
details { margin: .35rem 0; } summary { cursor: pointer; color: var(--destaque); }
.tabela { overflow-x: auto; background: #fff; border: 1px solid var(--linha); border-radius: 6px; margin: .5rem 0 1.25rem; }
table { border-collapse: collapse; width: 100%; font-size: .9rem; }
th, td { text-align: left; padding: .5rem .75rem; border-bottom: 1px solid var(--linha); vertical-align: top; }
tr:last-child td { border-bottom: 0; }
td.numero, th.numero { text-align: right; }
img { max-width: 100%; border: 1px solid var(--linha); }
@media print { body { background: #fff; } main { max-width: none; padding: 0; } .item, tr { break-inside: avoid; }
  details::details-content { content-visibility: visible; block-size: auto; } }
"""


def gerar_relatorio(dados: dict, captura: Path | None = None) -> str:
    itens = dados["itens"]
    site = urlsplit(dados["site"]["url_final"]).hostname or dados["site"]["url_final"]
    partes = [
        f"<h1>Cookies em {escape(site)}</h1>",
        f'<p class="suave">Página inicial visitada em {_data(dados["coleta"]["inicio"])}, sem nenhum clique.</p>',
        f'<p class="aviso"><strong>Importante:</strong> {escape(dados["aviso"])}</p>',
        _alertas(dados),
        _resumo(itens),
        _prioridades(itens),
        *(_bloco(letra, itens) for letra in BLOCOS),
        _captura(captura),
        _cookies(dados["cookies"]),
        "<h2>O que este relatório não avalia</h2><p>Estes pontos precisam de conferência manual:</p>",
        _lista(NAO_AVALIADOS),
        _metodo(dados),
    ]
    return (
        '<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Relatório de cookies: {escape(site)}</title>\n<style>{ESTILO}</style>\n</head>\n"
        f"<body>\n<main>\n{chr(10).join(p for p in partes if p)}\n</main>\n</body>\n</html>\n"
    )


def _alertas(dados: dict) -> str:
    coleta = dados["coleta"]
    alertas = []
    if coleta["paginas_com_falha"]:
        alertas.append("A página não carregou. Nada foi avaliado: repita a coleta.")
    if coleta["pagina_incompleta"]:
        alertas.append(
            "O site recusou uma das aberturas da página. O resultado pode misturar a página real com a de "
            "bloqueio: repita a coleta."
            if (coleta["scripts_e_estilos"] or {}).get("pagina_recusada")
            else "A página carregou incompleta. Os problemas achados valem, mas pode haver outros: repita a coleta."
        )
    if not coleta["usou_base_de_cookies"]:
        alertas.append("A coleta foi feita sem a base de cookies, e parte dos itens ficou sem verificar.")
    return "".join(f'<p class="aviso alerta">⚠️ {a}</p>' for a in alertas)


def _resumo(itens: list[dict]) -> str:
    # Contagem por bloco, sem nota: decisão do projeto, para não parecer ranking.
    colunas = (Conclusao.NAO_CONFORME, Conclusao.ATENCAO, Conclusao.CONFORME, Conclusao.NAO_VERIFICADO)
    cabecalho = "".join(f'<th class="numero">{" ".join(ROTULOS[c])}</th>' for c in colunas)
    linhas = ""
    for letra, (titulo, _) in BLOCOS.items():
        conclusoes = [i["conclusao"] for i in itens if i["id"].startswith(letra)]
        numeros = "".join(f'<td class="numero">{conclusoes.count(c)}</td>' for c in colunas)
        linhas += f"<tr><td>{titulo}</td>{numeros}</tr>"
    return (
        "<h2>Resumo</h2>"
        f'<div class="tabela"><table><thead><tr><th>Parte</th>{cabecalho}</tr></thead><tbody>{linhas}</tbody></table></div>'
        '<p class="suave">⚠️ Atenção não é irregularidade: significa que uma pessoa precisa analisar.</p>'
    )


def _prioridades(itens: list[dict]) -> str:
    problemas = [i for i in itens if i["conclusao"] == Conclusao.NAO_CONFORME]
    if not problemas:
        return "<h2>O que corrigir primeiro</h2><p>Nenhum item ficou como não conforme. Veja os itens com atenção.</p>"
    linhas = "".join(
        f'<li><strong>{escape(i["titulo"])} ({i["id"]}).</strong> {O_QUE_FAZER[i["id"]]}</li>' for i in problemas
    )
    return f"<h2>O que corrigir primeiro</h2><ol>{linhas}</ol>"


def _bloco(letra: str, itens: list[dict]) -> str:
    titulo, explicacao = BLOCOS[letra]
    cartoes = "".join(_item(i) for i in itens if i["id"].startswith(letra))
    return f'<h2>{titulo}</h2><p class="suave">{explicacao}</p>{cartoes}'


def _item(i: dict) -> str:
    simbolo, rotulo = ROTULOS[i["conclusao"]]
    partes = [
        f'<div class="topo"><h3>{i["id"]}. {escape(i["titulo"])}</h3>'
        f'<span class="selo {i["conclusao"]}">{simbolo} {rotulo}</span></div>',
        f'<p>{escape(i["justificativa"])}</p>',
    ]
    if i["evidencias"]:
        lista = _lista(i["evidencias"])
        if len(i["evidencias"]) > 5:
            lista = f'<details><summary>Ver lista ({len(i["evidencias"])})</summary>{lista}</details>'
        partes.append(lista)
    if i["conclusao"] == Conclusao.ATENCAO:  # os não conformes já estão nas prioridades
        partes.append(f'<p><strong>O que fazer:</strong> {O_QUE_FAZER_COM_ATENCAO[i["id"]]}</p>')
    if i["base_legal"]:
        partes.append(f'<p class="base"><strong>Base:</strong> {escape("; ".join(i["base_legal"]))}.</p>')
    return f'<section class="item">{"".join(partes)}</section>'


def _captura(captura: Path | None) -> str:
    if not captura or not captura.exists():
        return ""
    imagem = base64.b64encode(captura.read_bytes()).decode()
    return (
        "<h2>Captura de tela</h2>"
        '<p class="suave">Use para confirmar os itens do banner. Pode conter dados pessoais exibidos pelo site.</p>'
        f'<img alt="Topo da página inicial no momento da coleta" src="data:image/png;base64,{imagem}">'
    )


def _cookies(cookies: list[dict]) -> str:
    gravados = [c for c in cookies if c["situacao"] == Situacao.GRAVADO]
    if not gravados:
        return "<h2>Cookies encontrados</h2><p>Nenhum cookie ficou gravado.</p>"
    partes = [f"<h2>Cookies encontrados ({len(gravados)})</h2>"]
    for categoria, (nome, explicacao) in CATEGORIAS.items():
        grupo = [c for c in gravados if c["categoria"] == categoria]
        if grupo:
            linhas = "".join(_linha_do_cookie(c) for c in grupo)
            partes.append(
                f'<h3>{nome}</h3><p class="suave">{explicacao}</p><div class="tabela"><table><thead><tr>'
                "<th>Cookie</th><th>Domínio</th><th>Criado por</th><th>Validade</th>"
                f"</tr></thead><tbody>{linhas}</tbody></table></div>"
            )
    return "".join(partes)


def _linha_do_cookie(c: dict) -> str:
    origem = urlsplit(c["origem"]).hostname if c["origem"] else None
    tipo = "próprio" if c["dominio_proprio"] else "terceiro"
    criador = {True: "o próprio site", False: f"terceiro ({origem})", None: "não identificado"}[c["origem_propria"]]
    return (
        f'<tr><td>{escape(c["nome"])}</td><td>{escape(c["dominio"])} ({tipo})</td>'
        f"<td>{escape(criador)}</td><td>{descrever_validade(c)}</td></tr>"
    )


def descrever_validade(c: dict) -> str:
    if c["sessao"]:
        return "até fechar o navegador"
    dias = c["validade_dias"]
    if dias is None:
        return "não informada"
    if dias < 1:
        return "menos de 1 dia"
    return "1 dia" if round(dias) == 1 else f"{round(dias)} dias"


def _metodo(dados: dict) -> str:
    v = dados["versoes"]
    situacoes = dados["cookies_por_situacao"]
    return (
        "<h2>Como foi feito</h2>"
        "<p>O Website Evidence Collector abriu a página inicial num navegador, sem clicar em nada. "
        "O auditor analisou o que foi gravado e os endereços contatados.</p>"
        f'<p>Fora da contagem: tentativas de cookie recusadas pelo navegador ({situacoes["rejeitado"]}) '
        f'e cookies que não estavam mais gravados no fim ({situacoes["temporario"]}).</p>'
        "<details><summary>Versões usadas</summary>"
        + _lista(f"{nome.replace('_', ' ')}: {valor or 'não informada'}" for nome, valor in v.items())
        + "</details>"
    )


def _lista(textos) -> str:
    return f'<ul>{"".join(f"<li>{escape(t)}</li>" for t in textos)}</ul>'


def _data(inicio: str | None) -> str:
    if not inicio:
        return "data não informada"
    return datetime.fromisoformat(inicio).astimezone().strftime("%d/%m/%Y às %H:%M")
