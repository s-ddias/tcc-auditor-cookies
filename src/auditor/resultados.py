"""Monta a página, os gráficos e a tabela com os resultados da amostra."""

import csv
import io
from dataclasses import dataclass
from html import escape
from pathlib import Path

from .agregador import (
    EXCLUIDO, ITENS_A, ITENS_B, MINIMO_DE_SITES, SEM_AVALIACAO, SEM_REGISTRO, VALIDO, Agregado, conferir_nomes,
)
from .coletor import Status
from .graficos import CONCLUSOES, barras, barras_empilhadas, porcentagem
from .regras import ITENS, Conclusao
from .regras_banner import TITULOS
from .relatorio import ESTILO
from .saida import AVISO

SITUACOES = {
    VALIDO: "Com coleta válida",
    EXCLUIDO: "Excluídos da amostra antes da coleta",
    Status.BLOQUEADO_ROBOTS: "Bloqueados pelo robots.txt na coleta",
    Status.ROBOTS_NAO_CONFERIDO: "Robots.txt não conferido",
    Status.PAGINA_COM_ERRO: "Página com erro",
    Status.PAGINA_INCOMPLETA: "Página incompleta, bloqueada ou em manutenção",
    Status.FALHA: "Falha na coleta",
    SEM_AVALIACAO: "Coletados, mas ainda sem avaliação",
    SEM_REGISTRO: "Ainda não coletados",
}
CONFERIR = "Sugestão não conferida: uma pessoa ainda precisa validar cada banner na captura de tela."
CONFERIDO = "Banners conferidos nas capturas de tela, com ajuda de IA."


@dataclass(frozen=True)
class Quadro:
    """Um gráfico, com a tabela dos mesmos números."""

    arquivo: str
    titulo: str
    nota: str
    svg: str
    linhas: tuple[tuple[str, str, int, int], ...]  # rótulo, resultado, quantidade, total


def montar_quadros(a: Agregado) -> list[Quadro]:
    a_coletar = a.total - a.situacoes.get(EXCLUIDO, 0) - a.situacoes.get(Status.BLOQUEADO_ROBOTS, 0)
    dos_validos = f"Base: {a.validos} site(s) com coleta válida."
    fora = a.com_banner - a.banners_na_conta
    conferencia = CONFERIDO if a.banners_conferidos else CONFERIR
    do_banner = (
        f"Base: {a.banners_na_conta} site(s) com banner encontrado"
        + (f", sem contar {fora} sem indício de cookies não necessários" if fora else "") + f". {conferencia}"
    )
    return [
        _simples("0-resumo", "Resumo: terceiros antes de qualquer clique (A1 a A3)",
                 f"{dos_validos} Cada site conta uma vez, pelo pior resultado entre cookies de terceiros não "
                 "necessários, publicidade ou redes sociais e medição por terceiros. Atenção não é irregularidade: "
                 "pode haver base legal.",
                 a.resumo, a.validos),
        _simples("1-amostra", "Da amostra aos sites analisados",
                 "Só os sites com coleta válida entram nas porcentagens seguintes.",
                 {"Amostra inicial": a.total, "Sem exclusão ou bloqueio a robôs": a_coletar,
                  "Com coleta válida": a.validos}, a.total),
        _empilhado("2-antes-do-clique", "Antes de qualquer clique (A1 a A4 e A6)",
                   f"{dos_validos} Número de sites em cada resultado. Atenção não é irregularidade.",
                   {f"{i}. {ITENS[i][0]}": a.itens_a[i] for i in ITENS_A}, a.validos),
        _simples("3-validade", "Validade dos cookies gravados (A5)",
                 f"Base: {a.cookies} cookie(s) de {a.validos} site(s). Só descreve: o Guia não fixa prazo máximo. "
                 "Um site com muitos cookies pesa mais.",
                 a.validades, a.cookies),
        _simples("4-terceiros", "Endereços de terceiros contatados por site (A7)",
                 dos_validos + (f" Mediana: {a.mediana_de_terceiros:g} por site.".replace(".5 ", ",5 ")
                                if a.mediana_de_terceiros is not None else ""),
                 a.terceiros, a.validos),
        _empresas(a, dos_validos),
        _simples("6-banner", "Presença de banner (B1)", f"{dos_validos} {conferencia}",
                 a.presenca_do_banner, a.validos),
        _simples("7-forma", "Forma de consentimento (B0)", do_banner, a.formas, a.banners_na_conta),
        _empilhado("8-itens-do-banner", "Como o banner pede a escolha (B2 a B4 e B11)",
                   f"{do_banner} Número de sites em cada resultado. No B3, não verificado é o banner sem rejeitar: "
                   "não há o que comparar.",
                   {f"{i}. {TITULOS[i]}": a.itens_b[i] for i in ITENS_B}, a.banners_na_conta),
    ]


