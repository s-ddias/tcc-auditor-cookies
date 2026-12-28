import { agora, el, plural, recolhido } from "./base.js";

const GRAU = { corrigir: "Corrigir", analisar: "Analisar" };
const RESULTADO = { certo: "Certo", corrigir: "Corrigir", analisar: "Analisar", nao_se_aplica: "Não se aplica" };
const FOTO = {
  "1-antes": "A página ao abrir", "2-configurar": "Depois de clicar em configurar",
  "3-recusado": "Depois de recusar", "4-recarregado": "A página aberta de novo, depois de recusar",
  "5-mudar": "Depois de clicar para mudar a escolha",
};
// O que resolve cada ponto, na ordem em que aparece
const RESOLVE = {
  banner: ["O banner novo resolve", "Você revê os textos na etapa 4."],
  bloqueio: ["O código de bloqueio resolve", "Você vê funcionando na etapa 5."],
  politica: ["A política nova resolve", "Você revê o texto na etapa 4."],
  orgao: ["Só o órgão pode decidir", "A ferramenta não responde por ele."],
};

export function telaAchados(app, tela) {
  (app.relatorio ? relatorio : resumo)(app, tela);
}

function resumo(app, tela) {
  const { partes, pontos, cookies, quesitos } = app.visao;
  const contar = (grau) => pontos.filter((p) => p.grau === grau).length;
  const [corrigir, analisar] = [contar("corrigir"), contar("analisar")];
  const frases = [
    corrigir && `${plural(corrigir, "ponto", "pontos")} para corrigir`,
    analisar && `${plural(analisar, "ponto", "pontos")} para analisar`,
  ].filter(Boolean);
  const { robo } = app.trabalho.auditoria;
  const naoTestados = quesitos.filter((q) => q.nao_testado);
  const listaDeCookies = secaoDosCookies(cookies, app.trabalho.auditoria.local_storage.length);

  tela.replaceChildren(
    el("h1", {}, frases.length ? `Encontramos ${frases.join(" e ")}` : "Não encontramos nada para corrigir"),
    el("p", { classe: "abertura" },
      "Isto é o que acontece quando alguém abre a página inicial do site, antes de clicar em qualquer coisa.",
      robo?.cliques?.length ? " Também testamos os botões do banner, menos o “Aceitar”." : null),
    agora("leia os pontos. Na próxima etapa, você confere os dados do órgão e o que os cookies guardam."),
    el("section", { classe: "parte" }, el("h2", {}, "Resumo por parte do site"),
      el("div", { classe: "resumo" }, partes.map(cartaoDaParte))),
    el("p", { classe: "ir-aos-cookies" }, el("button", {
      type: "button", classe: "botao claro pequeno",
      aoClick() { const t = listaDeCookies.querySelector("h2"); t.tabIndex = -1; t.focus({ preventScroll: true }); listaDeCookies.scrollIntoView(); },
    }, cookies.length ? `Ver ${cookies.length === 1 ? "o cookie encontrado" : `os ${cookies.length} cookies encontrados`}` : "Ver a lista de cookies")),
    secao("Os pontos, pelo que resolve cada um",
      Object.entries(RESOLVE).map(([id, textos]) => grupoDePontos(id, textos, pontos.filter((p) => p.resolve === id), robo)),
      naoTestados.length ? recolhido(`Não deu para testar (${naoTestados.length})`,
        el("ul", {}, naoTestados.map((q) => el("li", {}, el("strong", {}, q.pergunta), ` ${q.visto}`)))) : null),
    listaDeCookies,
    el("section", { classe: "parte" },
      el("button", { type: "button", id: "abrir-relatorio", classe: "abrir-relatorio", aoClick: () => app.abrirRelatorio() },
        el("span", {}, el("strong", {}, "Relatório completo"), ` com os ${quesitos.length} quesitos da LGPD e do Guia da ANPD, as fotos e os trechos`),
        el("span", { classe: "abrir" }, "Abrir")),
      el("p", { classe: "nota" },
        "“Analisar” não quer dizer que está errado: alguém precisa olhar e decidir. A auditoria viu só a página inicial. " +
        "Outras páginas podem ter outros cookies.")));
}

function relatorio(app, tela) {
  const legenda = [["corrigir", "precisa mudar"], ["analisar", "alguém precisa olhar"], ["certo", "está de acordo"], ["nao_se_aplica", "não vale para este site"]];
  tela.replaceChildren(
    el("button", { type: "button", classe: "ligacao", aoClick: () => app.ir(1) }, "Voltar para o que encontramos"),
    el("h1", {}, "Relatório completo"),
    agora("consulte quando precisar. Não é preciso ler tudo para continuar."),
    el("ul", { classe: "legenda-dos-resultados" }, legenda.map(([r, texto]) => el("li", {}, marca(r, RESULTADO[r]), ` ${texto}`))),
    todosOsQuesitos(app.visao, app.trabalho.auditoria.robo),
    dadosDaPolitica(app.visao.dados_da_politica),
    naoAvalia(app.visao.nao_avalia));
}

