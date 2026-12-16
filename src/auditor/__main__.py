"""Linha de comando do auditor.

python -m auditor avaliar caminho/para/inspection.json [--saida resultados/cidade.json] [--relatorio cidade.html] [--rascunho pasta]
python -m auditor coletar amostra.csv --cookie-db cookie-db-pt.json [--executar --local "..."]
python -m auditor agregar resultados/coleta [--amostra amostra.csv] [--registro saida/registro.jsonl] [--correcoes correcoes.json] [--saida pasta]
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from .agregador import ErroDeAgregacao, agregar, ler_registro, ler_resultados
from .banner import Deteccao, detectar_banner
from .coletor import (
    ESPERA_S, ErroDeColeta, Status, coletar_site, ler_amostra, localizar_wec, pendentes, versao_da_base,
)
from .correcoes import aplicar_correcoes, ler_correcoes
from .leitor import aplicar_base, ErroDeLeitura, ler_inspecao
from .normalizador import normalizar
from .rascunho import RascunhoIndisponivel, gravar_rascunhos
from .regras import Conclusao, avaliar_bloco_a
from .regras_banner import avaliar_bloco_b
from .relatorio import gerar_relatorio
from .resultados import gravar_agregado
from .saida import AVISO, gravar, montar

SIMBOLOS = {
    Conclusao.CONFORME: "✅",
    Conclusao.NAO_CONFORME: "❌",
    Conclusao.ATENCAO: "⚠️",
    Conclusao.NAO_VERIFICADO: "➖",
    Conclusao.DESCRITIVO: "📋",
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="auditor")
    comandos = parser.add_subparsers(required=True)

    p = comandos.add_parser("avaliar", help="avalia uma coleta do WEC (A1 a A7, B0 a B4 e B11)")
    p.add_argument("inspecao", help="caminho do inspection.json")
    p.add_argument("--saida", type=Path, help="arquivo JSON onde gravar o resultado completo")
    p.add_argument("--relatorio", type=Path, help="arquivo HTML onde gravar o relatório")
    p.add_argument("--cookie-db", type=Path, help="refaz as categorias com esta base, sem nova coleta")
    p.add_argument("--rascunho", type=Path, help="pasta onde gravar os rascunhos de banner e de política")
    p.set_defaults(funcao=avaliar)

    p = comandos.add_parser("coletar", help="roda o WEC nos sites da amostra")
    p.add_argument("amostra", type=Path, help="caminho do amostra.csv")
    p.add_argument("--cookie-db", type=Path, required=True, help="base de cookies (cookie-db-pt.json)")
    p.add_argument("--saida", type=Path, default=Path("saida"), help="pasta das coletas (padrão: saida)")
    p.add_argument("--municipio", action="append", help="só este município (pode repetir)")
    p.add_argument("--limite", type=int, help="coleta só os primeiros N sites pendentes")
    p.add_argument("--executar", action="store_true", help="visita os sites; sem isto, só mostra o plano")
    p.add_argument("--local", help="de onde a coleta é feita, ex.: \"São Paulo, rede doméstica\"")
    p.add_argument(
        "--espera", type=int, choices=range(1, 61), default=ESPERA_S, metavar="SEGUNDOS",
        help=f"espera depois de a página carregar (padrão: {ESPERA_S}; a parte 1 usou 3)",
    )
    p.add_argument("--wec", type=Path, help="caminho do website-evidence-collector.js")
    p.set_defaults(funcao=coletar)

    p = comandos.add_parser("agregar", help="junta os JSONs dos sites em números e gráficos, sem nomes")
    p.add_argument("pasta", type=Path, help="pasta com os JSONs gravados por \"avaliar --saida\"")
    p.add_argument("--amostra", type=Path, help="amostra.csv, para contar os sites excluídos e os que faltam")
    p.add_argument("--registro", type=Path, help="registro.jsonl da coleta, para contar falhas e bloqueios")
    p.add_argument("--correcoes", type=Path, help="JSON com as correções feitas à mão nos itens do banner")
    p.add_argument("--banners-conferidos", action="store_true",
                   help="use só depois de conferir todos os banners nas capturas de tela")
    p.add_argument("--saida", type=Path, help="onde gravar (padrão: subpasta \"agregado\" da pasta dos JSONs)")
    p.set_defaults(funcao=juntar)

    args = parser.parse_args()
    try:
        return args.funcao(args)
    except (ErroDeLeitura, ErroDeColeta, ErroDeAgregacao, RascunhoIndisponivel, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrompido. Rode o mesmo comando para continuar de onde parou.", file=sys.stderr)
        return 130


def avaliar(args: argparse.Namespace) -> int:
    coleta = ler_inspecao(args.inspecao)
    if args.cookie_db:
        coleta = aplicar_base(coleta, args.cookie_db)
    resultado = normalizar(coleta)
    itens = avaliar_bloco_a(coleta, resultado)
    deteccao = _procurar_banner(args.inspecao, coleta.paginas_com_falha)
    itens += avaliar_bloco_b(deteccao, itens, coleta.incompleta)
    dados = montar(coleta, resultado, itens, deteccao)
    if args.cookie_db:
        dados["versoes"]["base_de_cookies_reaplicada"] = versao_da_base(args.cookie_db)
    if args.saida:
        gravar(dados, args.saida)
    if args.relatorio:
        args.relatorio.parent.mkdir(parents=True, exist_ok=True)
        captura = Path(args.inspecao).with_name("screenshot-top.png")
        args.relatorio.write_text(gerar_relatorio(dados, captura), encoding="utf-8")

    if args.rascunho:
        gravar_rascunhos(dados, args.rascunho)

    if coleta.incompleta:
        print(f"⚠️ Página incompleta: {coleta.carga.motivo}")
    print("Site:", ", ".join(resultado.dominios_do_site))
    print("Cookies:", ", ".join(f"{n} {s}" for s, n in dados["cookies_por_situacao"].items()))
    for i in itens:
        print(f"\n{SIMBOLOS[i.conclusao]} {i.id} {i.titulo}{' (confirmar na captura)' if i.confirmar else ''}\n   {i.justificativa}")
        for e in i.evidencias:
            print(f"   - {e}")
    if dados["cookies_a_classificar"]:
        print("\nCookies para uma pessoa classificar:", ", ".join(dados["cookies_a_classificar"]))
    print(f"\n{AVISO}")
    return 0


def coletar(args: argparse.Namespace) -> int:
    sites = ler_amostra(args.amostra)
    fila = pendentes(sites, args.saida)
    excluidos = sum(s.excluido for s in sites)
    print(f"Amostra: {len(sites)} sites, {excluidos} excluídos, {len(fila)} pendentes em {args.saida}.")
    print(f"Base de cookies: {versao_da_base(args.cookie_db)}")
    if args.municipio:
        desconhecidos = set(args.municipio) - {s.municipio for s in sites}
        if desconhecidos:
            raise ErroDeColeta(f"Fora da amostra: {', '.join(sorted(desconhecidos))}")
        fila = [s for s in fila if s.municipio in args.municipio]
    if args.limite is not None:
        fila = fila[: args.limite]

    if not args.executar:
        print("\nPlano (nenhum site foi visitado):")
        for s in fila:
            print(f"  {s.municipio}: {s.url}")
        print(f"\nEspera por página: {args.espera} s.")
        print("\nPara visitar os sites, acrescente --executar e --local.")
        return 0

    if not args.local:
        raise ErroDeColeta("Informe de onde a coleta é feita com --local (vai para o registro).")
    wec = args.wec or localizar_wec()
    contagem = Counter()
    for n, site in enumerate(fila, 1):
        print(f"[{n}/{len(fila)}] {site.municipio}... ", end="", flush=True)
        r = coletar_site(site, args.saida, wec, args.cookie_db, args.local, args.espera)
        contagem[r.status] += 1
        print(r.status.value + (f": {r.detalhe}" if r.detalhe else ""))
    print("\nResumo:", ", ".join(f"{contagem[s]} {s.value}" for s in Status if contagem[s]) or "nada a fazer")
    return 0


def juntar(args: argparse.Namespace) -> int:
    resultados = ler_resultados(args.pasta)
    correcoes = ler_correcoes(args.correcoes) if args.correcoes else []
    agregado = agregar(
        aplicar_correcoes(resultados, correcoes),
        ler_amostra(args.amostra) if args.amostra else None,
        ler_registro(args.registro) if args.registro else None,
        corrigidos_a_mao=len(correcoes),
        banners_conferidos=args.banners_conferidos,
    )
    arquivos = gravar_agregado(agregado, args.saida or args.pasta / "agregado")
    for aviso in agregado.avisos:
        print(f"⚠️ {aviso}")
    print(f"Sites: {agregado.total}, {agregado.validos} com coleta válida.")
    if correcoes:
        print(f"Correções feitas à mão: {len(correcoes)} site(s).")
    print("Nenhum nome ou domínio da amostra na saída. Arquivos:")
    for arquivo in arquivos:
        print(f"  {arquivo}")
    return 0


def _procurar_banner(inspecao: str, paginas_com_falha: int) -> Deteccao | None:
    pagina = Path(inspecao).with_name("source.html")  # o WEC salva na mesma pasta
    if paginas_com_falha or not pagina.exists():
        return None
    return detectar_banner(pagina.read_text(encoding="utf-8", errors="replace"))


if __name__ == "__main__":
    sys.exit(main())
