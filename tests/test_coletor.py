import json
import shutil
import ssl
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from auditor import coletor, robots
from auditor.coletor import ErroDeColeta, Site, Status, coletar_site, ler_amostra, pendentes

CABECALHO = "posicao,cod_ibge,municipio,url_oficial,exclusao_amostra\n"


@pytest.fixture
def servidor():
    """Site local. Devolve uma função que recebe {caminho: (código, texto)}."""
    abertos = []

    def abrir(rotas):
        class Resposta(BaseHTTPRequestHandler):
            def do_GET(self):
                codigo, texto = rotas.get(self.path, (404, ""))
                self.send_response(codigo)
                self.end_headers()
                self.wfile.write(texto.encode())

            def log_message(self, *args):
                pass

        s = ThreadingHTTPServer(("127.0.0.1", 0), Resposta)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        abertos.append(s)
        return f"http://127.0.0.1:{s.server_port}/"

    yield abrir
    for s in abertos:
        s.shutdown()
        s.server_close()


@pytest.fixture
def base(tmp_path):
    caminho = tmp_path / "base.json"
    caminho.write_text('{"version": "0.1", "database": []}', encoding="utf-8")
    return caminho


@pytest.fixture
def coletar(tmp_path, base, monkeypatch):
    """Coleta com um WEC de mentira, que só grava o inspection.json recebido."""

    def _coletar(url, url_final=None, erro=None, falhas=(), status_do_script=200):
        visitas = []

        def wec_de_mentira(wec, base, url, pasta, espera_s):
            visitas.append(url)
            if not erro:
                pasta.mkdir(parents=True)
                dados = {
                    "targetUrl": url, "destinationUri": url_final or url, "cookies": [], "beacons": [],
                    "hosts": {}, "localStorage": {}, "failed_pages": list(falhas),
                }
                (pasta / "inspection.json").write_text(json.dumps(dados), encoding="utf-8")
                pedido = {"request": {"url": url + "a.js"}, "response": {"status": status_do_script}}
                (pasta / "requests.har").write_text(json.dumps({"log": {"entries": [pedido]}}), encoding="utf-8")
            return erro

        monkeypatch.setattr(coletor, "_rodar_wec", wec_de_mentira)
        site = Site("1", "Cidade Á", url, False)
        registro = coletar_site(site, tmp_path / "saida", Path("wec.js"), base, "teste")
        return registro, visitas

    return _coletar


# Amostra


def test_ler_amostra(tmp_path):
    arquivo = tmp_path / "a.csv"
    arquivo.write_text(
        CABECALHO + "1,10,São João d'Oeste,https://a.sp.gov.br/,não\n2,20,B,https://b.sp.gov.br/,sim\n",
        encoding="utf-8-sig",
    )
    a, b = ler_amostra(arquivo)
    assert a.pasta == "sao-joao-d-oeste"
    assert not a.excluido
    assert b.excluido
    assert pendentes([a, b], tmp_path / "saida") == [a]


@pytest.mark.parametrize(
    "conteudo",
    ["cod_ibge,municipio\n1,A\n", CABECALHO + "1,10,A,https://a/,talvez\n", CABECALHO + "1,10,A,a.sp.gov.br,não\n"],
)
def test_amostra_invalida_da_erro(tmp_path, conteudo):
    arquivo = tmp_path / "a.csv"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(ErroDeColeta):
        ler_amostra(arquivo)


# Coleta