const lista = (textos) => el("ul", {}, textos.map((t) => el("li", {}, t)));
const secao = (titulo, ...conteudo) => el("section", { classe: "parte" }, el("h2", {}, titulo), ...conteudo);
const ligar = (endereco) => el("a", { href: endereco, target: "_blank", rel: "noreferrer" }, endereco);

function cartaoDaParte(p) {
  const contas = [["corrigir", p.corrigir, "para corrigir"], ["analisar", p.analisar, "para analisar"],
    ["certo", p.certo, p.certo === 1 ? "certo" : "certos"], ["", p.nao_testados, "sem teste"]].filter(([, n]) => n);
  return el("div", { classe: "cartao-da-parte" },
    el("h3", {}, p.parte),
    el("p", { classe: "contas" }, p.nao_se_aplica ? marca("", "Não se aplica") : contas.map(([r, n, texto]) => marca(r, `${n} ${texto}`))),
    el("p", { classe: "dica" }, p.frase));
}

function grupoDePontos(id, [titulo, onde], pontos, robo) {
  if (!pontos.length) return null;
  return el("div", { classe: `grupo-de-pontos ${id}` },
    el("div", { classe: "grupo-topo" }, el("h3", {}, `${titulo} (${pontos.length})`), el("p", {}, onde)),
    pontos.map((p) => problema(p, robo)));
}

/** Uma linha que abre. Fechada, já diz o que é e o quanto pesa. */
function problema(p, robo) {
  return el("details", { classe: `problema ${p.grau}` },
    el("summary", {}, el("span", { classe: "selo" }, GRAU[p.grau]), el("span", { classe: "titulo-do-ponto" }, p.titulo)),
    el("div", { classe: "problema-dentro" },
      el("dl", {},
        el("dt", {}, "O que acontece"), el("dd", {}, p.acontece),
        el("dt", {}, "Por que importa"), el("dd", {}, p.importa),
        el("dt", {}, "O que será feito"), el("dd", {}, p.sera_feito)),
      p.sugestao ? el("p", { classe: "dica" }, "Conferir: a resposta veio do teste dos botões ou da leitura do site, que podem errar.") : null,
      p.fotos.map((nome) => foto(robo, nome)),
      recolhido("Detalhes técnicos", p.detalhes.map((d) => [
        el("p", {}, el("strong", {}, d.item), `: ${d.justificativa}`),
        d.evidencias.length ? lista(d.evidencias) : null,
        d.fontes.length ? el("p", { classe: "fonte" }, `Fontes: ${d.fontes.join("; ")}.`) : null,
      ]))));
}

function secaoDosCookies(cookies, outros) {
  const ficaram = cookies.filter((c) => !c.situacao).length;
  return secao(`Todos os cookies encontrados (${cookies.length})`,
    cookies.length
      ? el("p", {}, "São os que apareceram ao abrir a página inicial, sem clicar em nada. " +
        (ficaram < cookies.length ? `No fim da visita, ${ficaram} ${ficaram === 1 ? "continuava" : "continuavam"} no navegador. ` : "") +
        "O tipo e o “para que serve” são sugestões até você conferir na próxima etapa.")
      : el("p", {}, "Nenhum cookie apareceu ao abrir a página inicial."),
    cookies.length ? tabela(null, ["Cookie", "Para que serve", "Quem criou", "Tipo", "Quanto tempo fica"], cookies.map((c) => [
      [el("strong", {}, c.nome), el("span", { classe: "dominio" }, c.dominio), c.situacao ? el("p", { classe: "dica" }, c.situacao) : null],
      c.para_que, c.dono, c.tipo ? c.nome_do_tipo : marca("analisar", c.nome_do_tipo), c.validade]), null, "de-cookies") : null,
    outros ? el("p", { classe: "dica" }, `Além dos cookies, o site guarda ${plural(outros, "informação", "informações")} em outro espaço do navegador. Elas aparecem na próxima etapa.`) : null);
}

const marca = (classe, texto) => el("span", { classe: `marca-de-resultado ${classe}` }, texto);