def gravar_agregado(a: Agregado, pasta: Path) -> list[Path]:
    """Só grava se nenhum arquivo tiver nome ou domínio da amostra."""
    quadros = montar_quadros(a)
    arquivos = {
        "resultados.html": montar_pagina(a, quadros),
        "resultados.csv": montar_tabela(a, quadros),
        **{f"grafico-{q.arquivo}.svg": q.svg for q in quadros},
    }
    for texto in arquivos.values():
        conferir_nomes(texto, a.proibidos)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, texto in arquivos.items():
        # O Excel só reconhece os acentos do CSV com a marca do utf-8-sig.
        (pasta / nome).write_text(
            texto, encoding="utf-8-sig" if nome.endswith(".csv") else "utf-8", newline="\n"
        )
    return [pasta / nome for nome in arquivos]


def montar_pagina(a: Agregado, quadros: list[Quadro]) -> str:
    partes = [
        "<h1>Cookies em sites de prefeituras: resultados da amostra</h1>",
        f'<p class="aviso"><strong>Importante:</strong> {escape(AVISO)} Os resultados são da amostra, '
        "sem identificar as prefeituras, e não valem para todos os municípios.</p>",
        *(f'<p class="aviso alerta">⚠️ {escape(x)}</p>' for x in a.avisos),
        *map(_secao, quadros),
        "<h2>Como os números foram feitos</h2>",
        _tabela(("Situação do site", "Quantidade"),
                [(SITUACOES[s], str(a.situacoes[s])) for s in SITUACOES if a.situacoes.get(s)]),
        "<ul><li>Sites excluídos, com falha ou com página incompleta ficam fora das porcentagens.</li>"
        "<li>Em cada item, o que não foi verificado sai do total daquele item.</li>"
        + (f"<li>{a.corrigidos_a_mao} site(s) com correção feita à mão nos itens do banner, depois de conferir a "
           "captura de tela.</li>" if a.corrigidos_a_mao else "")
        + f"<li>{a.sem_consentimento} site(s) sem indício de cookies não necessários na página inicial, antes de "
        "qualquer clique, ficam fora da conta dos itens de consentimento (B0, B2 a B4 e B11). Se o banner oferece "
        "recusar ou configurar, o site continua na conta.</li>"
        f"<li>Uma empresa só aparece pelo nome se estiver em {MINIMO_DE_SITES} sites ou mais.</li></ul>",
        "<details><summary>Versões usadas</summary><ul>"
        + "".join(f"<li>{escape(k.replace('_', ' '))}: {escape(', '.join(v))}</li>" for k, v in a.versoes.items())
        + "</ul></details>",
    ]
    return (
        '<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Resultados da amostra</title>\n<style>{ESTILO}\nsvg {{ max-width: 100%; height: auto; }}</style>\n"
        f"</head>\n<body>\n<main>\n{chr(10).join(partes)}\n</main>\n</body>\n</html>\n"
    )