def test_coleta_com_sucesso(coletar, servidor, tmp_path):
    r, visitas = coletar(servidor({}))
    assert r.status == Status.COLETADO
    assert r.robots == "sem arquivo (HTTP 404)"
    assert r.base_de_cookies.startswith("0.1 (sha256 ")
    assert r.espera_s == 8
    assert len(visitas) == 1
    [linha] = (tmp_path / "saida" / "registro.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(linha)["municipio"] == "Cidade Á"


def test_robots_que_bloqueia_impede_a_visita(coletar, servidor):
    r, visitas = coletar(servidor({"/robots.txt": (200, "User-agent: *\nDisallow: /")}))
    assert r.status == Status.BLOQUEADO_ROBOTS
    assert visitas == []


def test_robots_com_erro_no_servidor_impede_a_visita(coletar, servidor):
    r, visitas = coletar(servidor({"/robots.txt": (500, "")}))
    assert r.status == Status.ROBOTS_NAO_CONFERIDO
    assert visitas == []


def test_site_fora_do_ar_nao_e_visitado(coletar):
    r, visitas = coletar("http://127.0.0.1:9/")
    assert r.status == Status.ROBOTS_NAO_CONFERIDO
    assert visitas == []


def test_endereco_final_que_bloqueia_robos_descarta_a_coleta(coletar, servidor):
    final = servidor({"/robots.txt": (200, "User-agent: *\nDisallow: /")})
    r, _ = coletar(servidor({}), url_final=final)
    assert r.status == Status.BLOQUEADO_ROBOTS
    assert "endereço final" in r.robots


def test_pagina_com_erro_http_nao_conta_como_coletada(coletar, servidor):
    r, _ = coletar(servidor({}), falhas=[{"status": 403, "url": "x"}])
    assert r.status == Status.PAGINA_COM_ERRO


def test_pagina_incompleta_continua_pendente(coletar, servidor, tmp_path):
    url = servidor({})
    r, _ = coletar(url, status_do_script=503)
    assert r.status == Status.PAGINA_INCOMPLETA
    assert len(pendentes([Site("1", "Cidade Á", url, False)], tmp_path / "saida")) == 1


def test_falha_do_wec_fica_registrada(coletar, servidor):
    r, _ = coletar(servidor({}), erro="TIMEOUT: demorou")
    assert r.status == Status.FALHA
    assert r.detalhe == "TIMEOUT: demorou"


@pytest.mark.parametrize("segunda_da_certo", [True, False])
def test_falha_nas_capturas_repete_uma_vez_sem_elas(servidor, base, tmp_path, monkeypatch, segunda_da_certo):
    chamadas = []

    def wec_de_mentira(wec, base, url, pasta, espera_s, capturas=True):
        chamadas.append(capturas)
        shutil.rmtree(pasta, ignore_errors=True)
        pasta.mkdir(parents=True)
        if capturas:
            (pasta / "screenshot-top.png").write_bytes(b"primeira")
        if capturas or not segunda_da_certo:
            (pasta / "inspection-log.ndjson").write_text(
                '{"message":"not saving some screenshots due to software limitations"}', encoding="utf-8"
            )
            return "O WEC terminou com erro (código 1)."
        dados = {
            "targetUrl": url, "destinationUri": url, "cookies": [], "beacons": [],
            "hosts": {}, "localStorage": {}, "failed_pages": [],
        }
        (pasta / "inspection.json").write_text(json.dumps(dados), encoding="utf-8")
        return None

    monkeypatch.setattr(coletor, "_rodar_wec", wec_de_mentira)
    r = coletar_site(Site("1", "A", servidor({}), False), tmp_path / "saida", Path("wec.js"), base, "teste")
    assert chamadas == [True, False]
    assert r.status == (Status.COLETADO if segunda_da_certo else Status.FALHA)
    assert ("sem capturas" in r.detalhe) == segunda_da_certo
    assert (tmp_path / "saida" / "a" / "output" / "screenshot-top.png").read_bytes() == b"primeira"


def test_retoma_so_o_que_falta(coletar, servidor, tmp_path):
    url = servidor({})
    site = Site("1", "Cidade Á", url, False)
    coletar(url, erro="falhou")
    assert pendentes([site], tmp_path / "saida") == [site]
    coletar(url)
    assert pendentes([site], tmp_path / "saida") == []


def test_certificado_incompleto_tenta_sem_verificar(monkeypatch):
    def baixar(endereco, verificar_certificado=True):
        if verificar_certificado:
            raise urllib.error.URLError(ssl.SSLCertVerificationError("cadeia incompleta"))
        return "User-agent: *\nDisallow: /admin"

    monkeypatch.setattr(robots, "_baixar", baixar)
    r = robots.conferir_robots("https://a.sp.gov.br/")
    assert r.permitido
    assert "certificado do site não verificado" in r.detalhe


# Execução do WEC


@pytest.mark.skipif(not shutil.which("node"), reason="precisa do Node.js")
def test_wec_travado_e_encerrado(tmp_path, base, monkeypatch):
    script = tmp_path / "trava.js"
    script.write_text("setInterval(() => {}, 1000)", encoding="utf-8")
    monkeypatch.setattr(coletor, "TEMPO_LIMITE_SITE_S", 1)
    assert "encerrado" in coletor._rodar_wec(script, base, "http://x/", tmp_path / "cidade" / "output")


@pytest.mark.skipif(not shutil.which("node"), reason="precisa do Node.js")
def test_cancelar_encerra_o_wec(tmp_path, base):
    script = tmp_path / "trava.js"
    script.write_text("setInterval(() => {}, 1000)", encoding="utf-8")
    cancelar = threading.Event()
    threading.Timer(0.5, cancelar.set).start()
    with pytest.raises(coletor.ColetaCancelada):
        coletor._rodar_wec(script, base, "http://x/", tmp_path / "cidade" / "output", cancelar=cancelar)


@pytest.mark.skipif(not shutil.which("node"), reason="precisa do Node.js")
def test_motivo_da_falha_vem_do_error_json(tmp_path, base):
    script = tmp_path / "falha.js"
    script.write_text(
        "const fs = require('fs'), a = process.argv, d = a[a.indexOf('--output') + 1];"
        "fs.mkdirSync(d, {recursive: true});"
        "fs.writeFileSync(d + '/error.json', JSON.stringify({reason: 'TIMEOUT', message: a.at(-1)}));"
        "process.exit(1)",
        encoding="utf-8",
    )
    # O "&" da URL precisa chegar inteiro ao WEC.
    erro = coletor._rodar_wec(script, base, "http://x/?a=1&b=2", tmp_path / "cidade" / "output")
    assert erro == "TIMEOUT: http://x/?a=1&b=2"


@pytest.mark.skipif(not shutil.which("node"), reason="precisa do Node.js")
def test_espera_chega_ao_wec_em_milissegundos(tmp_path, base):
    script = tmp_path / "eco.js"
    script.write_text("console.log(process.argv.join(' ')); process.exit(0)", encoding="utf-8")
    assert coletor._rodar_wec(script, base, "http://x/", tmp_path / "cidade" / "output", 5) is None
    assert "--sleep 5000" in (tmp_path / "cidade" / "wec.log").read_text(encoding="utf-8")
