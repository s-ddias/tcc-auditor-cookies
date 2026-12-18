"""O que o código segura e o que deixa passar: a lista de bloqueio, o catálogo e o que a pessoa respondeu."""

from dataclasses import dataclass
from urllib.parse import urlsplit

from ..bloqueio import servicos
from ..normalizador import Situacao
from ..regras import DESEMPENHO, NECESSARIO
from ..servicos import Servico, geral, pertence, reconhecer, vistos

TODAS = "todas"  # categoria do Tag Manager: só com todos os opcionais aceitos
DA_CLOUDFLARE = "/cdn-cgi/"  # a Cloudflare responde no endereço do site: o serviço já aparece pelo endereço dela


@dataclass(frozen=True)
class Recurso:
    """Algo que a lista de bloqueio não cobre: precisa de categoria."""

    chave: str
    servico: Servico
    caminhos: tuple[str, ...] = ()  # só na medição feita no endereço do próprio site

    @property
    def proprio(self) -> bool:
        return bool(self.caminhos)

    @property
    def hosts(self) -> tuple[str, ...]:
        return self.servico.hosts

    @property
    def nome(self) -> str:
        return f"Medição em {self.hosts[0]}" if self.proprio else self.chave

    @property
    def sugestao(self) -> tuple[str, str] | None:
        return self.servico.sugestao


def _na_lista(s: Servico) -> bool:
    """Catálogo sem categoria: quem decide é a lista de bloqueio."""
    return s.conhecido and "categoria" not in s.entrada


def conhecidos(auditoria: dict) -> list[dict]:
    """Serviços da lista de bloqueio que a auditoria viu no site."""
    enderecos = [e.partition("/") for s in vistos(auditoria) if _na_lista(s) for e in s.enderecos]
    cookies = [c["nome"] for c in auditoria["cookies"] if c["situacao"] == Situacao.GRAVADO]
    anuncios = any(u.partition("/")[0].endswith("googletagmanager.com") for s in vistos(auditoria) if s.chave == "Anúncios do Google"
                   for u in s.enderecos)
    achados = []
    for s in servicos():
        caminho = s.get("caminho", "").strip("/")
        if not any(pertence(host, d) and resto.strip("/") == caminho for host, _, resto in enderecos for d in s["dominios"]):
            continue
        # O resultado guarda o endereço sem o código da conta: quem mostra a etiqueta de anúncios é o pedido ou o cookie.
        if s.get("id") and not anuncios and not any(n.startswith(p.rstrip("*")) for n in cookies for p in s["cookies"]):
            continue
        achados.append(s)
    return achados


def a_classificar(auditoria: dict) -> list[Recurso]:
    """Serviços de fora que a lista de bloqueio não cobre e medição feita pelo próprio site."""
    recursos = [Recurso(s.chave, s) for s in vistos(auditoria) if not _na_lista(s)]
    proprios: dict[str, list[str]] = {}
    for r in auditoria["rastreadores"]:
        url = urlsplit(r["url"])
        if r["proprio"] and url.hostname and not url.path.startswith(DA_CLOUDFLARE) and url.path not in proprios.get(url.hostname, []):
            proprios.setdefault(url.hostname, []).append(url.path)
    return recursos + [Recurso(f"proprio {h}", Servico(h, (h,), rastreador=True), tuple(c)) for h, c in proprios.items()]


def categoria(r: Recurso, respostas: dict[str, str]) -> str | None:
    """A resposta da pessoa ou, enquanto ela não confirma, a sugestão."""
    return respostas.get(f"recurso:{r.chave}.categoria") or (r.sugestao[0] if r.sugestao else None)


def opcionais_classificados(auditoria: dict, respostas: dict[str, str]) -> list[dict]:
    """Os que dependem da escolha, no formato de servicos-bloqueio.json."""
    achados = []
    for r in a_classificar(auditoria):
        tipo = categoria(r, respostas)
        if not tipo or tipo == NECESSARIO:
            continue
        nome = r.nome
        por_caminho: dict[str, list[str]] = {}
        if r.proprio:
            por_caminho = {c: list(r.hosts) for c in r.caminhos}
        else:
            # O serviço inteiro, e não só os endereços vistos: outra página pode usar os demais.
            for e in r.servico.entrada.get("enderecos") or r.servico.enderecos:
                host, barra, resto = e.partition("/")
                por_caminho.setdefault(barra + resto, []).append(host)
        for n, (caminho, dominios) in enumerate(por_caminho.items()):
            trecho = r.servico.entrada.get("trecho") or f'<script src="https://{dominios[0]}{caminho or "/ARQUIVO"}"></script>'
            achados.append(
                {
                    "nome": nome, "dominios": dominios, "categoria": tipo,
                    "cookies": _cookies_de_medicao(auditoria) if r.proprio else _cookies_no_site(auditoria, r.hosts),
                    "segurado": f"O recurso “{nome}” não foi carregado.",
                    "carregado": f"O recurso “{nome}” foi carregado.",
                    "trecho": trecho if n == 0 or r.proprio else None,
                }
                | ({"caminho": caminho} if caminho else {})
                | ({"cuidado": r.servico.entrada["cuidado"]} if n == 0 and "cuidado" in r.servico.entrada else {})
            )
    return achados


def necessarios_classificados(auditoria: dict, respostas: dict[str, str]) -> tuple[str, ...]:
    """Endereços que carregam sempre: "host" ou "host/caminho"."""
    return tuple(dict.fromkeys(
        e for r in a_classificar(auditoria) if not r.proprio and categoria(r, respostas) == NECESSARIO
        for e in (*r.servico.entrada.get("enderecos", ()), *r.servico.enderecos)
        # www.google.com inteiro deixaria passar, sem aviso, os mapas e os anúncios de outras páginas.
        if "/" in e or not geral(e) or reconhecer(urlsplit(f"https://{e}/"))
    ))


def categorias_presentes(auditoria: dict, respostas: dict[str, str]) -> list[str]:
    """Categorias que o banner precisa oferecer: sem elas, o recurso ficaria bloqueado para sempre."""
    encontrados = conhecidos(auditoria) + opcionais_classificados(auditoria, respostas)
    categorias = {s["categoria"] for s in encontrados} - {TODAS}
    if encontrados and not categorias:  # só o Tag Manager
        categorias = {DESEMPENHO}
    return sorted(categorias)


def _cookies_no_site(auditoria: dict, hosts: tuple[str, ...]) -> list[str]:
    """Cookies que esse serviço gravou no endereço do site: o código consegue apagá-los."""
    return sorted({
        c["nome"] for c in auditoria["cookies"]
        if c["situacao"] == Situacao.GRAVADO and c["dominio_proprio"] and c["origem"]
        and (urlsplit(c["origem"]).hostname or "") in hosts
    })


def _cookies_de_medicao(auditoria: dict) -> list[str]:
    return sorted({
        c["nome"] for c in auditoria["cookies"]
        if c["situacao"] == Situacao.GRAVADO and c["origem_propria"] and c["categoria"] == DESEMPENHO
    })
