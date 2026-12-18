"""Roda o WEC em cada site da amostra, um por vez, e registra o que aconteceu.

O WEC é chamado como programa externo, sem modificação.
"""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from .leitor import ErroDeLeitura, ler_inspecao
from .robots import conferir_robots

TEMPO_LIMITE_PAGINA_MS = 60_000
TEMPO_LIMITE_SITE_S = 300
# Espera depois de a página carregar. A parte 1 usou 3 s, o padrão do WEC, mas
# há banner que só entra na tela nesse limite (decisão de 16/12/2026).
ESPERA_S = 8
REGISTRO = "registro.jsonl"

# Aviso do próprio WEC. Depois dele, o relatório quebra e os dados não são gravados.
AVISO_SEM_CAPTURAS = "not saving some screenshots"


class ErroDeColeta(Exception):
    """Problema que impede a coleta inteira (arquivo ou programa faltando)."""


class ColetaCancelada(Exception):
    """A pessoa desistiu no meio da visita."""


class Status(StrEnum):
    COLETADO = "coletado"
    BLOQUEADO_ROBOTS = "bloqueado_robots"  # respeitamos e não coletamos
    ROBOTS_NAO_CONFERIDO = "robots_nao_conferido"
    PAGINA_COM_ERRO = "pagina_com_erro"  # abriu, mas com erro HTTP (ex.: 403)
    PAGINA_INCOMPLETA = "pagina_incompleta"  # o servidor recusou parte dos arquivos
    FALHA = "falha"


# Não precisam de nova tentativa.
DEFINITIVOS = (Status.COLETADO, Status.BLOQUEADO_ROBOTS)


@dataclass(frozen=True)
class Site:
    cod_ibge: str
    municipio: str
    url: str
    excluido: bool

    @property
    def pasta(self) -> str:
        sem_acento = unicodedata.normalize("NFKD", self.municipio).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


@dataclass(frozen=True)
class Registro:
    cod_ibge: str
    municipio: str
    url: str
    status: Status
    detalhe: str
    inicio: str
    fim: str
    local: str
    robots: str
    url_final: str | None = None
    versao_wec: str | None = None
    versao_navegador: str | None = None
    versao_node: str | None = None
    base_de_cookies: str | None = None
    espera_s: int | None = None  # vazio nas coletas antigas: 3 s


def ler_amostra(caminho: Path) -> list[Site]:
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.DictReader(arquivo)
        faltando = {"cod_ibge", "municipio", "url_oficial", "exclusao_amostra"} - set(leitor.fieldnames or ())
        if faltando:
            raise ErroDeColeta(f"{caminho}: faltam as colunas {', '.join(sorted(faltando))}")
        sites = []
        for linha in leitor:
            exclusao = linha["exclusao_amostra"].strip().lower()
            if exclusao not in ("sim", "não"):
                raise ErroDeColeta(f"{linha['municipio']}: exclusao_amostra deve ser sim ou não")
            if urlsplit(linha["url_oficial"]).scheme not in ("http", "https"):
                raise ErroDeColeta(f"{linha['municipio']}: url_oficial inválida")
            sites.append(Site(linha["cod_ibge"], linha["municipio"], linha["url_oficial"], exclusao == "sim"))
    return sites


def pendentes(sites: list[Site], saida: Path) -> list[Site]:
    """Sites da amostra ainda sem resultado definitivo nesta pasta de saída."""
    status = _ultimo_status(saida)
    return [s for s in sites if not s.excluido and status.get(s.cod_ibge) not in DEFINITIVOS]


def localizar_wec() -> Path:
    comando = shutil.which("website-evidence-collector")
    if comando:
        pacote = Path(comando).parent / "node_modules" / "@EDPS" / "website-evidence-collector"
        script = pacote / "bin" / "website-evidence-collector.js"
        if script.exists():
            return script
    raise ErroDeColeta("WEC não encontrado. Instale-o ou informe o caminho com --wec.")


def versao_da_base(caminho: Path) -> str:
    conteudo = caminho.read_bytes()
    versao = json.loads(conteudo).get("version", "sem versão")
    return f"{versao} (sha256 {hashlib.sha256(conteudo).hexdigest()[:12]})"


