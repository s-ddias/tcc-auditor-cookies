"""Gera rascunhos de banner e de política de cookies para um site.

São modelos fixos (sem IA), no formato do exemplo "Alpha" do Guia da ANPD:
aceitar e rejeitar no primeiro nível, categorias no segundo, e não necessários
desligados por padrão. O que a coleta não mostra fica marcado como [PREENCHER];
o que a ferramenta sugere e uma pessoa precisa confirmar, como [CONFERIR].
"""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .fornecedores import buscar_dominio, buscar_prazos
from .normalizador import Situacao
from .regras import AMBIGUO, DESEMPENHO, NECESSARIO, PUBLICIDADE
from .relatorio import descrever_validade
from .servicos import BRASIL, CONTROLADOR, SEM_PAIS, catalogo, descrever_cookie, descrever_nome, reconhecer, terceiros, vistos

AVISO = (
    "Rascunho gerado automaticamente. Não é parecer jurídico. "
    "Antes de publicar, o encarregado ou o jurídico precisa revisar e completar."
)

# categoria: (nome, para que serve)
OPCIONAIS = {
    "funcionalidade": ("Funcionalidade", "Lembram suas preferências e mostram recursos extras, como mapas e tradução."),
    DESEMPENHO: ("Desempenho", "Medem quantas pessoas visitam o site e quais páginas usam."),
    PUBLICIDADE: ("Publicidade", "Permitem que empresas mostrem anúncios ou formem perfis de interesse."),
}
# O que muda para quem recusa
SEM_OPCIONAIS = {
    "funcionalidade": "O site pode não lembrar as suas preferências. O resto funciona igual.",
    DESEMPENHO: "Nada muda no uso do site. Só não contamos a sua visita.",
    PUBLICIDADE: "Conteúdos de outras empresas, como vídeos, podem não aparecer. O resto funciona igual.",
}
# LGPD, art. 8º, § 6º, e art. 9º, § 2º: o aviso é para mudança que afeta a pessoa, não para correção de texto.
MUDANCAS = (
    "A data no início da página mostra a última mudança. Correções de texto mudam só a data.",
    "O aviso de cookies volta a aparecer, e pedimos a sua escolha de novo, só quando mudar algo que afeta você: para que "
    "usamos os dados, por quanto tempo, com quem eles são compartilhados ou quem é o responsável.",
    "Quando mudar algo que afeta você, vamos avisar na página inicial do site: para que usamos os dados, por quanto tempo, "
    "com quem eles são compartilhados ou quem é o responsável.",
)
PRIMEIRA_VERSAO = "Esta é a primeira versão desta política."
# Páginas oficiais de ajuda, consultadas em 15/12/2026
NAVEGADORES = {
    "Chrome": "https://support.google.com/chrome/answer/95647?hl=pt-BR",
    "Edge": "https://support.microsoft.com/pt-br/edge/manage-cookies-in-microsoft-edge-view-allow-block-delete-and-use",
    "Firefox": "https://support.mozilla.org/pt-BR/kb/limpe-cookies-e-dados-de-sites-no-firefox",
    "Safari no iPhone": "https://support.apple.com/pt-br/105082",
    "Safari no Mac": "https://support.apple.com/pt-br/guide/safari/sfri11471/mac",
}
TEXTO_NECESSARIOS = "Fazem o site funcionar com segurança. Não podem ser desligados."

NOMES = {NECESSARIO: "Necessários"} | {chave: nome for chave, (nome, _) in OPCIONAIS.items()}

# Sugestão pela finalidade, para o jurídico confirmar (Guia da ANPD, p. 21 e 24-26).
BASES_SUGERIDAS = {NECESSARIO: "Legítimo interesse (LGPD, art. 7º, IX)"} | dict.fromkeys(OPCIONAIS, "Consentimento (LGPD, art. 7º, I)")

COOKIE_DO_BANNER = "consentimento_cookies"
VALIDADE_DA_ESCOLHA = 180  # dias; proposta, o Guia não fixa prazo


class RascunhoIndisponivel(Exception):
    """A coleta não permite montar um rascunho confiável."""


@dataclass(frozen=True)
class Preenchimento:
    """O que a pessoa respondeu e reescreveu na aplicação.

    Vazio, o rascunho sai com os textos do modelo e todas as marcas a completar.
    """

    respostas: Mapping[str, str] = field(default_factory=dict)
    textos: Mapping[str, str] = field(default_factory=dict)
    ocultos: frozenset[str] = frozenset()  # o que a pessoa escolheu não exibir: ids de textos_padrao ou de SECOES

    def resposta(self, chave: str, marca: str) -> str:
        return self.respostas.get(chave, "").strip() or marca

    def texto(self, chave: str, padrao: str) -> str:
        return "" if chave in self.ocultos else self.textos.get(chave, "").strip() or padrao


VAZIO = Preenchimento()


def conferir_coleta(dados: dict) -> None:
    """Uma coleta incompleta daria uma política com cookies faltando."""
    coleta = dados["coleta"]
    if coleta["paginas_com_falha"] or coleta["pagina_incompleta"]:
        raise RascunhoIndisponivel("A página não carregou por inteiro. Repita a coleta antes do rascunho.")
    if not coleta["usou_base_de_cookies"]:
        raise RascunhoIndisponivel("A coleta foi feita sem a base de cookies. Repita com --cookie-db.")


def gravar_rascunhos(dados: dict, pasta: Path) -> list[Path]:
    """Grava a política e, se houver o que consentir, o banner."""
    conferir_coleta(dados)
    com_banner = bool(categorias_opcionais(dados))
    arquivos = {"politica-rascunho.html": gerar_politica(dados, com_banner)}
    if com_banner:
        arquivos["banner-rascunho.html"] = gerar_banner(dados)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, texto in arquivos.items():
        (pasta / nome).write_text(texto, encoding="utf-8")
    return [pasta / nome for nome in arquivos]


