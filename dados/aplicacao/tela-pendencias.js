import { agora, el, plural, recado, recolhido } from "./base.js";
import { criarCampos, porExtenso } from "./campos.js";

const TIPOS = {
  preencher: ["Preencher", "Falta uma informação. Alguém da prefeitura sabe."],
  definir: ["Definir", "Falta uma decisão. A ferramenta não decide por você."],
  conferir: ["Conferir", "A ferramenta já respondeu. Confirme ou corrija."],
};
const SITUACAO = {
  respondida: ["✓", "respondida"], depois: ["…", "deixada para depois"], nova: ["", "sem resposta"],
};

export function telaPendencias(app, tela) {
  const lista = () => app.visao.pendencias;
  const faltam = () => lista().filter((p) => p.situacao !== "respondida");
  const proxima = (depoisDe = -1) => {
    const ordem = [...lista().slice(depoisDe + 1), ...lista().slice(0, depoisDe + 1)];
    return ordem.find((p) => p.situacao === "nova")?.id ?? null;
  };
  let aberta = proxima(); // null: a pessoa já passou por todas

  const titulo = el("h1", {});
  const placar = el("div", { classe: "placar" });
  const indice = el("nav", { classe: "indice", "aria-label": "Todas as perguntas" });
  const area = el("div", { classe: "pergunta-area" });

  function abrir(id) {
    aberta = id;
    desenhar();
    area.querySelector("h2")?.focus({ preventScroll: true });
    area.scrollIntoView({ block: "nearest" });
  }

  const orientacao = agora("");
  function desenhar() {
    const n = faltam().length;
    titulo.textContent = n ? n === 1 ? "Falta 1 pergunta" : `Faltam ${n} perguntas` : "Tudo respondido";
    const total = lista().length;
    placar.replaceChildren(
      el("div", { classe: "barra", "aria-hidden": "true" }, el("span", { style: `width:${(100 * (total - n)) / total}%` })),
      el("p", {}, `${total - n} de ${total} respondidas`));
    desenharIndice();
    const p = lista().find((x) => x.id === aberta);
    orientacao.lastChild.textContent = p
      ? "responda uma pergunta por vez. Se não souber, siga em frente: dá para voltar depois."
      : n ? "clique em “Continuar”, embaixo. Se já souber alguma resposta, abra a pergunta na lista."
        : "clique em “Continuar”, embaixo, para ver os textos prontos.";
    area.replaceChildren(p ? pergunta(p) : resumo());
  }

  function desenharIndice() {
    const grupos = Object.entries(TIPOS).map(([tipo, [nome, oQueE]]) => {
      const { total, faltam: abertas } = app.visao.contagem[tipo];
      if (!total) return null;
      return el("section", {},
        el("h2", {}, nome, " ", el("span", { classe: "conta" }, abertas ? `faltam ${abertas}` : "completo")),
        el("p", {}, oQueE),
        el("ul", {}, lista().filter((p) => p.tipo === tipo).map((p) => {
          const [sinal, falada] = SITUACAO[p.situacao];
          return el("li", {}, el("button", {
            type: "button", classe: p.situacao, "aria-current": p.id === aberta ? "true" : null, aoClick: () => abrir(p.id),
          }, el("span", { classe: "sinal", "aria-hidden": "true" }, sinal), el("span", {}, p.pergunta,
            el("span", { classe: "so-leitor" }, ` (${falada})`))));
        })));
    });
    const aberto = indice.querySelector("details")?.open ?? window.matchMedia("(min-width: 56rem)").matches;
    indice.replaceChildren(el("details", { open: aberto }, el("summary", {}, "Ver todas as perguntas"), ...grupos.filter(Boolean)));
  }

  function pergunta(p) {
    const formulario = el("form", { classe: `pergunta ${p.tipo}`, noValidate: true });
    // Os mesmos cartões para cada tipo de cookie: explica uma vez só e mostra as opções em linha.
    const comOpcoes = p.campos.filter((c) => c.tipo === "opcoes");
    const emLinha = comOpcoes.length > 1 && comOpcoes.every((c) => c.opcoes[0].valor === comOpcoes[0].opcoes[0].valor);
    const legenda = emLinha ? el("dl", { classe: "legenda" },
      comOpcoes[0].opcoes.map((o) => el("div", {}, el("dt", {}, o.rotulo), el("dd", {}, o.ajuda)))) : null;
    const conjunto = criarCampos(p, app.trabalho.respostas, (c) => emLinha && c.tipo === "opcoes");
    const { campos, aparece } = conjunto;
    const grupos = montarGrupos(p, campos, aparece);
    const mostrar = () => {
      conjunto.mostrar();
      grupos.forEach((g) => g.resumir());
    };
    formulario.addEventListener("input", mostrar);
    formulario.addEventListener("change", mostrar);
    mostrar();

    const registrar = async (situacao) => {
      const antes = new Set(lista().map((x) => x.id));
      const posicao = lista().findIndex((x) => x.id === p.id);
      const visao = await app.mudar((t) => {
        conjunto.gravar(t, situacao === "respondida");
        t.situacoes[p.id] = { situacao };
      });
      const nova = visao.pendencias.find((x) => x.id === p.id);
      if (situacao === "respondida" && nova && nova.situacao !== "respondida") {
        app.trabalho.situacoes[p.id].situacao = "nova";
        mostrarErros(campos, grupos, nova.erros);
        return;
      }
      const surgiram = visao.pendencias.filter((x) => !antes.has(x.id) || (x.situacao === "nova" && x.id !== p.id && mudouDeVez(x.id))).length;
      if (surgiram) recado(`Essa resposta abriu ${plural(surgiram, "pergunta nova", "perguntas novas")}.`);
      abrir(proxima(posicao));
    };
    const respondidasAntes = new Set(lista().filter((x) => x.situacao === "respondida").map((x) => x.id));
    const mudouDeVez = (id) => respondidasAntes.has(id);

    formulario.addEventListener("submit", (e) => { e.preventDefault(); registrar("respondida"); });
    const [tipo, oQueE] = TIPOS[p.tipo];
    formulario.append(
      el("p", { classe: "selo" }, tipo, el("span", {}, ` ${oQueE}`)),
      el("h2", { tabIndex: -1 }, p.pergunta),
      el("p", { classe: "explicacao" }, p.explicacao),
      p.tipo === "conferir" ? "" : el("p", { classe: "quem-sabe" }, el("strong", {}, "Quem costuma saber: "), `${p.quem_sabe}.`),
      ...(legenda ? [legenda] : []),
      ...(grupos.length ? [el("div", { classe: "itens" }, grupos.map((g) => g.caixa))] : [...campos.values()].map((c) => c.caixa)),
      el("div", { classe: "saidas" },
        el("button", { type: "submit", classe: "botao" }, p.tipo === "conferir" ? "Está certo, seguir" : "Responder e seguir"),
        el("button", { type: "button", classe: "botao texto", aoClick: () => registrar("depois") }, "Deixar para depois")),
      el("p", { classe: "fonte" }, `Fonte: ${p.fonte}.`),
      ...(p.detalhes.length ? [recolhido("Detalhes técnicos", el("ul", {}, p.detalhes.map((d) => el("li", {}, d))))] : []));
    return formulario;
  }

  function resumo() {
    const abertas = faltam();
    if (!abertas.length) {
      return el("section", { classe: "pergunta fim" }, el("h2", { tabIndex: -1 }, "Você respondeu tudo"),
        el("p", {}, "O banner e a política já estão com as suas respostas. Na próxima etapa, você revê os textos."));
    }
    const texto = textoDasPerguntas(app, abertas);
    return el("section", { classe: "pergunta fim" },
      el("h2", { tabIndex: -1 }, "Você passou por todas as perguntas"),
      el("p", {}, `${plural(abertas.length, "ainda está em aberto", "ainda estão em aberto")}. Você pode continuar mesmo assim: ` +
        "o pacote sai marcado como incompleto, com a lista do que falta."),
      el("ul", { classe: "abertas" }, abertas.map((p) => el("li", {},
        el("button", { type: "button", classe: "ligacao", aoClick: () => abrir(p.id) }, p.pergunta),
        el("span", {}, ` Quem costuma saber: ${p.quem_sabe}.`)))),
      el("button", {
        type: "button", classe: "botao claro",
        async aoClick() {
          try { await navigator.clipboard.writeText(texto); recado("Perguntas copiadas. Cole em um e-mail ou mensagem."); }
          catch { recado("O navegador não deixou copiar. Selecione o texto das perguntas com o mouse."); }
        },
      }, "Copiar as perguntas"));
  }

  tela.replaceChildren(
    titulo,
    el("p", { classe: "abertura" }, "Já procuramos as respostas no próprio site e nas páginas das empresas. Confira o que achamos e complete o que falta."),
    orientacao,
    placar,
    el("div", { classe: "duas-colunas perguntas" }, area, indice));
  desenhar();
}