def coletar_site(
    site: Site, saida: Path, wec: Path, base: Path, local: str, espera_s: int = ESPERA_S,
    cancelar: threading.Event | None = None,
) -> Registro:
    inicio = _agora()
    parar = {"cancelar": cancelar} if cancelar else {}

    def registro(status: Status, detalhe: str, robots: str, **extras) -> Registro:
        r = Registro(
            site.cod_ibge, site.municipio, site.url, status, detalhe, inicio, _agora(), local, robots,
            espera_s=espera_s, **extras,
        )
        _gravar(r, saida)
        return r

    robots = conferir_robots(site.url)
    if robots.permitido is None:
        return registro(Status.ROBOTS_NAO_CONFERIDO, "Site não visitado.", robots.detalhe)
    if not robots.permitido:
        return registro(Status.BLOQUEADO_ROBOTS, "Site não visitado.", robots.detalhe)

    pasta = saida / site.pasta / "output"
    erro = _rodar_wec(wec, base, site.url, pasta, espera_s, **parar)
    detalhe = ""
    if erro and _capturas_falharam(pasta):
        # A nova tentativa apaga a pasta: guarda as capturas que deram certo.
        capturas = {c.name: c.read_bytes() for c in pasta.glob("screenshot-*.png")}
        erro = _rodar_wec(wec, base, site.url, pasta, espera_s, capturas=False, **parar)
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, conteudo in capturas.items():
            (pasta / nome).write_bytes(conteudo)
        detalhe = "Coletado sem capturas, na 2ª visita. As capturas que existem são da 1ª."
    if erro:
        return registro(Status.FALHA, erro, robots.detalhe)
    try:
        coleta = ler_inspecao(pasta / "inspection.json")
    except (ErroDeLeitura, OSError) as e:
        return registro(Status.FALHA, f"Saída do WEC ilegível: {e}", robots.detalhe)

    extras = dict(
        url_final=coleta.url_final,
        versao_wec=coleta.versao_wec,
        versao_navegador=coleta.versao_navegador,
        versao_node=coleta.versao_node,
        base_de_cookies=versao_da_base(base),
    )
    detalhe_robots = robots.detalhe
    if urlsplit(coleta.url_final).netloc != urlsplit(site.url).netloc:
        # Só dá para saber o destino depois da visita. Se ele bloqueia robôs,
        # o resultado não entra na amostra.
        final = conferir_robots(coleta.url_final)
        detalhe_robots += f"; endereço final: {final.detalhe}"
        if final.permitido is False:
            return registro(
                Status.BLOQUEADO_ROBOTS, "O endereço final bloqueia robôs. Não usar esta coleta.",
                detalhe_robots, **extras,
            )
        if final.permitido is None:
            return registro(
                Status.ROBOTS_NAO_CONFERIDO, "Robots.txt do endereço final não conferido. Não usar esta coleta.",
                detalhe_robots, **extras,
            )
    if coleta.paginas_com_falha:
        return registro(
            Status.PAGINA_COM_ERRO, "A página abriu com erro ou bloqueio. Ver failed_pages no inspection.json.",
            detalhe_robots, **extras,
        )
    if coleta.incompleta:
        return registro(
            Status.PAGINA_INCOMPLETA,
            f"{coleta.carga.motivo} Repetir mais tarde.",
            detalhe_robots, **extras,
        )
    return registro(Status.COLETADO, detalhe, detalhe_robots, **extras)


def _rodar_wec(
    wec: Path, base: Path, url: str, pasta: Path, espera_s: int = ESPERA_S, capturas: bool = True,
    cancelar: threading.Event | None = None,
) -> str | None:
    """Devolve a descrição do erro, ou None se deu certo."""
    pasta.parent.mkdir(parents=True, exist_ok=True)
    # Chama o script direto pelo Node: o atalho .cmd do Windows passaria a URL
    # pelo cmd.exe, que interpreta caracteres como "&".
    comando = [
        "node", str(wec), "collect",
        "--quiet",
        "--overwrite",  # só chega aqui quem não tem coleta válida
        "--cookie-db", str(base.resolve()),
        "--page-timeout", str(TEMPO_LIMITE_PAGINA_MS),
        "--sleep", str(espera_s * 1000),
        "--output", str(pasta.resolve()),
        *([] if capturas else ["--no-screenshots"]),
        url,
    ]
    with (pasta.parent / "wec.log").open("w", encoding="utf-8") as log:
        try:
            processo = subprocess.Popen(
                comando, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                start_new_session=os.name != "nt",
            )
        except OSError as erro:
            raise ErroDeColeta(f"Não foi possível rodar o Node.js: {erro}") from erro
        try:
            codigo = _esperar(processo, cancelar)
        except subprocess.TimeoutExpired:
            _encerrar(processo)
            return f"O WEC passou de {TEMPO_LIMITE_SITE_S} s e foi encerrado."
        except BaseException:  # ex.: Ctrl+C
            _encerrar(processo)
            raise
    return _motivo_da_falha(pasta, codigo) if codigo else None


def _esperar(processo: subprocess.Popen, cancelar: threading.Event | None) -> int:
    if cancelar is None:
        return processo.wait(TEMPO_LIMITE_SITE_S)
    limite = time.monotonic() + TEMPO_LIMITE_SITE_S
    while processo.poll() is None:
        if cancelar.wait(0.2):
            raise ColetaCancelada
        if time.monotonic() > limite:
            raise subprocess.TimeoutExpired(processo.args, TEMPO_LIMITE_SITE_S)
    return processo.returncode


def _capturas_falharam(pasta: Path) -> bool:
    try:
        return AVISO_SEM_CAPTURAS in (pasta / "inspection-log.ndjson").read_text(encoding="utf-8")
    except OSError:
        return False


def _motivo_da_falha(pasta: Path, codigo: int) -> str:
    try:
        erro = json.loads((pasta / "error.json").read_text(encoding="utf-8"))
        return f"{erro['reason']}: {erro['message']}"
    except (OSError, ValueError, KeyError, TypeError):
        return f"O WEC terminou com erro (código {codigo}). Ver wec.log na pasta da cidade."


def _encerrar(processo: subprocess.Popen) -> None:
    """Encerra o WEC e o navegador que ele abriu."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(processo.pid)], capture_output=True)
    else:
        import signal

        os.killpg(processo.pid, signal.SIGKILL)
    processo.wait()


def _gravar(registro: Registro, saida: Path) -> None:
    saida.mkdir(parents=True, exist_ok=True)
    with (saida / REGISTRO).open("a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(asdict(registro), ensure_ascii=False) + "\n")


def _ultimo_status(saida: Path) -> dict[str, str]:
    caminho = saida / REGISTRO
    if not caminho.exists():
        return {}
    linhas = [json.loads(x) for x in caminho.read_text(encoding="utf-8").splitlines() if x]
    return {x["cod_ibge"]: x["status"] for x in linhas}


def _agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