# Partes da política que não são só texto
SECOES = {
    "secao.responsavel": "Quem é responsável e o encarregado", "secao.cookies": "Lista de cookies",
    "secao.outras-tecnologias": "Outras tecnologias", "secao.compartilhamento": "Com quem os dados são compartilhados",
    "secao.exterior": "Envio de dados para fora do Brasil", "secao.escolhas": "Botões para mudar de ideia",
    "secao.direitos": "Seus direitos e como fazer um pedido",
}
# O que a lei ou o Guia pede de cada parte. Quem não está aqui só ajuda a leitura.
RISCOS = {
    "banner.texto": "Sem explicação, a permissão pode não valer: ela precisa ser informada (LGPD, art. 5º, XII, e art. 9º, § 1º).",
    "banner.link": "O Guia da ANPD recomenda um link fácil para a pessoa se informar e exercer os direitos (p. 31).",
    "politica.escolhas": "A pessoa precisa saber que pode voltar atrás, de graça e com facilidade (LGPD, art. 8º, § 5º).",
    "politica.navegador": "O Guia da ANPD recomenda explicar como bloquear cookies pelo navegador (p. 32).",
    "politica.direitos": "A política precisa citar os direitos da pessoa (LGPD, art. 9º, VII).",
    "politica.mudancas": "Mudança no uso dos dados precisa ser informada com destaque (LGPD, art. 8º, § 6º, e art. 9º, § 2º).",
    "politica.o-que-mudou": "Se houver mudança no uso dos dados, ela precisa ser dita com destaque (LGPD, art. 8º, § 6º).",
    "secao.responsavel": "A lei pede quem é o órgão e como falar com ele e com o encarregado (LGPD, art. 9º, III e IV, e art. 41, § 1º).",
    "secao.cookies": "A lei pede a finalidade, a forma e a duração do uso dos dados (LGPD, art. 9º, I e II).",
    "secao.outras-tecnologias": "A pessoa não fica sabendo de outras formas de uso dos dados dela (LGPD, art. 9º, I e II).",
    "secao.compartilhamento": "A lei pede com quem os dados são compartilhados e para quê (LGPD, art. 9º, V).",
    "secao.exterior": "A ANPD pede informação clara sobre a transferência de dados para fora do país (Resolução CD/ANPD nº 19/2024, art. 17).",
    "secao.escolhas": "Voltar atrás precisa ser fácil (LGPD, art. 8º, § 5º). O botão “Preferências de cookies” continua no site.",
    "secao.direitos": "A lei pede os direitos da pessoa e o caminho para exercê-los (LGPD, art. 9º, VII, e art. 18).",
} | {
    f"categoria.{c}": "O Guia da ANPD recomenda explicar cada tipo de cookie de forma simples (p. 31)." for c in NOMES
} | {
    f"recusar.{c}": "A pessoa tem direito de saber o que acontece se recusar (LGPD, art. 18, VIII)." for c in OPCIONAIS
}


def textos_padrao(dados: dict) -> dict[str, str]:
    """Textos que a pessoa pode reescrever na aplicação. Uma linha em branco separa parágrafos."""
    categorias = categorias_opcionais(dados)
    textos = {}
    if categorias:
        textos |= {
            "banner.titulo": "Você escolhe os cookies deste site",
            "banner.texto": "Os necessários fazem o site funcionar. Os opcionais só ligam se você aceitar. "
                            "Rejeitar não impede o uso dos serviços.",
            "banner.link": "Política de cookies e seus direitos",
        }
    textos["categoria.necessario"] = TEXTO_NECESSARIOS
    textos |= {f"categoria.{c}": OPCIONAIS[c][1] for c in categorias}
    textos |= {
        "politica.resumo": "\n".join(_frases_do_resumo(dados, categorias)),
        "politica.o-que-sao":
            "São pequenos arquivos que o site guarda no seu aparelho. Alguns fazem o site funcionar. "
            "Outros guardam preferências, medem visitas ou servem para publicidade.\n\n"
            "O cookie é próprio quando fica no endereço deste site, mesmo que outra empresa o tenha criado, "
            "e de terceiro quando fica no endereço de outra empresa.",
    }
    if terceiros(dados):
        textos["politica.compartilhamento"] = (
            "Ao abrir a página inicial, seu navegador se conecta a estas empresas e órgãos, que recebem ao menos o seu "
            "endereço IP."
        )
    if categorias:
        textos["politica.escolhas"] = (
            "Você pode aceitar, recusar ou escolher por categoria, e mudar a qualquer momento. "
            "Recusar os opcionais não impede o uso dos serviços."
        )
        textos |= {f"recusar.{c}": _sem_opcionais(c, dados) for c in categorias}
    textos |= {
        "politica.navegador":
            "Você também pode apagar os cookies já gravados e bloquear novos, inclusive os de terceiros, nas "
            "configurações do navegador. Bloquear os necessários pode fazer partes do site pararem de funcionar.",
        "politica.direitos":
            "Você pode, de graça, pedir acesso aos seus dados, corrigi-los, pedir a eliminação, se opor ao uso e "
            "retirar a sua permissão, entre outros direitos da Lei Geral de Proteção de Dados (Lei nº 13.709/2018, "
            "art. 18).",
        "politica.mudancas": f"{MUDANCAS[0]}\n\n{MUDANCAS[1 if categorias else 2]}",
        "politica.o-que-mudou": PRIMEIRA_VERSAO,
    }
    return textos


def _sem_opcionais(categoria: str, dados: dict) -> str:
    """Com os recursos classificados, dá para dizer quais deixam de aparecer."""
    nomes = list(dict.fromkeys(s["nome"] for s in dados.get("servicos_classificados", []) if s["categoria"] == categoria))
    if categoria == DESEMPENHO or not nomes:
        return SEM_OPCIONAIS[categoria]
    return f"Não {'carrega' if len(nomes) == 1 else 'carregam'}: {_enumerar(nomes)}. O resto do site funciona igual."


def _enumerar(nomes: list[str]) -> str:
    return " e ".join(", ".join(nomes).rsplit(", ", 1))


def _paragrafos(texto: str) -> str:
    return "".join(f"<p>{escape(p.strip())}</p>" for p in re.split(r"\n\s*\n", texto) if p.strip())


def com_links(texto: str) -> str:
    """Endereço de página e e-mail viram link. O resto sai como texto."""
    def ligar(m: re.Match) -> str:
        fim = len(m[0].rstrip(".,;"))
        alvo, sobra = m[0][:fim], m[0][fim:]
        return f'<a href="{alvo if alvo.startswith("http") else f"mailto:{alvo}"}">{alvo}</a>{sobra}'

    return re.sub(r"https?://[^\s<>\"]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", ligar, escape(texto))


# Banner