def montar_tabela(a: Agregado, quadros: list[Quadro]) -> str:
    """CSV com ponto e vírgula, como o Excel em português espera."""
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\n")
    escritor.writerow(("grafico", "rotulo", "resultado", "quantidade", "total", "porcentagem"))
    for s in SITUACOES:
        if a.situacoes.get(s):
            escritor.writerow(("situacao dos sites", SITUACOES[s], "", *_numeros(a.situacoes[s], a.total)))
    for q in quadros:
        for rotulo, resultado, n, total in q.linhas:
            escritor.writerow((q.titulo, rotulo, resultado, *_numeros(n, total)))
    return saida.getvalue()


def _numeros(n: int, total: int) -> tuple:
    return n, total, f"{100 * n / total:.1f}".replace(".", ",") if total else ""


def _simples(arquivo: str, titulo: str, nota: str, dados: dict[str, int], total: int) -> Quadro:
    linhas = tuple((nome, "", n, total) for nome, n in dados.items())
    return Quadro(arquivo, titulo, nota, barras(titulo, dados, total), linhas)


def _empilhado(arquivo: str, titulo: str, nota: str, dados: dict[str, dict[str, int]], total: int) -> Quadro:
    linhas = []
    for nome, contagem in dados.items():
        avaliados = total - contagem[Conclusao.NAO_VERIFICADO]
        for conclusao, (texto, *_) in CONCLUSOES.items():
            # O não verificado é parte de todos os sites; os outros, só dos avaliados.
            base = total if conclusao == Conclusao.NAO_VERIFICADO else avaliados
            linhas.append((nome, texto, contagem[conclusao], base))
    return Quadro(arquivo, titulo, nota, barras_empilhadas(titulo, dados, total), tuple(linhas))


def _empresas(a: Agregado, base: str) -> Quadro:
    titulo = "Empresas mais presentes (A2, A3 e A7)"
    nota = (
        f"{base} Conta o site uma vez por empresa. Em menos de {MINIMO_DE_SITES} sites, sem nome: "
        f"{a.empresas_omitidas} empresa(s). Com domínio público de terceiro (gov.br): "
        f"{a.sites_com_dominio_publico} site(s). Com terceiro fora do nosso catálogo: "
        f"{a.sites_com_terceiro_fora_do_catalogo} site(s)."
    )
    linhas = []
    for e in a.empresas:
        linhas.append((e.nome, "Contatada pelo site", e.sites, a.validos))
        # Um ou dois sites também poderiam ser reconhecidos por aqui.
        if e.sites_com_medicao >= MINIMO_DE_SITES:
            linhas.append((e.nome, "Com rastreador, medição ou publicidade", e.sites_com_medicao, a.validos))
    svg = barras(titulo, {e.nome: e.sites for e in a.empresas}, a.validos)
    return Quadro("5-empresas", titulo, nota, svg, tuple(linhas))


def _secao(q: Quadro) -> str:
    cabecalho = f'<h2>{escape(q.titulo)}</h2><p class="suave">{escape(q.nota)}</p>'
    if not q.linhas:
        return f"{cabecalho}<p>Nenhum dado para mostrar.</p>"
    tabela = _tabela(
        ("", "Resultado", "Sites ou cookies"),
        [(rotulo, resultado, porcentagem(n, total)) for rotulo, resultado, n, total in q.linhas],
    )
    return f"{cabecalho}{q.svg}<details><summary>Ver os números em tabela</summary>{tabela}</details>"


def _tabela(cabecalho: tuple[str, ...], linhas: list[tuple[str, ...]]) -> str:
    titulos = "".join(f"<th>{escape(c)}</th>" for c in cabecalho)
    corpo = "".join(f'<tr>{"".join(f"<td>{escape(c)}</td>" for c in linha)}</tr>' for linha in linhas)
    return f'<div class="tabela"><table><thead><tr>{titulos}</tr></thead><tbody>{corpo}</tbody></table></div>'
