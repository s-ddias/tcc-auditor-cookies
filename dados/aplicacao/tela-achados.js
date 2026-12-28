import { agora, el, plural, recolhido } from "./base.js";
import { criarCampos } from "./campos.js";

const GRAU = { corrigir: "Corrigir", analisar: "Analisar" };
const RESULTADO = { certo: "Certo", corrigir: "Corrigir", analisar: "Analisar", nao_se_aplica: "Não se aplica" };
const DADO_PESSOAL = { sim: "Sim", provavel: "Provável", depende: "Depende", pouco: "Pouco provável", sem_pista: "Não sabemos" };
const FOTO = {
  "1-antes": "A página ao abrir", "2-configurar": "Depois de clicar em configurar",
  "3-recusado": "Depois de recusar", "4-recarregado": "A página aberta de novo, depois de recusar",
  "5-mudar": "Depois de clicar para mudar a escolha",
};
// As perguntas sobre o órgão, que a ferramenta tenta responder lendo o próprio site
const DO_ORGAO = { orgao: "Órgão responsável", encarregado: "Encarregado de dados", direitos: "Atendimento ao cidadão", publicacao: "Políticas do site" };

export function telaAchados(app, tela) {
  const { problemas, certos, sem_resposta: semResposta } = app.visao.achados;
  const contar = (grau) => problemas.filter((p) => p.grau === grau).length;
  const [corrigir, analisar] = [contar("corrigir"), contar("analisar")];
  const partes = [
    corrigir && `${plural(corrigir, "ponto", "pontos")} para corrigir`,
    analisar && `${plural(analisar, "ponto", "pontos")} para analisar`,
  ].filter(Boolean);
  const secoes = [
    secao("Pontos de atenção", el("div", { classe: "problemas" }, problemas.map(problema)),
      certos.length ? recolhido(`O que já está certo (${certos.length})`, lista(certos)) : null,
      semResposta.length ? recolhido(`O que não deu para verificar (${semResposta.length})`, lista(semResposta)) : null,
      el("p", { classe: "nota" },
        "“Analisar” não quer dizer que está errado: alguém precisa olhar e decidir. A auditoria viu só a página inicial. " +
        "Outras páginas podem ter outros cookies.")),
    dadosDoOrgao(app),
    todosOsQuesitos(app.visao, app.trabalho.auditoria.robo),
    dadosDaPolitica(app.visao.dados_da_politica),
    naoAvalia(app.visao.nao_avalia),
    conteudos(app.visao.conteudos),
  ].filter(Boolean);

  tela.replaceChildren(
    el("h1", {}, partes.length ? `Encontramos ${partes.join(" e ")}` : "Não encontramos problemas"),
    el("p", { classe: "abertura" },
      "Isto é o que acontece quando alguém abre a página inicial do site, antes de clicar em qualquer coisa.",
      app.trabalho.auditoria.robo?.cliques?.length ? " Também testamos os botões do aviso de cookies, menos o “Aceitar”." : null),
    agora("leia os pontos e confira os dados do órgão. Se os dados estiverem certos, não mexa: é só continuar."),
    el("nav", { classe: "atalhos", "aria-label": "Nesta tela" }, secoes.map((s) => {
      const titulo = s.querySelector("h2");
      return el("button", { type: "button", classe: "botao claro pequeno", aoClick() { titulo.tabIndex = -1; titulo.focus({ preventScroll: true }); s.scrollIntoView(); } },
        titulo.textContent);
    })),
    ...secoes);
}

const lista = (textos) => el("ul", {}, textos.map((t) => el("li", {}, t)));
const secao = (titulo, ...conteudo) => el("section", { classe: "parte" }, el("h2", {}, titulo), ...conteudo);
const ligar = (endereco) => el("a", { href: endereco, target: "_blank", rel: "noreferrer" }, endereco);

function problema(p) {
  return el("article", { classe: `problema ${p.grau}` },
    el("p", { classe: "selo" }, GRAU[p.grau]),
    el("h3", {}, p.titulo),
    el("dl", {},
      el("dt", {}, "O que acontece"), el("dd", {}, p.acontece),
      el("dt", {}, "Por que importa"), el("dd", {}, p.importa),
      el("dt", {}, "O que será feito"), el("dd", {}, p.sera_feito)),
    recolhido("Detalhes técnicos", p.detalhes.map((d) => [
      el("p", {}, el("strong", {}, d.item), `: ${d.justificativa}`),
      d.evidencias.length ? lista(d.evidencias) : null,
      d.fontes.length ? el("p", { classe: "fonte" }, `Fontes: ${d.fontes.join("; ")}.`) : null,
    ])));
}

/** Um endereço que a ferramenta inventou, e não achou no site, precisa de um "sim" claro na próxima etapa. */
const temPalpite = ({ campos, aparece }) => [...campos.values()].some((campo) =>
  aparece(campo) && ["texto", "endereco"].includes(campo.c.tipo) && !campo.c.onde && campo.ler().trim() === campo.c.sugestao);