/** A foto só é pedida quando a pessoa abre. Ela mora na memória da ferramenta, e não no trabalho guardado. */
function foto(robo, nome) {
  const caixa = recolhido(`Ver foto: ${FOTO[nome].toLowerCase()}`);
  caixa.addEventListener("toggle", () => {
    const dentro = caixa.lastChild;
    if (!caixa.open || dentro.hasChildNodes()) return;
    const imagem = el("img", { classe: "foto", src: `/fotos/${robo.fotos.codigo}/${nome}`, alt: `${FOTO[nome]}.` });
    imagem.addEventListener("error", () => dentro.replaceChildren(el("p", {},
      "Esta foto já foi apagada. As fotos só ficam enquanto a ferramenta está aberta. Para ver de novo, analise o site outra vez.")));
    dentro.append(imagem);
  });
  return caixa;
}

/** O que está escrito na política do site. O link abre a página já no trecho, nos navegadores que sabem fazer isso. */
function trechos(q) {
  if (!q.trechos.length) return null;
  return recolhido(q.trechos.length === 1 ? "Ver o trecho" : `Ver os ${q.trechos.length} trechos`, q.trechos.map(({ texto, onde }) => {
    const comeco = texto.split(" | ")[0].replace(/…$/, "").split(" ").slice(0, 8).join(" ");
    const endereco = `${onde.split("#")[0]}#:~:text=${encodeURIComponent(comeco).replaceAll("-", "%2D")}`;
    return el("blockquote", { classe: "trecho" }, el("p", {}, texto),
      el("a", { href: endereco, target: "_blank", rel: "noreferrer" }, "Abrir na página"));
  }));
}

function todosOsQuesitos({ quesitos, resumo_do_aviso: resumoDoAviso }, robo) {
  const grupos = [...new Set(quesitos.map((q) => q.grupo))];
  const foraDeUso = quesitos.filter((q) => q.resultado === "nao_se_aplica").length;
  const naoTestados = quesitos.filter((q) => q.nao_testado).length;
  return secao("Lista de quesitos",
    el("p", {}, `São ${quesitos.length} quesitos, tirados da LGPD e do Guia de Cookies da ANPD. Só entra o que dá para verificar de forma objetiva. ` +
      (foraDeUso ? `${foraDeUso} não ${foraDeUso === 1 ? "se aplica" : "se aplicam"} a este site. ` : "") +
      (naoTestados ? `${naoTestados} não ${naoTestados === 1 ? "pôde ser testado" : "puderam ser testados"}: alguém precisa olhar no site.` : "")),
    quesitos.some((q) => q.sugestao) ? el("p", { classe: "dica" },
      "“Conferir” quer dizer que a resposta veio do teste dos botões ou da leitura da política. Os dois podem errar: confira na foto, no trecho ou no site.") : null,
    ...grupos.map((grupo) => {
      const doGrupo = quesitos.filter((q) => q.grupo === grupo);
      return tabela(grupo, ["Quesito", "O que vimos neste site", "Resultado"], doGrupo.map((q) => [
          [el("strong", {}, q.pergunta), el("span", { classe: "codigo" }, ` ${q.codigo}`)],
          [q.visto, q.onde ? [" ", ligar(q.onde)] : null, trechos(q), q.evidencias.length ? recolhido("Ver detalhes", lista(q.evidencias)) : null,
            q.fotos.map((nome) => foto(robo, nome))],
          [marca(q.resultado, RESULTADO[q.resultado]), q.sugestao ? el("p", { classe: "dica" }, "Conferir") : null]]),
        doGrupo[0].id[0] === "B" ? resumoDoAviso : null);
    }));
}

const dadosDaPolitica = (dados) => secao("Dados que vão para a política nova",
  el("p", {}, "Não são certos nem errados: a visita achou, e a política nova aproveita. Você confere antes."),
  tabela(null, ["Dado", "O que achamos"], dados.map((d) => [
    el("strong", {}, d.titulo), [d.visto, d.onde ? [" ", ligar(d.onde)] : null]])));

const naoAvalia = (pontos) => secao("O que a ferramenta não avalia",
  el("p", {}, "Estes pontos dependem de julgamento. Quem responde é o encarregado de dados ou o jurídico."),
  el("ul", {}, pontos.map((p) => el("li", {}, el("strong", {}, `${p.titulo}. `), p.porque))));

/** No celular, cada linha vira um bloco, com o nome da coluna na frente. */
function tabela(titulo, colunas, linhas, resumo, classe = "") {
  return el("table", { classe: `quadro ${classe}` }, titulo ? el("caption", {}, titulo, resumo ? el("p", { classe: "dica" }, resumo) : null) : null,
    el("thead", {}, el("tr", {}, colunas.map((c) => el("th", { scope: "col" }, c)))),
    el("tbody", {}, linhas.map((linha) => el("tr", {}, linha.map((celula, i) => el("td", { "data-coluna": colunas[i] }, celula))))));
}