def gerar_banner(dados: dict, p: Preenchimento = VAZIO) -> str:
    textos = {chave: escape(p.texto(chave, padrao)) for chave, padrao in textos_padrao(dados).items()}
    opcoes = "".join(
        f"""
      <label class="bc-opcao"><input type="checkbox" name="{chave}" data-nome="{OPCIONAIS[chave][0]}">
        <span><strong>{OPCIONAIS[chave][0]}.</strong> {textos[f"categoria.{chave}"]}</span></label>"""
        for chave in categorias_opcionais(dados)
    )
    modelo = _MODELO_BANNER
    for texto, linha in _LINHAS_DO_BANNER.items():
        if not textos.get(texto):
            modelo = modelo.replace(linha, "")
    for marca, valor in {
        "@@AVISO@@": AVISO,
        "@@OPCOES@@": opcoes,
        "@@NECESSARIOS@@": textos["categoria.necessario"],
        "@@TITULO@@": textos.get("banner.titulo", ""),
        "@@TEXTO@@": textos.get("banner.texto", ""),
        "@@LINK@@": textos.get("banner.link", ""),
        "@@POLITICA@@": escape(p.resposta("politica.endereco", "[PREENCHER: endereço da política]")),
        "@@COOKIE@@": COOKIE_DO_BANNER,
        "@@VERSAO@@": versao_da_escolha(dados, p),
        "@@DIAS@@": str(_dias_da_escolha(p)),
    }.items():
        modelo = modelo.replace(marca, valor)
    return modelo


def versao_da_escolha(dados: dict, p: Preenchimento = VAZIO) -> str:
    """Muda só quando muda o que a pessoa aceitou: aí o aviso volta, e a escolha antiga deixa de valer.

    Fica de fora o texto, que pode ser corrigido sem perguntar de novo (LGPD, art. 8º, § 6º).
    """
    opcionais = categorias_opcionais(dados)
    servicos = {(s["nome"], s["categoria"]) for s in dados.get("servicos_classificados", []) if s["categoria"] != NECESSARIO}
    nomes = {nome for nome, _ in servicos}
    aceito = [
        opcionais,
        sorted(servicos),
        sorted({(c["nome"], c["categoria"]) for c in dados["cookies"]
                if c["situacao"] == Situacao.GRAVADO and c["categoria"] in opcionais
                # Um serviço já aceito pode trocar os cookies dele sem mudar o que faz com os dados.
                and not _servico_de(c["origem"], dados)}),
        sorted((e["nome"], e["papel"] or "", e["prazo"] or "") for e in empresas(dados, p) if e["nome"] in nomes),
        re.sub(r"\D", "", p.resposta("orgao.cnpj", "")),
    ]
    return hashlib.sha256(json.dumps(aceito, ensure_ascii=False).encode()).hexdigest()[:8]


def _dias_da_escolha(p: Preenchimento) -> int:
    resposta = p.resposta("banner.dias", "")
    return int(resposta) if resposta.isdecimal() and int(resposta) else VALIDADE_DA_ESCOLHA


def categorias_opcionais(dados: dict) -> list[str]:
    presentes = {c for c in OPCIONAIS if c in _agrupar(dados["cookies"])}
    # A aplicação já sabe o que a prefeitura classificou; sem ela, vale o que a auditoria viu.
    classificadas = dados.get("categorias_dos_recursos")
    presentes |= categorias_dos_rastreadores(dados) if classificadas is None else set(classificadas)
    return [c for c in OPCIONAIS if c in presentes]


def categorias_dos_rastreadores(dados: dict) -> set[str]:
    """Há rastreador que não grava cookie: também depende da escolha."""
    conclusoes = {i["id"]: i["evidencias"] for i in dados["itens"]}
    return ({PUBLICIDADE} if conclusoes["A2"] else set()) | (
        {DESEMPENHO} if conclusoes["A3"] or conclusoes["A4"] else set())


# O que sai inteiro do banner quando a pessoa escolhe não exibir
_LINHAS_DO_BANNER = {
    "banner.titulo": '  <p class="bc-titulo">@@TITULO@@</p>\n',
    "banner.texto": "  <p>@@TEXTO@@</p>\n",
    "banner.link": '  <p><a href="@@POLITICA@@">@@LINK@@</a></p>\n',
}

_MODELO_BANNER = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rascunho de banner de cookies</title>
</head>
<body style="font: 16px/1.5 system-ui, sans-serif; max-width: 46rem; margin: 2rem auto 22rem; padding: 0 1rem; color: #1f2933">
<h1>Rascunho de banner de cookies</h1>
<p><strong>@@AVISO@@</strong></p>
<p>O aviso aparece embaixo desta página, como apareceria no site. Teste os botões.</p>
<h2>Para a equipe técnica</h2>
<ol>
<li>Copie o trecho entre "INÍCIO DO BANNER" e "FIM DO BANNER" para o fim do <code>body</code> do site.</li>
<li><strong>O banner sozinho não bloqueia nada.</strong> Retire da página os scripts, vídeos e mapas que dependem
de escolha e carregue-os só quando a categoria for aceita:
<pre>document.addEventListener("consentimento-cookies", (e) =&gt; {
  if (e.detail.desempenho) { /* carregar a ferramenta de medição */ }
});</pre></li>
<li>Registre esse código antes do banner, para ele receber a escolha já guardada.</li>
<li>Se a pessoa retirar uma permissão, a página recarrega. Apague também os cookies já gravados da categoria.</li>
<li>Troque o endereço da política de cookies.</li>
<li>Deixe o banner também na página da política: os botões de lá dependem dele.</li>
</ol>
<p>Escolha registrada agora: <code id="demonstracao">nenhuma</code></p>
<script>
document.addEventListener("consentimento-cookies", (e) => {
  document.getElementById("demonstracao").textContent = JSON.stringify(e.detail);
});
</script>

<!-- INÍCIO DO BANNER. @@AVISO@@ -->
<style>
.bc-caixa { position: fixed; left: 1rem; bottom: 1rem; z-index: 9999; box-sizing: border-box;
  width: min(24rem, calc(100vw - 2rem)); max-height: calc(100vh - 2rem); overflow-y: auto;
  background: #fff; color: #1f2933; border: 1px solid #b8c4ce; border-radius: 12px; box-shadow: 0 8px 32px rgba(0,0,0,.25);
  padding: 1.25rem; font: 16px/1.5 system-ui, sans-serif; text-align: left; }