/** Já vem preenchido com o que o site publica. Seguir sem mexer confirma; o que ficar vazio vira pergunta. */
function dadosDoOrgao(app) {
  const perguntas = app.visao.pendencias.filter((p) => p.id in DO_ORGAO);
  if (!perguntas.length) return null;
  const blocos = perguntas.map((p) => {
    const conjunto = criarCampos(p, app.trabalho.respostas);
    let mexeu = false;
    const caixa = el("fieldset", { classe: "bloco-do-orgao" }, el("legend", {}, DO_ORGAO[p.id]), [...conjunto.campos.values()].map((c) => c.caixa));
    const avisar = () => {
      conjunto.mostrar();
      for (const campo of conjunto.campos.values()) campo.caixa.classList.toggle("vazio", !campo.ler().trim());
    };
    caixa.addEventListener("input", avisar);
    caixa.addEventListener("change", () => {
      mexeu = true;
      avisar();
      app.mudar((t) => conjunto.gravar(t, p.situacao === "respondida"));
    });
    avisar();
    return { p, conjunto, caixa, precisa: () => mexeu || p.situacao !== "respondida" };
  });
  app.antesDeIr = async (etapa) => {
    const seguir = blocos.filter((b) => b.precisa() && b.conjunto.completa() && !temPalpite(b.conjunto));
    if (etapa <= app.etapa || !seguir.length) return;
    await app.mudar((t) => {
      for (const { p, conjunto } of seguir) { conjunto.gravar(t, true); t.situacoes[p.id] = { situacao: "respondida" }; }
    });
  };
  return secao("Dados do órgão",
    el("p", {}, "Estes dados entram na política. Procuramos no próprio site e mostramos onde achamos. " +
      "Está certo? Não mexa. Está errado? Corrija aqui mesmo. O que não achamos vira pergunta na próxima etapa."),
    el("div", { classe: "blocos-do-orgao" }, blocos.map((b) => b.caixa)));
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
      "“Sugestão” quer dizer que a resposta veio do teste dos botões ou da leitura da política. Os dois podem errar: confira na foto, no trecho ou no site.") : null,
    ...grupos.map((grupo) => {
      const doGrupo = quesitos.filter((q) => q.grupo === grupo);
      return tabela(grupo, ["Quesito", "O que vimos neste site", "Resultado"], doGrupo.map((q) => [
          [el("strong", {}, q.pergunta), el("span", { classe: "codigo" }, ` ${q.codigo}`)],
          [q.visto, q.onde ? [" ", ligar(q.onde)] : null, trechos(q), q.evidencias.length ? recolhido("Ver detalhes", lista(q.evidencias)) : null,
            q.fotos.map((nome) => foto(robo, nome))],
          [marca(q.resultado, RESULTADO[q.resultado]), q.sugestao ? el("p", { classe: "dica" }, "Sugestão: confira") : null]]),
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

function conteudos(linhas) {
  if (!linhas.length) return null;
  const comDados = linhas.filter((c) => c.grau === "sim" || c.grau === "provavel").length;
  return secao("Que dados os cookies guardam",
    el("p", {}, comDados
      ? `Nem todo cookie guarda dado pessoal. Neste site, ${comDados} de ${linhas.length} provavelmente ${comDados === 1 ? "guarda" : "guardam"}.`
      : "Nem todo cookie guarda dado pessoal. Neste site, não achamos nenhum que pareça guardar."),
    el("p", { classe: "dica" }, "É uma estimativa pelo tipo do conteúdo, para o encarregado confirmar. Um código sem nome também pode ser dado " +
      "pessoal, se permitir reconhecer alguém (Guia de Cookies da ANPD, p. 8-9). Além do cookie, toda empresa chamada pelo site recebe " +
      "o endereço IP e dados do navegador."),
    tabela(null, ["Cookie ou informação", "O que guarda", "É dado pessoal?"], linhas.map((c) => [
      [el("strong", {}, c.nome), el("span", { classe: "codigo" }, ` ${c.dono}`)], c.guarda,
      [marca(`dado-${c.grau}`, DADO_PESSOAL[c.grau]), el("p", { classe: "dica" }, c.motivo)]])));
}

/** No celular, cada linha vira um bloco, com o nome da coluna na frente. */
function tabela(titulo, colunas, linhas, resumo) {
  return el("table", { classe: "quadro" }, titulo ? el("caption", {}, titulo, resumo ? el("p", { classe: "dica" }, resumo) : null) : null,
    el("thead", {}, el("tr", {}, colunas.map((c) => el("th", { scope: "col" }, c)))),
    el("tbody", {}, linhas.map((linha) => el("tr", {}, linha.map((celula, i) => el("td", { "data-coluna": colunas[i] }, celula))))));
}
