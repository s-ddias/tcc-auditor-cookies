// Peças usadas por todas as telas.

/** Cria um elemento. Texto vira texto, nunca HTML: nada que venha da auditoria roda na página. */
export function el(tag, props = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [nome, valor] of Object.entries(props)) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (nome.startsWith("ao")) e.addEventListener(nome.slice(2).toLowerCase(), valor);
    else if (nome === "classe") e.className = valor;
    else if (nome in e && !nome.startsWith("aria") && nome !== "list" && nome !== "form") e[nome] = valor;
    else e.setAttribute(nome, valor === true ? "" : valor);
  }
  e.append(...filhos.flat(Infinity).filter((f) => f !== null && f !== undefined && f !== false));
  return e;
}

export const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

export function recolhido(titulo, ...conteudo) {
  return el("details", { classe: "recolhido" }, el("summary", {}, titulo), el("div", { classe: "recolhido-dentro" }, ...conteudo));
}

/** "O que fazer agora": a mesma caixa em todas as telas. */
export const agora = (...texto) =>
  el("p", { classe: "agora" }, el("strong", {}, "O que fazer agora: "), el("span", {}, ...texto));

/** Por que este trabalho não tem banner. Com recurso sem resposta, ainda é cedo para concluir. */
export const semBanner = (app) => (app.visao.sem_classificacao.length
  ? "Por enquanto, nada neste site depende de permissão, mas há recursos sem resposta na etapa 3."
  : "Pelas suas respostas, o site só usa cookies necessários.");

let sumir;
export function recado(texto) {
  const caixa = document.getElementById("recado");
  caixa.textContent = texto;
  caixa.classList.add("visivel");
  clearTimeout(sumir);
  sumir = setTimeout(() => caixa.classList.remove("visivel"), 6000);
}

export async function pedir(caminho, corpo) {
  let resposta;
  try {
    resposta = await fetch(caminho, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo ?? null),
    });
  } catch {
    throw new Error("A ferramenta foi encerrada. Abra de novo pelo mesmo comando. O seu trabalho está guardado neste navegador.");
  }
  if (resposta.ok) return resposta;
  if (resposta.status === 400) throw new Error("A ferramenta foi atualizada enquanto estava aberta. Feche a janela preta e abra de novo. O seu trabalho está guardado neste navegador.");
  if (resposta.status === 413) throw new Error("Este trabalho é grande demais para a ferramenta.");
  const { erro } = await resposta.json().catch(() => ({}));
  throw new Error(erro || "Algo deu errado. Tente de novo.");
}
export const pedirJson = async (caminho, corpo) => (await pedir(caminho, corpo)).json();

export function baixar(conteudo, nome) {
  const link = el("a", { href: URL.createObjectURL(conteudo), download: nome });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

/** Pergunta em uma janela. Devolve o valor do botão escolhido, ou "" se a pessoa fechar. */
export function perguntar(titulo, texto, botoes) {
  return new Promise((resolver) => {
    const janela = el("dialog", { classe: "janela", "aria-labelledby": "janela-titulo" },
      el("form", { method: "dialog" },
        el("h2", { id: "janela-titulo" }, titulo), el("p", {}, texto),
        el("div", { classe: "botoes" }, botoes.map(([valor, rotulo, principal]) =>
          el("button", { value: valor, classe: principal ? "botao" : "botao claro" }, rotulo)))));
    janela.addEventListener("close", () => { janela.remove(); resolver(janela.returnValue); });
    document.body.append(janela);
    janela.showModal();
  });
}

/** Moldura com uma página dentro, em tamanho de computador ou de celular. */
const LARGURA_COMPUTADOR = 900;
const CELULAR = { largura: 375, altura: 440 }; // altura mínima para o banner caber inteiro
export function moldura(titulo, iframe) {
  const palco = el("div", { classe: "palco" }, iframe);
  const medir = () => {
    caber();
    const celular = palco.classList.contains("celular");
    const margem = 2 * parseFloat(getComputedStyle(palco).paddingTop);
    const largura = palco.clientWidth - margem, altura = palco.clientHeight - margem;
    const escala = Math.min(1, celular ? altura / CELULAR.altura : largura / LARGURA_COMPUTADOR);
    iframe.style.width = `${celular ? Math.min(CELULAR.largura, largura / escala) : largura / escala}px`;
    iframe.style.height = `${altura / escala}px`;
    iframe.style.transform = escala < 1 ? `scale(${escala})` : "";
  };
  /** Com as duas colunas lado a lado, a moldura cabe inteira na tela: o banner fica no pé dela e precisa estar à vista. */
  const caber = () => {
    const colunas = caixa?.closest(".duas-colunas");
    if (!colunas || !window.matchMedia("(min-width: 56rem)").matches) { palco.style.height = ""; return; }
    const inicio = colunas.getBoundingClientRect().top + window.scrollY + caixa.firstChild.offsetHeight;
    const rodape = document.getElementById("navegacao").offsetHeight;
    palco.style.height = `${Math.max(240, Math.min(640, window.innerHeight - inicio - rodape - 14))}px`;
  };
  const escolher = (celular) => {
    palco.classList.toggle("celular", celular);
    botoes.forEach((b, i) => b.setAttribute("aria-pressed", String((i === 1) === celular)));
    medir();
  };
  const botoes = ["Computador", "Celular"].map((nome, i) =>
    el("button", { type: "button", "aria-pressed": "false", aoClick: () => escolher(i === 1) }, nome));
  const aoMudarJanela = () => (palco.isConnected ? medir() : window.removeEventListener("resize", aoMudarJanela));
  window.addEventListener("resize", aoMudarJanela);
  new ResizeObserver(medir).observe(palco);
  let caixa;
  caixa = el("div", { classe: "moldura" },
    el("div", { classe: "moldura-topo" }, el("span", {}, titulo),
      el("div", { classe: "alternar", role: "group", "aria-label": "Tamanho da tela" }, botoes)),
    palco);
  escolher(window.matchMedia("(max-width: 640px)").matches);
  return caixa;
}
