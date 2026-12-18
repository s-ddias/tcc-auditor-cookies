"""Monta o site fictício da etapa "Veja funcionando".

O código de bloqueio e o banner são os mesmos do pacote. A diferença é que os
endereços de outras empresas são trocados por respostas inventadas, deste
computador: nada sai para a internet, nem quando a pessoa aceita.
"""

import json
from dataclasses import dataclass
from html import escape

from ..bloqueio import DADOS
from ..servicos import catalogo
from .trabalho import Trabalho

MODELO = DADOS / "aplicacao" / "site-ficticio.html"
# Endereço que a página pede para cada serviço conhecido.
ENDERECOS = {
    "Google Analytics": "https://www.googletagmanager.com/gtag/js?id=G-FICTICIO",
    "Google Tag Manager": "https://www.googletagmanager.com/gtm.js?id=GTM-FICTICIO",
    "YouTube": "https://www.youtube.com/embed/FICTICIO",
    "Anúncios do Google": "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js",
    "Facebook": "https://www.facebook.com/plugins/page.php?href=ficticio",
}
QUADROS = {"YouTube": "Vídeo da semana", "Facebook": "Nossa página no Facebook"}  # os que ocupam lugar na página


@dataclass(frozen=True)
class Peca:
    """Um recurso de fora na página fictícia."""

    nome: str
    url: str
    categoria: str | None  # None: ninguém classificou
    cookies: tuple[str, ...]
    segurado: str
    carregado: str

    @property
    def quadro(self) -> str | None:
        return QUADROS.get(self.nome) or next((s.get("quadro") for s in catalogo()["servicos"] if s["nome"] == self.nome), None)


@dataclass(frozen=True)
class Demonstracao:
    pagina: str
    pecas: tuple[Peca, ...]


def montar(trabalho: Trabalho) -> Demonstracao:
    pecas = _pecas(trabalho)
    partes = {
        "@@SIMULADOR@@": _SIMULADOR.replace("@@ENDERECOS@@", _json([p.url for p in pecas])),
        "@@BLOQUEIO@@": trabalho.bloqueio.html,
        "@@SCRIPTS@@": "\n".join(
            f'<script async data-cookies-src="{escape(p.url)}"></script>' for p in pecas if not p.quadro and p.categoria),
        "@@QUADROS@@": "\n".join(
            f'<section class="cartao"><h2>{p.quadro}</h2>\n<iframe title="{p.quadro}" '
            f'data-cookies-src="{escape(p.url)}"></iframe></section>' for p in pecas if p.quadro),
        "@@SEM_CLASSIFICACAO@@": "\n".join(
            f"<script>document.head.append(Object.assign(document.createElement('script'), "
            f"{{ src: {_json(p.url)} }}));</script>" for p in pecas if not p.categoria),
        "@@BANNER@@": trabalho.banner,
    }
    pagina = MODELO.read_text(encoding="utf-8")
    for marca, valor in partes.items():
        pagina = pagina.replace(marca, valor)
    return Demonstracao(pagina, pecas)


def resposta_simulada(peca: Peca) -> tuple[str, str]:
    """Conteúdo inventado que faz o papel da outra empresa: (tipo, corpo)."""
    if peca.quadro:
        return "text/html", _QUADRO_SIMULADO.replace("@@NOME@@", escape(peca.nome))
    linhas = [
        f"document.cookie = {_json(nome + '=simulado; Path=/; Max-Age=86400')};" for nome in peca.cookies
    ]
    return "text/javascript", "\n".join(linhas) or "// resposta simulada"


def _pecas(trabalho: Trabalho) -> tuple[Peca, ...]:
    pecas = {}
    for s in trabalho.servicos:
        url = ENDERECOS.get(s["nome"]) or f"https://{s['dominios'][0]}{s.get('caminho') or '/recurso.js'}"
        # O site de verdade deste computador não tem esses nomes: só o simulador responde.
        pecas.setdefault(s["nome"], Peca(
            s["nome"], url, s["categoria"], tuple(c.replace("*", "SIMULADO") for c in s["cookies"]),
            s["segurado"], s["carregado"]))
    for r in trabalho.sem_classificacao:
        pecas.setdefault(r.nome, Peca(
            r.nome, f"https://{r.hosts[0]}{r.caminhos[0] if r.caminhos else '/recurso.js'}", None, (), "",
            f"“{r.nome}” carregou sem perguntar, porque ninguém disse ainda para que serve."))
    return tuple(pecas.values())


def _json(valor: object) -> str:
    return json.dumps(valor, ensure_ascii=False).replace("<", "\\u003c")


# Entra antes do bloqueio: o código verdadeiro decide, e só depois o endereço liberado vira resposta local.
_SIMULADOR = """<script>
(() => {
  const ENDERECOS = @@ENDERECOS@@;
  const pedidos = [];
  for (const classe of [HTMLScriptElement, HTMLIFrameElement, HTMLImageElement]) {
    const original = Object.getOwnPropertyDescriptor(classe.prototype, "src");
    Object.defineProperty(classe.prototype, "src", { ...original, set(valor) {
      const n = ENDERECOS.indexOf(String(valor));
      if (n >= 0) pedidos.push(n);
      original.set.call(this, n < 0 ? valor : location.pathname + "simulado/" + n);
    } });
  }
  window.simulador = { pedidos, enderecos: () => [...new Set(pedidos)].map((n) => ENDERECOS[n]) };
})();
</script>"""

_QUADRO_SIMULADO = """<!DOCTYPE html><html lang="pt-BR"><meta charset="utf-8"><title>@@NOME@@ simulado</title>
<style>html, body { height: 100%; margin: 0; } body { display: grid; place-content: center; justify-items: center; gap: .5rem;
background: #1f2933; color: #fff; font: 16px/1.4 system-ui, sans-serif; text-align: center; }
b { display: grid; place-items: center; width: 64px; height: 44px; border-radius: 10px; background: #b42318; }</style>
<b aria-hidden="true">&#9654;</b><span>@@NOME@@ carregado</span><small>Conteúdo simulado, sem internet</small></html>"""