.bc-caixa[hidden], .bc-caixa [hidden] { display: none; }
.bc-caixa p { margin: 0 0 .75rem; }
.bc-caixa .bc-titulo { font-size: 1.125rem; font-weight: 700; line-height: 1.3; margin-bottom: .5rem; }
.bc-caixa .bc-mudou { border-left: 4px solid #f0a500; padding-left: .75rem; }
.bc-caixa a { color: #0b5c8a; }
.bc-botoes { display: flex; flex-direction: column; gap: .5rem; }
.bc-botao { width: 100%; min-height: 46px; margin: 0; padding: .5rem 1rem; border: 2px solid #0b5c8a; border-radius: 8px;
  background: #0b5c8a; color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
.bc-botao-claro { background: #fff; color: #0b5c8a; }
.bc-opcao { display: flex; gap: .6rem; align-items: flex-start; margin: 0 0 .6rem; }
.bc-opcao input { width: 1.2rem; height: 1.2rem; margin-top: .15rem; flex: none; }
.bc-caixa :focus-visible, .bc-reabrir:focus-visible { outline: 3px solid #f0a500; outline-offset: 2px; }
.bc-reabrir { position: fixed; left: 1rem; bottom: 1rem; z-index: 9998; min-height: 44px; padding: .4rem .9rem;
  border: 1px solid #0b5c8a; border-radius: 4px; background: #fff; color: #0b5c8a; font: inherit; cursor: pointer; }
.bc-reabrir[hidden] { display: none; }
@media (max-width: 30rem) {
  .bc-caixa { left: .5rem; bottom: .5rem; width: calc(100vw - 1rem); max-height: calc(100vh - 1rem); padding: 1rem; }
}
</style>
<div id="banner-cookies" class="bc-caixa" role="region" aria-label="Aviso de cookies">
  <p class="bc-titulo">@@TITULO@@</p>
  <p id="bc-mudou" class="bc-mudou" hidden>Mudamos a forma de usar os dados. Por isso, pedimos a sua escolha de novo.
    <a href="@@POLITICA@@#mudancas">Veja o que mudou</a></p>
  <p>@@TEXTO@@</p>
  <p><a href="@@POLITICA@@">@@LINK@@</a></p>
  <div id="bc-categorias" hidden>
    <label class="bc-opcao"><input type="checkbox" checked disabled>
      <span><strong>Necessários.</strong> @@NECESSARIOS@@</span></label>@@OPCOES@@
    <p><button type="button" id="bc-salvar" class="bc-botao bc-botao-claro">Salvar escolhas</button></p>
  </div>
  <div class="bc-botoes">
    <button type="button" id="bc-aceitar" class="bc-botao">Aceitar</button>
    <button type="button" id="bc-rejeitar" class="bc-botao">Rejeitar</button>
    <button type="button" id="bc-configurar" class="bc-botao bc-botao-claro" aria-expanded="false"
      aria-controls="bc-categorias">Configurar</button>
  </div>
</div>
<button type="button" id="bc-reabrir" class="bc-reabrir" hidden>Preferências de cookies</button>
<script>
(() => {
  const NOME = "@@COOKIE@@";
  const VERSAO = "@@VERSAO@@"; // muda quando muda o uso dos dados: aí a escolha antiga deixa de valer
  const DIAS = @@DIAS@@; // por quanto tempo guardar a escolha; o Guia da ANPD não fixa prazo
  const pegar = (id) => document.getElementById(id);
  const banner = pegar("banner-cookies");
  const categorias = pegar("bc-categorias");
  const opcoes = [...categorias.querySelectorAll("input[name]")];

  function ler() {
    const par = document.cookie.split("; ").find((c) => c.startsWith(NOME + "="));
    try { return par ? JSON.parse(decodeURIComponent(par.slice(NOME.length + 1))) : null; }
    catch { return null; }
  }
  // A escolha feita para esta versão do aviso.
  function valida() {
    const escolha = ler();
    return escolha && escolha.versao === VERSAO ? escolha : null;
  }
  function configurar(abrir) {
    categorias.hidden = !abrir;
    pegar("bc-configurar").setAttribute("aria-expanded", String(abrir));
  }
  function aplicar(escolha) {
    opcoes.forEach((o) => { o.checked = escolha[o.name] === true; });
    banner.hidden = true;
    pegar("bc-mudou").hidden = true;
    pegar("bc-reabrir").hidden = false;
    document.querySelectorAll("[data-cookies-situacao]").forEach((e) => {
      e.textContent = "Você permitiu? " + opcoes.map((o) =>
        o.dataset.nome + (o.checked ? ": sim" : ": não")).join("; ") + ".";
    });
    document.dispatchEvent(new CustomEvent("consentimento-cookies", { detail: escolha }));
  }
  function guardar(permitida) {
    const anterior = valida();
    const escolha = { ...Object.fromEntries(opcoes.map((o) => [o.name, permitida(o)])), versao: VERSAO };
    const seguro = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = NOME + "=" + encodeURIComponent(JSON.stringify(escolha)) +
      "; Max-Age=" + DIAS * 86400 + "; Path=/; SameSite=Lax" + seguro;
    // O que já foi carregado só para de funcionar com a página nova.
    if (anterior && opcoes.some((o) => anterior[o.name] && !escolha[o.name])) location.reload();
    else aplicar(escolha);
  }

  pegar("bc-aceitar").addEventListener("click", () => guardar(() => true));
  pegar("bc-rejeitar").addEventListener("click", () => guardar(() => false));
  pegar("bc-salvar").addEventListener("click", () => guardar((o) => o.checked));
  pegar("bc-configurar").addEventListener("click", () => configurar(categorias.hidden));
  function reabrir() {
    banner.hidden = false;
    pegar("bc-reabrir").hidden = true;
    configurar(true);
    pegar("bc-configurar").focus();
  }
  pegar("bc-reabrir").addEventListener("click", reabrir);
  // Botões da página da política de cookies
  document.querySelectorAll("[data-cookies]").forEach((b) => b.addEventListener("click", () =>
    b.dataset.cookies === "rejeitar" ? guardar(() => false) : reabrir()));

  if (valida()) aplicar(valida());
  else pegar("bc-mudou").hidden = !ler(); // já tinha escolhido, e o uso dos dados mudou
})();
</script>
<!-- FIM DO BANNER -->
</body>
</html>
"""


# Política


def gerar_politica(
    dados: dict, com_banner: bool = True, p: Preenchimento = VAZIO, quadro: str | None = None
) -> str:
    """quadro: aviso do topo para quem vai publicar. None usa o do modelo."""
    grupos = _agrupar(dados["cookies"])
    textos = {chave: p.texto(chave, padrao) for chave, padrao in textos_padrao(dados).items()}
    site = escape(urlsplit(dados["site"]["url_final"]).hostname or "")
    pendentes = [*grupos.get(AMBIGUO, []), *grupos.get(None, [])]
    secoes = [
        ("responsavel", "Quem é responsável", _responsavel(site, p)),
        ("o-que-sao", "O que são cookies", _paragrafos(textos["politica.o-que-sao"])),
        ("cookies", "Cookies que usamos", _cookies_usados(dados, grupos, pendentes, com_banner, p, textos)),
        ("outras-tecnologias", "Outras tecnologias", _outras_tecnologias(dados, p)),
        ("compartilhamento", "Com quem os dados são compartilhados",
         _terceiros(dados, p, textos) + _prazos(dados, p)),
        ("exterior", "Envio de dados para fora do Brasil", _exterior(dados, p)),
        ("escolhas", "Como escolher ou mudar de ideia", _escolhas(bool(pendentes), com_banner, textos)),
        ("navegador", "Como apagar ou bloquear pelo navegador", _navegador(textos)),
        ("direitos", "Seus direitos", _direitos(p, textos)),
        ("mudancas", "Mudanças nesta política",
         _paragrafos(textos["politica.mudancas"])
         + ("<h3>O que mudou</h3>" + _paragrafos(textos["politica.o-que-mudou"]) if textos["politica.o-que-mudou"] else "")),
    ]
    secoes = [s for s in secoes if s[2] and f"secao.{s[0]}" not in p.ocultos]
    sumario = "".join(f'<li><a href="#{id_}">{titulo}</a></li>' for id_, titulo, _ in secoes)
    partes = [
        _antes_de_publicar(com_banner) if quadro is None else quadro,
        "<h1>Política de cookies</h1>",
        f"<p>Última atualização: {escape(p.resposta('politica.data', '[PREENCHER: data]'))}.</p>",
        _resumo(textos["politica.resumo"]),
        f'<nav aria-label="Nesta página"><h2>Nesta página</h2><ol>{sumario}</ol></nav>',
        *(f'<h2 id="{id_}">{titulo}</h2>\n{texto}' for id_, titulo, texto in secoes),
    ]
    corpo = re.sub(
        r"\[(PREENCHER|CONFERIR)[^\]]*\]",
        lambda m: f'<mark class="{m[1].lower()}">{m[0]}</mark>',
        "\n".join(partes),
    )
    return (
        '<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Rascunho de política de cookies</title>\n<style>{_ESTILO_POLITICA}</style>\n</head>\n"
        f"<body>\n{corpo}\n</body>\n</html>\n"
    )


def _antes_de_publicar(com_banner: bool) -> str:
    """Quadro para quem vai publicar; não faz parte da política."""
    bloqueio = (
        "<li><strong>Só publique depois que o site bloquear de verdade os cookies opcionais até a pessoa aceitar.</strong> "
        "Antes disso, o texto abaixo seria falso, e o consentimento, inválido (LGPD, art. 9º, § 1º).</li>"
        "<li>Mantenha o banner nesta página: os botões da política dependem dele.</li>"
        if com_banner else ""
    )
    return (
        f'<div class="aviso"><h2>Antes de publicar (apague este quadro)</h2><p><strong>{AVISO}</strong></p><ul>'
        + bloqueio
        + "<li>A coleta viu só a página inicial. Outras páginas podem usar outros cookies: confira e complete.</li>"
        "<li>Trechos em amarelo: preencha. Trechos em azul: sugestão da ferramenta, confira. Depois, apague as "
        "marcas.</li></ul></div>"
    )


def _resumo(texto: str) -> str:
    frases = [escape(f.strip()) for f in texto.splitlines() if f.strip()]
    if not frases:
        return ""
    return '<div class="resumo"><h2>Em resumo</h2><ul>' + "".join(f"<li>{f}</li>" for f in frases) + "</ul></div>"


def _frases_do_resumo(dados: dict, categorias: list[str]) -> list[str]:
    frases = ["Usamos cookies necessários para o site funcionar."]
    if categorias:
        nomes = " e ".join(", ".join(OPCIONAIS[c][0].lower() for c in categorias).rsplit(", ", 1))
        frases += [
            f"Com a sua permissão, usamos também cookies de {nomes}.",
            "Você pode recusar os opcionais e continuar usando os serviços.",
            "Você pode mudar de ideia quando quiser.",
        ]
    elif not any(c["situacao"] == Situacao.GRAVADO and c["categoria"] in (AMBIGUO, None) for c in dados["cookies"]):
        frases.append("Não usamos cookies opcionais.")
    if terceiros(dados):
        frases.append("Algumas empresas e órgãos recebem dados da sua visita.")
    return frases


def _responsavel(site: str, p: Preenchimento) -> str:
    def r(chave: str, marca: str) -> str:
        return com_links(p.resposta(chave, f"[PREENCHER: {marca}]"))

    return (
        f"<p>O site {site} é mantido por {r('orgao.nome', 'nome do órgão')}, "
        f"{r('orgao.endereco', 'endereço')}, CNPJ {r('orgao.cnpj', 'número')}, que decide como os "
        f"dados pessoais são usados (controlador). Contato do órgão: "
        f"{r('orgao.contato', 'telefone, e-mail ou página')}.</p>"
        f"<p>Encarregado pelos dados pessoais: "
        f"{r('encarregado.nome', 'nome completo; se for empresa, também o nome da pessoa responsável')}. "
        f"Contato do encarregado: {r('encarregado.contato', 'e-mail ou outro canal')}.</p>"
    )


def _direitos(p: Preenchimento, textos: dict) -> str:
    privacidade = com_links(p.resposta("privacidade.endereco", "[PREENCHER: endereço]"))
    # Com as duas políticas na mesma página, o link levaria ao mesmo lugar.
    todos = "" if p.resposta("politica.mesma", "") == "sim" else f"<p>Veja todos na nossa Política de Privacidade: {privacidade}.</p>"
    return (
        _paragrafos(textos["politica.direitos"]) + todos
        + f"<p>Para fazer um pedido: {com_links(p.resposta('direitos.canal', '[PREENCHER: canal de atendimento]'))}. "
        "Você também pode reclamar à Agência Nacional de Proteção de Dados (ANPD).</p>"
    )


def _cookies_usados(
    dados: dict, grupos: dict, pendentes: list[dict], com_banner: bool, p: Preenchimento, textos: dict
) -> str:
    def base(categoria: str) -> str:
        return f"Base legal: {escape(p.resposta(f'base_legal.{categoria}', f'{BASES_SUGERIDAS[categoria]} [CONFERIR]'))}."

    partes = [
        "<h3>Necessários</h3>",
        _paragrafos(textos["categoria.necessario"]) + f"<p>{base(NECESSARIO)}</p>",
        _tabela(list(grupos.get(NECESSARIO, [])), p, dados, com_banner),
    ]
    for chave in categorias_opcionais(dados):
        partes += [
            f"<h3>{OPCIONAIS[chave][0]}</h3>",
            _paragrafos(textos[f"categoria.{chave}"]),
            f"<p>Só são usados com a sua permissão. {base(chave)}</p>",
            f"<p><strong>Se você recusar:</strong> {escape(recusa)}</p>" if (recusa := textos[f"recusar.{chave}"]) else "",
            _tabela(grupos[chave], p, dados) if chave in grupos
            else "<p>Não gravam cookies, mas enviam dados da visita a terceiros.</p>",
        ]
    if pendentes:
        partes += [
            '<div class="aviso"><h3>[PREENCHER: classificar antes de publicar]</h3>',
            "<p>Estes cookies ainda não têm categoria. Mova cada um para a categoria certa e apague este quadro. "
            "A sugestão vem da descrição do fabricante e precisa de confirmação.</p>",
            _tabela(pendentes, p, dados, com_sugestao=True),
            "</div>",
        ]
    return "\n".join(partes)


def _outras_tecnologias(dados: dict, p: Preenchimento) -> str:
    """localStorage e rastreadores que não deixaram cookie na coleta."""
    partes = []
    if dados["local_storage"]:
        linhas = []
        for i in dados["local_storage"]:
            chave, sabido = f"armazenamento:{i['chave']}", descrever_item(i, dados)
            linhas.append([
                i["chave"],
                p.resposta(f"{chave}.finalidade", _sugerido(sabido.get("finalidade"), "finalidade")),
                p.resposta(f"{chave}.dados", _sugerido(sabido.get("dados"), "dados")),
                p.resposta(f"{chave}.quem", quem_gravou(i)),
            ])
        partes += [
            "<h3>Armazenamento local</h3>",
            "<p>É um espaço do navegador parecido com o dos cookies, mas sem prazo para expirar. "
            "Os dados ficam até o site ou você apagar.</p>",
            _montar_tabela(["Item", "Para que serve", "Que dados guarda", "Quem gravou"], linhas),
        ]
    hosts = _rastreadores_sem_cookie(dados)
    sem_cookie = [e for e in empresas(dados, p) if not hosts.isdisjoint(e["hosts"])]
    do_site = sorted(hosts - {h for e in sem_cookie for h in e["hosts"]})
    if hosts:
        partes += [
            "<h3>Rastreadores sem cookie</h3>",
            "<p>Estes endereços recebem dados da visita, mas não gravaram cookies quando abrimos a página. "
            "<strong>Apagar ou bloquear cookies no navegador não impede esse envio.</strong></p>",
            _montar_tabela(
                ["Serviço", "Para quê", "Endereços"],
                [[_nome_e_empresa(e), _valor(e, "para_que"), ", ".join(h for h in e["hosts"] if h in hosts)] for e in sem_cookie]
                + [["Este site", "Contar visitas", h] for h in do_site],
            ),
        ]
    return "\n".join(partes) or "<p>Não encontramos outras formas de rastreamento na página inicial.</p>"


def _rastreadores_sem_cookie(dados: dict) -> set[str]:
    com_cookie = set()
    for c in dados["cookies"]:
        if c["situacao"] == Situacao.GRAVADO:
            com_cookie |= {urlsplit(c["origem"] or "").hostname, c["dominio"].lstrip(".")}
    hosts = {urlsplit(r["url"]).hostname for r in dados["rastreadores"]}
    return {h for h in hosts if h and h not in com_cookie}


def quem_gravou(item: dict) -> str:
    if item["origem_propria"]:
        return "Este site"
    return empresa_do_endereco(item["origem"]) or "[PREENCHER: origem não identificada]"


def empresa_do_endereco(origem: str | None) -> str | None:
    """O nome da empresa ou, se ninguém a conhece, o endereço."""
    url = urlsplit(origem or "")
    if not url.hostname:
        return None
    if achado := reconhecer(url):
        return catalogo()["empresas"][achado[0]["empresa"]]["nome"]
    return (buscar_dominio(url.hostname) or {}).get("empresa") or url.hostname


# Quem recebe os dados


ROTULOS = {"empresa": "empresa ou órgão", "para_que": "para quê", "papel": "operador ou controlador",
           "pais": "país", "prazo": "por quanto tempo", "protecao": "proteção"}


def empresas(dados: dict, p: Preenchimento = VAZIO) -> list[dict]:
    """Um item por serviço de fora. "a_conferir" diz o que é só sugestão e ninguém confirmou."""
    linhas = []
    for s in vistos(dados):
        recurso = f"recurso:{s.chave}"
        linha = {
            "nome": s.chave, "chave": s.chave, "hosts": s.hosts, "conhecido": s.conhecido,
            "link": s.dados_da_empresa.get("politica"), "garantia": s.dados_da_empresa.get("garantia"),
            "empresa": s.empresa or p.resposta(f"{recurso}.empresa", "") or None,
            "para_que": s.para_que or p.resposta(f"{recurso}.servico", "") or None,
            "pais": s.pais or p.resposta(f"{recurso}.pais", "") or None,
        }
        sugeridos = {"papel": s.entrada.get("papel"), "prazo": s.entrada.get("prazo")}
        linha["a_conferir"] = {c for c in sugeridos if not p.resposta(f"{c}:{s.chave}", "")}
        linhas.append(linha | {c: p.resposta(f"{c}:{s.chave}", "") or v for c, v in sugeridos.items()})
    return linhas


def _valor(linha: dict, campo: str) -> str:
    if not linha[campo]:
        return f"[PREENCHER: {ROTULOS[campo]}]"
    return linha[campo] + (" [CONFERIR]" if campo in linha["a_conferir"] else "")


def _nome_e_empresa(linha: dict) -> str:
    empresa = _valor(linha, "empresa")
    return empresa if linha["nome"] in empresa else f"{linha['nome']} ({empresa})"


# Países da União Europeia: a ANPD reconheceu o nível de proteção (Resolução CD/ANPD nº 32/2026)
UNIAO_EUROPEIA = (
    "Alemanha", "Áustria", "Bélgica", "Bulgária", "Chéquia", "Chipre", "Croácia", "Dinamarca", "Eslováquia", "Eslovênia",
    "Espanha", "Estônia", "Finlândia", "França", "Grécia", "Hungria", "Irlanda", "Itália", "Letônia", "Lituânia",
    "Luxemburgo", "Malta", "Países Baixos", "Polônia", "Portugal", "Romênia", "Suécia",
)
PAIS_RECONHECIDO = "País com proteção reconhecida pela ANPD"
SEM_PROTECAO_PUBLICADA = "Não informada pela empresa"
# Resolução CD/ANPD nº 19/2024, arts. 3º, V, 5º e 6º
ENVIO, COLETA = "envio", "coleta"
CAMINHOS = {
    ENVIO: "O órgão usa o serviço da empresa, e os dados vão para ela (transferência internacional).",
    COLETA: "A empresa recebe direto do seu navegador (coleta internacional).",
}


def destinos(dados: dict, p: Preenchimento = VAZIO) -> list[dict]:
    """Junta os serviços da mesma empresa com o mesmo papel: é o papel que separa envio de coleta direta."""
    grupos: dict[tuple[str, str], dict] = {}
    for e in empresas(dados, p):
        nome, papel = e["empresa"] or e["nome"], e["papel"] or ""
        grupo = grupos.setdefault((nome, papel), {
            "chave": f"exterior:{nome}/{papel}", "empresa": nome, "papel": papel, "servicos": [], "pais_sugerido": e["pais"],
            "link": e["link"], "garantia": e["garantia"],
        })
        grupo["servicos"].append(e["nome"])
    achados = []
    for g in grupos.values():
        pais = p.resposta(f"{g['chave']}.pais", "") or g["pais_sugerido"]
        caso = ENVIO if g["papel"] and g["papel"] != CONTROLADOR else COLETA
        protecao = PAIS_RECONHECIDO if pais in UNIAO_EUROPEIA else g["garantia"] or SEM_PROTECAO_PUBLICADA
        achados.append(g | {"pais": pais, "caso_sugerido": caso, "protecao_sugerida": protecao})
    return achados


def empresa_e_servicos(g: dict) -> str:
    outros = [s for s in g["servicos"] if s not in g["empresa"]]
    return g["empresa"] + (f" ({_enumerar(outros)})" if outros else "")


def _exterior(dados: dict, p: Preenchimento) -> str:
    todos = destinos(dados, p)
    fora = [g for g in todos if g["pais"] != BRASIL]
    if not fora:
        return "<p>Não identificamos envio de dados da sua visita para fora do Brasil.</p>"
    linhas = []
    for g in fora:
        def r(campo: str, sugestao: str | None, chave: str = g["chave"]) -> str:
            return p.resposta(f"{chave}.{campo}", _sugerido(sugestao, ROTULOS.get(campo, campo)))

        caso = p.resposta(f"{g['chave']}.caso", "") or g["caso_sugerido"]
        linhas.append([
            empresa_e_servicos(g), r("pais", g["pais_sugerido"]),
            CAMINHOS[caso] + ("" if p.resposta(f"{g['chave']}.caso", "") else " [CONFERIR]"),
            r("protecao", g["protecao_sugerida"]) if caso == ENVIO else "A da política da empresa",
            ("Ler", g["link"]) if g["link"] else "",
        ])
    detalhe = "" if "secao.compartilhamento" in p.ocultos else (
        " O que cada uma recebe, para quê e por quanto tempo está na seção "
        '<a href="#compartilhamento">Com quem os dados são compartilhados</a>.')
    duvida = " ou não dizem onde ficam" if any(p.resposta(f"{g['chave']}.pais", "") == SEM_PAIS for g in fora) else ""
    return (
        f"<p>Estas empresas ficam fora do Brasil{duvida}.{detalhe}</p>"
        + _montar_tabela(["Empresa", "País", "Como os dados chegam lá", "Proteção", "Política da empresa"], linhas)
    )


def _escolhas(ha_pendentes: bool, com_banner: bool, textos: dict) -> str:
    if com_banner:
        return (
            _paragrafos(textos["politica.escolhas"])
            + '<p class="botoes"><button type="button" data-cookies="rejeitar">Rejeitar</button> '
            '<button type="button" data-cookies="configurar">Mudar minhas escolhas</button></p>'
            '<p role="status" data-cookies-situacao>Você ainda não fez uma escolha.</p>'
        )
    if ha_pendentes:
        return "<p>[PREENCHER: se algum cookie do quadro acima não for necessário, o site precisa de banner]</p>"
    return "<p>Este site usa só cookies necessários, por isso não pede consentimento.</p>"


def _navegador(textos: dict) -> str:
    if not textos["politica.navegador"]:
        return ""
    links = "".join(f'<li><a href="{url}">{nome}</a></li>' for nome, url in NAVEGADORES.items())
    return _paragrafos(textos["politica.navegador"]) + f"<p>Veja como fazer:</p><ul>{links}</ul>"


_ESTILO_POLITICA = """
body { font: 16px/1.6 system-ui, sans-serif; max-width: 62rem; margin: 2rem auto; padding: 0 1rem; color: #1f2933; }
h1, h2, h3 { line-height: 1.3; } h2 { margin-top: 2rem; }
mark { background: #ffe9a8; padding: 0 .15rem; } mark.conferir { background: #cfe8fb; }
a { color: #0b5c8a; }
.resumo { background: #f1f5f9; padding: .25rem 1.25rem .75rem; } .resumo h2, .aviso h2, nav h2 { margin-top: .75rem; font-size: 1.2rem; }
.botoes button { min-height: 44px; padding: .5rem 1rem; margin: 0 .5rem .5rem 0; border: 2px solid #0b5c8a;
  border-radius: 4px; background: #0b5c8a; color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
button:focus-visible, a:focus-visible { outline: 3px solid #f0a500; outline-offset: 2px; }
.aviso { border: 2px solid #b7791f; padding: .75rem 1rem; margin: 1.5rem 0; }
.tabela { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: .925rem; }
th, td { border: 1px solid #cbd2d9; padding: .45rem .6rem; text-align: left; overflow-wrap: break-word; }
td:first-child { overflow-wrap: anywhere; min-width: 8rem; }
"""


def chave_do_cookie(c: dict) -> str:
    return f"cookie:{c['nome']}@{c['dominio'].lstrip('.')}"


def _sugerido(valor: str | None, marca: str) -> str:
    return f"{valor} [CONFERIR]" if valor else f"[PREENCHER: {marca}]"


# Quando a base diz o tipo do cookie, mas ninguém publicou para que ele serve
FINALIDADE_PELO_TIPO = {
    NECESSARIO: "Faz uma parte do site funcionar.", "funcionalidade": "Guarda uma preferência da visita.",
    DESEMPENHO: "Conta visitas.", PUBLICIDADE: "Serve para publicidade ou redes sociais.",
}


def descrever(c: dict, dados: dict) -> dict:
    """O que dizer de um cookie. "certa": a finalidade vem do fabricante e não precisa de confirmação."""
    sabido = descrever_cookie(c)
    if sabido.get("pelo_nome") and c["categoria"] in NOMES and c["categoria"] != sabido["categoria"]:
        sabido = {}  # a base contradiz a pista do nome
    if not sabido.get("categoria") and (servico := _servico_de(c["origem"], dados)):
        sabido["categoria"] = servico["categoria"]
    tipo = c["categoria"] if c["categoria"] in NOMES else sabido.get("categoria")
    if tipo and not sabido.get("finalidade"):
        sabido["finalidade"] = FINALIDADE_PELO_TIPO[tipo]
    return _com_o_que_vimos(sabido, dados, chave_do_cookie(c))


def _com_o_que_vimos(sabido: dict, dados: dict, chave: str) -> dict:
    """O formato visto na visita vale mais que a pista do nome e menos que a página do fabricante."""
    visto = dados.get("conteudos", {}).get(chave)
    return sabido | {"dados": visto} if visto and (sabido.get("pelo_nome") or not sabido.get("dados")) else sabido


def descrever_item(i: dict, dados: dict) -> dict:
    """O mesmo, para o que fica no armazenamento local."""
    sabido = descrever_nome(i["chave"])
    if not sabido:
        host = urlsplit(i["origem"] or "").hostname
        dono = next((s for s in vistos(dados) if host in s.hosts and s.para_que), None)
        if dono and not i["origem_propria"]:
            sabido = {"finalidade": f"Ajuda o recurso “{dono.chave}” ({dono.para_que[0].lower()}{dono.para_que[1:]})."}
    return _com_o_que_vimos(sabido, dados, f"armazenamento:{i['chave']}")


def _servico_de(origem: str | None, dados: dict) -> dict | None:
    """O serviço classificado que criou o cookie."""
    host = urlsplit(origem or "").hostname
    nomes = {s.chave for s in vistos(dados) if host in s.hosts}
    return next((s for s in dados.get("servicos_classificados", []) if s["nome"] in nomes and s["categoria"] in NOMES), None)


def _tabela(
    cookies: list[dict], p: Preenchimento, dados: dict, com_banner: bool = False, com_sugestao: bool = False
) -> str:
    colunas = ["Cookie", "Para que serve", "Que dados guarda ou envia", "Quem criou", "Por quanto tempo fica"]
    linhas = []
    for c in cookies:
        sabido, chave = descrever(c, dados), chave_do_cookie(c)
        linha = [
            c["nome"],
            p.resposta(f"{chave}.finalidade", sabido.get("finalidade", "") if sabido.get("certa")
                       else _sugerido(sabido.get("finalidade"), "finalidade")),
            p.resposta(f"{chave}.dados", _sugerido(sabido.get("dados"), "dados")),
            f"{_fornecedor(c)} ({'próprio' if c['dominio_proprio'] else 'de terceiro'})",
            descrever_validade(c),
        ]
        if com_sugestao:
            linha.append(NOMES[sabido["categoria"]] if sabido.get("categoria") else "[PREENCHER: categoria]")
        linhas.append(linha)
    if com_sugestao:
        colunas.append("Categoria sugerida")
    if com_banner:  # o próprio banner grava a escolha
        linhas.append([
            COOKIE_DO_BANNER, "Guarda a sua escolha sobre cookies.", "Os tipos que você aceitou ou recusou e a versão do aviso.",
            "Este site (próprio)", f"{_dias_da_escolha(p)} dias",
        ])
    if not linhas:
        return "<p>Nenhum encontrado na página inicial.</p>"
    return _montar_tabela(colunas, linhas)


def _montar_tabela(colunas: list[str], linhas: list[list[str | tuple[str, str]]]) -> str:
    """Uma célula é um texto ou um link: (texto, endereço)."""
    def celula(x: str | tuple[str, str]) -> str:
        return escape(x) if isinstance(x, str) else f'<a href="{escape(x[1])}">{escape(x[0])}</a>'

    cabecalho = "".join(f"<th>{c}</th>" for c in colunas)
    corpo = "".join("<tr>" + "".join(f"<td>{celula(x)}</td>" for x in linha) + "</tr>" for linha in linhas)
    return f'<div class="tabela"><table><thead><tr>{cabecalho}</tr></thead><tbody>{corpo}</tbody></table></div>'


def _fornecedor(c: dict) -> str:
    if c["origem_propria"]:
        return "Este site"
    return empresa_do_endereco(c["origem"] or f"https://{c['dominio']}/")


def _terceiros(dados: dict, p: Preenchimento, textos: dict) -> str:
    if not terceiros(dados):
        return "<p>A página inicial não envia dados a outros sites.</p>"
    linhas = [
        [_nome_e_empresa(e), _valor(e, "para_que"), _valor(e, "papel"), _valor(e, "prazo"), ("Ler", e["link"]) if e["link"] else ""]
        for e in sorted(empresas(dados, p), key=lambda e: e["nome"].lower())
    ]
    return (
        _paragrafos(textos["politica.compartilhamento"])
        + _montar_tabela(["Serviço", "Para quê", "Papel no uso dos dados", "Por quanto tempo guarda", "Política da empresa"], linhas)
        + "<p>Operador é quem usa os dados só para atender este órgão. Controlador é quem decide por conta própria o que fazer "
        "com eles.</p>"
    )


def _prazos(dados: dict, p: Preenchimento) -> str:
    """Prazo na empresa, que é diferente da validade do cookie no aparelho."""
    proprios = [
        f"<li><strong>{escape(x['servico'])}:</strong> {escape(p.resposta(f'prazo:{x["servico"]}', '[PREENCHER: por quanto tempo]'))}</li>"
        for x in prazos_do_proprio_site(dados)
    ]
    if not (proprios or terceiros(dados)):
        return ""
    return (
        "<p>Estes prazos são diferentes do tempo que o cookie fica no seu aparelho. Apagar o cookie não apaga os dados que a "
        "empresa já recebeu.</p>"
        + (f"<h3>Por quanto tempo este site guarda</h3><ul>{''.join(proprios)}</ul>" if proprios else "")
    )


def prazos_do_proprio_site(dados: dict) -> list[dict]:
    """Ferramenta instalada no próprio site, como o Matomo: o prazo é o que o órgão configurou."""
    nomes = {s["nome"] for s in catalogo()["servicos"]}
    cookies = [c for c in dados["cookies"] if c["situacao"] == Situacao.GRAVADO]
    return [x for x in buscar_prazos(cookies, terceiros(dados)) if x["servico"] not in nomes]


def _agrupar(cookies: list[dict]) -> dict[str | None, list[dict]]:
    grupos: dict[str | None, list[dict]] = {}
    for c in cookies:
        if c["situacao"] == Situacao.GRAVADO:
            grupos.setdefault(c["categoria"], []).append(c)
    return grupos
