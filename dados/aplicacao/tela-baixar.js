import { agora, baixar, el, pedir, pedirJson, plural, recado, recolhido } from "./base.js";

const ARQUIVOS = [
  [/^0-/, "O que falta", "A lista do que ainda precisa de resposta."],
  [/^1-/, "Instruções para a TI", "Passo a passo, com as linhas que mudam, em antes e depois."],
  [/^2-/, "Código do bloqueio", "Segura os recursos opcionais até a pessoa escolher. É para a TI copiar."],
  [/^3-/, "Código do banner", "O banner com os botões. É para a TI copiar."],
  [/^4-/, "Política de cookies", "A página que explica tudo ao cidadão."],
];

export function telaBaixar(app, tela) {
  const faltam = app.visao.pendencias.filter((p) => p.situacao !== "respondida");
  const avisos = Object.values(app.visao.avisos_de_texto);
  const lista = el("ul", { classe: "arquivos" });
  const completo = !faltam.length;

  async function baixarTudo() {
    const resposta = await pedir("/api/pacote", app.trabalho);
    const nome = decodeURIComponent(/filename\*=UTF-8''(.+)$/.exec(resposta.headers.get("Content-Disposition"))[1]);
    baixar(await resposta.blob(), nome);
    recado(`Pacote baixado: ${nome}. Ele está na pasta de downloads.`);
  }

  tela.replaceChildren(...[
    el("h1", {}, completo ? "Está pronto para baixar" : "Você já pode baixar, mas ainda está incompleto"),
    el("p", { classe: "abertura" }, completo
      ? "O pacote tem tudo o que a TI precisa para instalar e o que o jurídico precisa para revisar."
      : `${plural(faltam.length, "resposta ainda falta", "respostas ainda faltam")}. O pacote serve para testar, ` +
        "mas não para publicar. Ele sai marcado como incompleto."),
    agora(completo
      ? "baixe o pacote, envie ao encarregado ou ao jurídico para revisão e depois à TI."
      : "baixe para ver como fica ou volte e responda o que falta."),
    el("section", { classe: `pacote ${completo ? "completo" : "incompleto"}` },
      el("p", { classe: "selo" }, completo ? "Completo" : "Incompleto"),
      el("button", { type: "button", id: "baixar-tudo", classe: "botao grande", aoClick: baixarTudo }, "Baixar o pacote"),
      el("p", {}, "Um arquivo .zip com os itens abaixo. Para abrir no Windows, clique duas vezes nele."),
      lista),
    faltam.length ? el("section", { classe: "o-que-falta" },
      el("h2", {}, `O que falta (${faltam.length})`),
      el("ul", {}, faltam.map((p) => el("li", {}, p.pergunta))),
      el("button", { type: "button", classe: "botao claro", aoClick: () => app.ir(2) }, "Voltar às perguntas")) : null,
    avisos.length ? el("section", { classe: "o-que-falta" }, el("h2", {}, "Um texto seu precisa de correção"),
      el("ul", {}, avisos.map((a) => el("li", {}, a))),
      el("button", { type: "button", classe: "botao claro", aoClick: () => app.ir(3) }, "Voltar aos textos")) : null,
    el("section", {},
      el("h2", {}, "E depois?"),
      el("ol", { classe: "depois" },
        el("li", {}, "O encarregado ou o jurídico revisa a política. Esta ferramenta não dá parecer."),
        el("li", {}, "A TI instala em uma cópia de teste do site e segue o teste da folha de instruções."),
        el("li", {}, "O site e a política vão ao ar juntos. Antes do bloqueio funcionar, a política diria algo falso."),
        el("li", {}, "Uma nova auditoria confirma se o site faz o que a política promete."))),
  ].filter(Boolean));

  pedirJson("/api/arquivos", app.trabalho).then(({ arquivos }) => {
    lista.replaceChildren(...Object.entries(arquivos).map(([nome, texto]) => {
      const [, titulo, oQueE] = ARQUIVOS.find(([padrao]) => padrao.test(nome));
      return el("li", {}, el("strong", {}, titulo), el("span", {}, oQueE), ver(nome, texto));
    }));
  });
  return undefined;
}

function ver(nome, texto) {
  if (!nome.endsWith(".html")) return recolhido("Ver o conteúdo", el("pre", { tabIndex: 0 }, texto.replace(/^﻿/, "")));
  // Página inteira, sem rodar nada: só para ler.
  const quadro = el("iframe", { title: nome, sandbox: "", srcdoc: texto, loading: "lazy" });
  return recolhido("Ver a página", quadro);
}
