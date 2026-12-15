"""Gera rascunhos de banner e de política de cookies para um site.

São modelos fixos (sem IA), no formato do exemplo "Alpha" do Guia da ANPD:
aceitar e rejeitar no primeiro nível, categorias no segundo, e não necessários
desligados por padrão. O que a coleta não mostra fica marcado como [PREENCHER];
o que a ferramenta sugere e uma pessoa precisa confirmar, como [CONFERIR].
"""

import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .fornecedores import buscar_cookie, buscar_dominio, buscar_prazos
from .normalizador import Situacao
from .regras import AMBIGUO, DESEMPENHO, NECESSARIO, PUBLICIDADE
from .relatorio import descrever_validade

AVISO = (
    "Rascunho gerado automaticamente. Não é parecer jurídico. "
    "Antes de publicar, o encarregado ou o jurídico precisa revisar e completar."
)

# categoria: (nome, para que serve)
OPCIONAIS = {
    "funcionalidade": ("Funcionalidade", "Lembram suas preferências, como idioma ou tamanho da letra."),
    DESEMPENHO: ("Desempenho", "Medem quantas pessoas visitam o site e quais páginas usam."),
    PUBLICIDADE: ("Publicidade", "Permitem que empresas mostrem anúncios ou formem perfis de interesse."),
}
# O que muda para quem recusa
SEM_OPCIONAIS = {
    "funcionalidade": "O site pode não lembrar as suas preferências. [CONFERIR: quais]",
    DESEMPENHO: "Nada muda no uso do site. Só não contamos a sua visita. [CONFERIR]",
    PUBLICIDADE: "Conteúdos de outras empresas, como vídeos, podem não aparecer. [CONFERIR: quais]",
}
BASE_LEGAL = "Base legal: [PREENCHER: definida pelo controlador]."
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

COOKIE_DO_BANNER = "consentimento_cookies"
VALIDADE_DA_ESCOLHA = 180  # dias; proposta, o Guia não fixa prazo


class RascunhoIndisponivel(Exception):
    """A coleta não permite montar um rascunho confiável."""


def gravar_rascunhos(dados: dict, pasta: Path) -> list[Path]:
    """Grava a política e, se houver o que consentir, o banner."""
    coleta = dados["coleta"]
    if coleta["paginas_com_falha"] or coleta["pagina_incompleta"]:
        raise RascunhoIndisponivel("A página não carregou por inteiro. Repita a coleta antes do rascunho.")
    if not coleta["usou_base_de_cookies"]:
        raise RascunhoIndisponivel("A coleta foi feita sem a base de cookies. Repita com --cookie-db.")

    com_banner = bool(_categorias_opcionais(dados))
    arquivos = {"politica-rascunho.html": gerar_politica(dados, com_banner)}
    if com_banner:
        arquivos["banner-rascunho.html"] = gerar_banner(dados)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, texto in arquivos.items():
        (pasta / nome).write_text(texto, encoding="utf-8")
    return [pasta / nome for nome in arquivos]


# Banner


def gerar_banner(dados: dict) -> str:
    categorias = _categorias_opcionais(dados)
    opcoes = "".join(
        f"""
      <label class="bc-opcao"><input type="checkbox" name="{chave}" data-nome="{OPCIONAIS[chave][0]}">
        <span><strong>{OPCIONAIS[chave][0]}.</strong> {OPCIONAIS[chave][1]}</span></label>"""
        for chave in categorias
    )
    modelo = _MODELO_BANNER
    for marca, valor in {
        "@@AVISO@@": AVISO,
        "@@OPCOES@@": opcoes,
        "@@NECESSARIOS@@": TEXTO_NECESSARIOS,
        "@@COOKIE@@": COOKIE_DO_BANNER,
        "@@DIAS@@": str(VALIDADE_DA_ESCOLHA),
    }.items():
        modelo = modelo.replace(marca, valor)
    return modelo