function textoDasPerguntas(app, pendencias) {
  return [
    `Perguntas sobre os cookies do site ${app.visao.site}:`, "",
    ...pendencias.flatMap((p, i) => [
      `${i + 1}. ${p.pergunta}`, `   ${p.explicacao}`,
      `   Precisamos de: ${p.campos.filter((c) => !c.so_se && !c.sugestao).map((c) => (c.grupo ? `${c.grupo}, ${c.rotulo.toLowerCase()}` : c.rotulo)).join("; ")}.`, ""]),
  ].join("\n");
}

/** Cada cookie ou empresa em uma linha, com o que já sabemos. Os campos só abrem em "Corrigir" ou quando falta algo. */
function montarGrupos(p, campos, aparece) {
  const nomes = [...new Set(p.campos.map((c) => c.grupo))];
  if (!nomes.some(Boolean)) return [];
  const grupos = nomes.map((nome) => {
    const seus = [...campos.values()].filter(({ c }) => c.grupo === nome);
    const resumo = el("div", { classe: "item-resumo" });
    const corpo = el("div", { classe: "item-campos" }, seus.map((campo) => campo.caixa));
    const falta = () => seus.some((campo) => aparece(campo) && campo.c.tipo !== "marcar" && !campo.ler().trim());
    const botao = el("button", { type: "button", classe: "ligacao", "aria-label": `Corrigir: ${nome}`, aoClick: () => mudar(corpo.hidden) }, "Corrigir");
    const mudar = (aberto) => {
      corpo.hidden = !aberto;
      botao.textContent = aberto ? "Fechar" : "Corrigir";
      botao.setAttribute("aria-expanded", String(aberto));
      if (aberto && document.activeElement === botao) seus[0].focar();
    };
    const resumir = () => resumo.replaceChildren(el("dl", {}, seus.filter(aparece).map(({ c, ler }) =>
      el("div", {}, el("dt", {}, c.rotulo), el("dd", {}, porExtenso(c, ler().trim()) || "falta responder")))),
    ...seus.filter((campo) => aparece(campo) && campo.c.dica && campo.ler() === campo.c.sugestao && campo.c.sugestao)
      .map(({ c }) => el("p", { classe: "dica" }, c.dica)));
    const precisa = falta();
    mudar(precisa);
    return {
      precisa, resumir, abrir: () => mudar(true), tem: (id) => seus.some(({ c }) => c.id === id),
      caixa: el("section", { classe: precisa ? "item falta" : "item" }, el("div", { classe: "item-topo" }, el("h3", {}, nome), botao), resumo, corpo),
    };
  });
  // O que falta vem primeiro.
  return grupos.sort((a, b) => b.precisa - a.precisa);
}

function mostrarErros(campos, grupos, erros) {
  for (const [id, campo] of campos) campo.mostrarErro(erros[id]);
  grupos.filter((g) => Object.keys(erros).some((id) => g.tem(id))).forEach((g) => g.abrir());
  campos.get(Object.keys(erros)[0])?.focar();
}