def _categorias_opcionais(dados: dict) -> list[str]:
    grupos = _agrupar(dados["cookies"])
    conclusoes = {i["id"]: i for i in dados["itens"]}
    presentes = {c for c in OPCIONAIS if c in grupos}
    # Há rastreador que não grava cookie: também depende da escolha.
    if conclusoes["A2"]["evidencias"]:
        presentes.add(PUBLICIDADE)
    if conclusoes["A3"]["evidencias"] or conclusoes["A4"]["evidencias"]:
        presentes.add(DESEMPENHO)
    return [c for c in OPCIONAIS if c in presentes]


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
.bc-caixa { position: fixed; left: 0; right: 0; bottom: 0; z-index: 9999; max-height: 90vh; overflow-y: auto;
  background: #fff; color: #1f2933; border-top: 3px solid #0b5c8a; box-shadow: 0 -4px 16px rgba(0,0,0,.2);
  padding: 1rem; font: 16px/1.5 system-ui, sans-serif; }
.bc-caixa[hidden], .bc-caixa [hidden] { display: none; }
.bc-dentro { max-width: 60rem; margin: 0 auto; }
.bc-caixa p { margin: 0 0 .75rem; }
.bc-caixa a { color: #0b5c8a; }
.bc-botoes { display: flex; flex-wrap: wrap; gap: .5rem; }
.bc-botao { flex: 1 1 12rem; min-height: 44px; padding: .5rem 1rem; border: 2px solid #0b5c8a; border-radius: 4px;
  background: #0b5c8a; color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
.bc-botao-claro { background: #fff; color: #0b5c8a; }
.bc-opcao { display: flex; gap: .6rem; align-items: flex-start; margin: 0 0 .6rem; }
.bc-opcao input { width: 1.2rem; height: 1.2rem; margin-top: .15rem; flex: none; }
.bc-caixa :focus-visible, .bc-reabrir:focus-visible { outline: 3px solid #f0a500; outline-offset: 2px; }
.bc-reabrir { position: fixed; left: 1rem; bottom: 1rem; z-index: 9998; min-height: 44px; padding: .4rem .9rem;
  border: 1px solid #0b5c8a; border-radius: 4px; background: #fff; color: #0b5c8a; font: inherit; cursor: pointer; }
.bc-reabrir[hidden] { display: none; }
</style>
<div id="banner-cookies" class="bc-caixa" role="region" aria-label="Aviso de cookies">
  <div class="bc-dentro">
    <p><strong>Você escolhe os cookies deste site.</strong> Usamos cookies necessários para o site funcionar.
      Com a sua permissão, usamos também os opcionais. Rejeitar não impede o uso dos serviços.
      <a href="[PREENCHER: endereço da política]">Política de cookies e seus direitos</a></p>
    <div id="bc-categorias" hidden>
      <label class="bc-opcao"><input type="checkbox" checked disabled>
        <span><strong>Necessários.</strong> @@NECESSARIOS@@</span></label>@@OPCOES@@
      <p><button type="button" id="bc-salvar" class="bc-botao bc-botao-claro">Salvar escolhas</button></p>
    </div>
    <div class="bc-botoes">
      <button type="button" id="bc-aceitar" class="bc-botao">Aceitar opcionais</button>
      <button type="button" id="bc-rejeitar" class="bc-botao">Rejeitar opcionais</button>
      <button type="button" id="bc-configurar" class="bc-botao bc-botao-claro" aria-expanded="false"
        aria-controls="bc-categorias">Configurar</button>
    </div>
  </div>
</div>
<button type="button" id="bc-reabrir" class="bc-reabrir" hidden>Preferências de cookies</button>
<script>
(() => {
  const NOME = "@@COOKIE@@";
  const DIAS = @@DIAS@@; // [PREENCHER: por quanto tempo guardar a escolha]
  const pegar = (id) => document.getElementById(id);
  const banner = pegar("banner-cookies");
  const categorias = pegar("bc-categorias");
  const opcoes = [...categorias.querySelectorAll("input[name]")];

  function ler() {
    const par = document.cookie.split("; ").find((c) => c.startsWith(NOME + "="));
    try { return par ? JSON.parse(decodeURIComponent(par.slice(NOME.length + 1))) : null; }
    catch { return null; }
  }
  function configurar(abrir) {
    categorias.hidden = !abrir;
    pegar("bc-configurar").setAttribute("aria-expanded", String(abrir));
  }
  function aplicar(escolha) {
    opcoes.forEach((o) => { o.checked = escolha[o.name] === true; });
    banner.hidden = true;
    pegar("bc-reabrir").hidden = false;
    document.querySelectorAll("[data-cookies-situacao]").forEach((e) => {
      e.textContent = "Você permitiu? " + opcoes.map((o) =>
        o.dataset.nome + (o.checked ? ": sim" : ": não")).join("; ") + ".";
    });
    document.dispatchEvent(new CustomEvent("consentimento-cookies", { detail: escolha }));
  }
  function guardar(permitida) {
    const anterior = ler();
    const escolha = Object.fromEntries(opcoes.map((o) => [o.name, permitida(o)]));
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

  const guardada = ler();
  if (guardada) aplicar(guardada);
})();
</script>
<!-- FIM DO BANNER -->
</body>
</html>
"""


# Política


def gerar_politica(dados: dict, com_banner: bool = True) -> str:
    grupos = _agrupar(dados["cookies"])
    site = escape(urlsplit(dados["site"]["url_final"]).hostname or "")
    pendentes = [*grupos.get(AMBIGUO, []), *grupos.get(None, [])]
    secoes = [
        ("responsavel", "Quem é responsável", _responsavel(site)),
        ("o-que-sao", "O que são cookies",
         "<p>São pequenos arquivos que o site guarda no seu aparelho. Alguns fazem o site funcionar. "
         "Outros guardam preferências, medem visitas ou servem para publicidade.</p>"
         "<p>O cookie é <strong>próprio</strong> quando fica no endereço deste site, mesmo que outra "
         "empresa o tenha criado, e <strong>de terceiro</strong> quando fica no endereço de outra empresa.</p>"),
        ("cookies", "Cookies que usamos", _cookies_usados(dados, grupos, pendentes, com_banner)),
        ("outras-tecnologias", "Outras tecnologias", _outras_tecnologias(dados)),
        ("compartilhamento", "Com quem os dados são compartilhados", _terceiros(dados) + _prazos(dados)),
        ("exterior", "Envio de dados para fora do Brasil", _exterior()),
        ("escolhas", "Como escolher ou mudar de ideia", _escolhas(dados, bool(pendentes), com_banner)),
        ("navegador", "Como apagar ou bloquear pelo navegador", _navegador()),
        ("direitos", "Seus direitos",
         "<p>Você pode, de graça, pedir acesso aos seus dados, corrigi-los, pedir a eliminação, se opor ao uso e "
         "retirar a sua permissão, entre outros direitos da Lei Geral de Proteção de Dados (Lei nº 13.709/2018, "
         "art. 18). Veja todos na nossa Política de Privacidade: [PREENCHER: endereço].</p>"
         "<p>Para fazer um pedido: [PREENCHER: canal de atendimento]. Você também pode reclamar à "
         "Agência Nacional de Proteção de Dados (ANPD).</p>"),
        ("mudancas", "Mudanças nesta política",
         "<p>Quando esta política mudar, a data no início da página será atualizada e avisaremos "
         "[PREENCHER: como, por exemplo, por um aviso no site]. "
         + ("Se um cookie opcional passar a ter outra finalidade, pediremos a sua permissão de novo.</p>"
            if com_banner else "</p>")),
    ]
    sumario = "".join(f'<li><a href="#{id_}">{titulo}</a></li>' for id_, titulo, _ in secoes)
    partes = [
        _antes_de_publicar(com_banner),
        "<h1>Política de cookies</h1>",
        "<p>Última atualização: [PREENCHER: data].</p>",
        _resumo(dados, pendentes, com_banner),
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


def _resumo(dados: dict, pendentes: list[dict], com_banner: bool) -> str:
    frases = ["Usamos cookies necessários para o site funcionar."]
    if com_banner:
        nomes = " e ".join(", ".join(OPCIONAIS[c][0].lower() for c in _categorias_opcionais(dados)).rsplit(", ", 1))
        frases += [
            f"Com a sua permissão, usamos também cookies de {nomes}.",
            "Você pode recusar os opcionais e continuar usando os serviços.",
            "Você pode mudar de ideia quando quiser.",
        ]
    elif not pendentes:
        frases.append("Não usamos cookies opcionais.")
    if next(i["evidencias"] for i in dados["itens"] if i["id"] == "A7"):
        frases.append("Algumas empresas recebem dados da sua visita.")
    return '<div class="resumo"><h2>Em resumo</h2><ul>' + "".join(f"<li>{f}</li>" for f in frases) + "</ul></div>"


def _responsavel(site: str) -> str:
    return (
        f"<p>O site {site} é mantido por [PREENCHER: nome do órgão, endereço e CNPJ], que decide como os "
        "dados pessoais são usados (controlador). Contato do órgão: [PREENCHER: telefone, e-mail ou página].</p>"
        "<p>Encarregado pelos dados pessoais: [PREENCHER: nome completo; se for empresa, também o nome da pessoa "
        "responsável]. Contato do encarregado: [PREENCHER: e-mail ou outro canal].</p>"
    )


def _cookies_usados(dados: dict, grupos: dict, pendentes: list[dict], com_banner: bool) -> str:
    partes = [
        "<h3>Necessários</h3>",
        f"<p>{TEXTO_NECESSARIOS} {BASE_LEGAL}</p>",
        _tabela(list(grupos.get(NECESSARIO, [])), com_banner),
    ]
    for chave in _categorias_opcionais(dados):
        nome, texto = OPCIONAIS[chave]
        partes += [
            f"<h3>{nome}</h3>",
            f"<p>{texto} Só são usados com a sua permissão. {BASE_LEGAL}</p>",
            f"<p><strong>Se você recusar:</strong> {SEM_OPCIONAIS[chave]}</p>",
            _tabela(grupos[chave]) if chave in grupos
            else "<p>Não gravam cookies, mas enviam dados da visita a terceiros.</p>",
        ]
    if pendentes:
        partes += [
            '<div class="aviso"><h3>[PREENCHER: classificar antes de publicar]</h3>',
            "<p>Estes cookies ainda não têm categoria. Mova cada um para a categoria certa e apague este quadro. "
            "A sugestão vem da descrição do fabricante e precisa de confirmação.</p>",
            _tabela(pendentes, com_sugestao=True),
            "</div>",
        ]
    return "\n".join(partes)


def _outras_tecnologias(dados: dict) -> str:
    """localStorage e rastreadores que não deixaram cookie na coleta."""
    partes = []
    if dados["local_storage"]:
        linhas = [
            [i["chave"], "[PREENCHER: finalidade]", "[PREENCHER: dados]", _quem_gravou(i)]
            for i in dados["local_storage"]
        ]
        partes += [
            "<h3>Armazenamento local</h3>",
            "<p>É um espaço do navegador parecido com o dos cookies, mas sem prazo para expirar. "
            "Os dados ficam até o site ou você apagar.</p>",
            _montar_tabela(["Item", "Para que serve", "Que dados guarda", "Quem gravou"], linhas),
        ]
    hosts = _rastreadores_sem_cookie(dados)
    if hosts:
        grupos = _por_empresa(hosts)
        partes += [
            "<h3>Rastreadores sem cookie</h3>",
            "<p>Estes endereços recebem dados da visita, mas não gravaram cookies quando abrimos a página. "
            "<strong>Apagar ou bloquear cookies no navegador não impede esse envio.</strong></p>",
            _montar_tabela(
                ["Empresa ou órgão", "Para quê", "Endereços"],
                [[empresa, servico, ", ".join(h)] for (empresa, servico), h in sorted(grupos.items())],
            ),
        ]
    return "\n".join(partes) or "<p>Não encontramos outras formas de rastreamento na página inicial.</p>"


def _rastreadores_sem_cookie(dados: dict) -> list[str]:
    com_cookie = set()
    for c in dados["cookies"]:
        if c["situacao"] == Situacao.GRAVADO:
            com_cookie |= {urlsplit(c["origem"] or "").hostname, c["dominio"].lstrip(".")}
    hosts = {urlsplit(r["url"]).hostname for r in dados["rastreadores"]}
    return sorted(h for h in hosts if h and h not in com_cookie)


def _quem_gravou(item: dict) -> str:
    if item["origem_propria"]:
        return "Este site"
    host = urlsplit(item["origem"] or "").hostname
    if not host:
        return "[PREENCHER: origem não identificada]"
    return (buscar_dominio(host) or {}).get("empresa") or host


def _exterior() -> str:
    campos = ["País de destino", "Quem recebe", "Finalidade", "Forma e duração", "Garantias e medidas de segurança"]
    return (
        "<p>[PREENCHER: há transferência internacional de dados? Se não houver, diga isso e apague a lista]</p><ul>"
        + "".join(f"<li>{c}: [PREENCHER]</li>" for c in campos) + "</ul>"
    )


def _escolhas(dados: dict, ha_pendentes: bool, com_banner: bool) -> str:
    if com_banner:
        return (
            "<p>Você pode aceitar, recusar ou escolher por categoria, e mudar a qualquer momento. "
            "Recusar os opcionais não impede o uso dos serviços.</p>"
            '<p class="botoes"><button type="button" data-cookies="rejeitar">Rejeitar opcionais</button> '
            '<button type="button" data-cookies="configurar">Mudar minhas escolhas</button></p>'
            '<p role="status" data-cookies-situacao>Você ainda não fez uma escolha.</p>'
        )
    if ha_pendentes:
        return "<p>[PREENCHER: se algum cookie do quadro acima não for necessário, o site precisa de banner]</p>"
    return "<p>Este site usa só cookies necessários, por isso não pede consentimento.</p>"


def _navegador() -> str:
    links = "".join(f'<li><a href="{url}">{nome}</a></li>' for nome, url in NAVEGADORES.items())
    return (
        "<p>Você também pode apagar os cookies já gravados e bloquear novos, inclusive os de terceiros, nas "
        f"configurações do navegador. Veja como:</p><ul>{links}</ul>"
        "<p>Bloquear os necessários pode fazer partes do site pararem de funcionar.</p>"
    )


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


def _tabela(cookies: list[dict], com_banner: bool = False, com_sugestao: bool = False) -> str:
    colunas = ["Cookie", "Para que serve", "Que dados guarda ou envia", "Quem criou", "Por quanto tempo fica"]
    linhas = []
    for c in cookies:
        entrada = buscar_cookie(c) or {}
        linha = [
            c["nome"],
            entrada.get("finalidade") or "[PREENCHER: finalidade]",
            f"{entrada['dados']} [CONFERIR]" if entrada.get("dados") else "[PREENCHER: dados]",
            f"{_fornecedor(c)} ({'próprio' if c['dominio_proprio'] else 'de terceiro'})",
            descrever_validade(c),
        ]
        if com_sugestao:
            linha.append(NOMES[entrada["sugestao"]] if entrada.get("sugestao") else "[PREENCHER: categoria]")
        linhas.append(linha)
    if com_sugestao:
        colunas.append("Categoria sugerida")
    if com_banner:  # o próprio banner grava a escolha
        linhas.append([
            COOKIE_DO_BANNER, "Guarda a sua escolha sobre cookies.", "As categorias que você aceitou ou recusou.",
            "Este site (próprio)", f"{VALIDADE_DA_ESCOLHA} dias",
        ])
    if not linhas:
        return "<p>Nenhum encontrado na página inicial.</p>"
    return _montar_tabela(colunas, linhas)


def _montar_tabela(colunas: list[str], linhas: list[list[str]]) -> str:
    cabecalho = "".join(f"<th>{c}</th>" for c in colunas)
    corpo = "".join("<tr>" + "".join(f"<td>{escape(x)}</td>" for x in linha) + "</tr>" for linha in linhas)
    return f'<div class="tabela"><table><thead><tr>{cabecalho}</tr></thead><tbody>{corpo}</tbody></table></div>'


def _fornecedor(c: dict) -> str:
    if c["origem_propria"]:
        return "Este site"
    host = urlsplit(c["origem"] or "").hostname or c["dominio"]
    entrada = buscar_dominio(host)
    return entrada["empresa"] if entrada else host


def _terceiros(dados: dict) -> str:
    terceiros = next(i["evidencias"] for i in dados["itens"] if i["id"] == "A7")
    if not terceiros:
        return "<p>A página inicial não envia dados a outros sites.</p>"
    grupos = _por_empresa(terceiros)
    linhas = [
        [empresa, servico, ", ".join(hosts), "[PREENCHER: operador ou controlador]"]
        for (empresa, servico), hosts in sorted(grupos.items())
    ]
    return (
        "<p>Ao abrir a página inicial, seu navegador se conecta a estes terceiros, que recebem ao menos o seu "
        "endereço IP.</p>"
        + _montar_tabela(["Empresa ou órgão", "Para quê", "Endereços", "Papel no uso dos dados"], linhas)
    )


def _prazos(dados: dict) -> str:
    """Prazo na empresa, que é diferente da validade do cookie no aparelho."""
    cookies = [c for c in dados["cookies"] if c["situacao"] == Situacao.GRAVADO]
    terceiros = next(i["evidencias"] for i in dados["itens"] if i["id"] == "A7")
    prazos = buscar_prazos(cookies, terceiros)
    if not (prazos or terceiros):
        return ""
    itens = [
        f"<li><strong>{p['servico']}:</strong> {escape(p['prazo'])}"
        + (f' <a href="{escape(p["link"])}">Veja a explicação da empresa</a>.' if p["link"] else "")
        + "</li>"
        for p in prazos
    ]
    itens.append("<li><strong>Outras empresas:</strong> [PREENCHER: prazo do contrato ou da política de cada uma]</li>")
    return (
        "<h3>Por quanto tempo as empresas guardam os dados</h3>"
        "<p>Este prazo é diferente do tempo que o cookie fica no seu aparelho. "
        "Apagar o cookie não apaga os dados que a empresa já recebeu.</p>"
        f"<ul>{''.join(itens)}</ul>"
    )


def _por_empresa(hosts: list[str]) -> dict[tuple[str, str], list[str]]:
    grupos: dict[tuple[str, str], list[str]] = {}
    for host in hosts:
        entrada = buscar_dominio(host) or {}
        chave = (
            entrada.get("empresa") or "[PREENCHER: empresa ou órgão]",
            entrada.get("servico") or "[PREENCHER: para quê]",
        )
        grupos.setdefault(chave, []).append(host)
    return grupos


def _agrupar(cookies: list[dict]) -> dict[str | None, list[dict]]:
    grupos: dict[str | None, list[dict]] = {}
    for c in cookies:
        if c["situacao"] == Situacao.GRAVADO:
            grupos.setdefault(c["categoria"], []).append(c)
    return grupos
