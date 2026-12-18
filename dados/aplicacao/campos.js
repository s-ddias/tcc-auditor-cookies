// Os campos das perguntas: a caixa na tela, como ler o valor e como mostrar um erro.
import { el } from "./base.js";

const OUTRO = "__outro";
const TIPOS_DE_ENTRADA = { data: "date" };
let contador = 0;

/** O que a pessoa lê no lugar do valor guardado. */
export function porExtenso(c, valor) {
  if (c.tipo === "data") return valor.split("-").reverse().join("/");
  return c.opcoes.find((o) => o.valor === valor)?.rotulo ?? valor;
}

/** emLinha: várias perguntas com as mesmas opções ficam lado a lado, e a explicação aparece uma vez só. */
export function criarCampo(c, valor = "", emLinha = false) {
  const id = `campo-${++contador}`;
  const erro = el("p", { classe: "erro", id: `${id}-erro`, hidden: true });
  const ajuda = el("div", { classe: "ajuda", id: `${id}-ajuda` },
    c.dica ? el("p", { classe: "dica" }, c.dica) : null,
    c.onde && valor === c.sugestao ? el("p", { classe: "dica achado" }, "Achado em ", ligar(c.onde)) : null,
    c.link ? el("p", { classe: "dica" }, ligar(c.link, "Ver na página da empresa")) : null);
  const { caixa, ler, focar } = (FORMAS[c.tipo] ?? escrever)({ c, id, valor, emLinha, ajuda, erro });
  caixa.classList.add("campo");
  return {
    c, caixa, ler, focar,
    mostrarErro(texto) {
      erro.textContent = texto ?? "";
      erro.hidden = !texto;
      caixa.classList.toggle("com-erro", Boolean(texto));
    },
  };
}

/** Todos os campos de uma pergunta, com a regra de quais aparecem e como guardar. */
export function criarCampos(p, respostas, emLinha = () => false) {
  const campos = new Map(p.campos.map((c) => [c.id, criarCampo(c, respostas[c.id] ?? c.sugestao, emLinha(c))]));
  const aparece = ({ c }) => {
    if (!c.so_se) return true;
    const [outro, valor] = c.so_se;
    const atual = campos.get(outro).ler();
    return (valor.startsWith("!") ? atual !== valor.slice(1) : atual === valor) && aparece(campos.get(outro));
  };
  return {
    campos, aparece,
    mostrar() { for (const campo of campos.values()) campo.caixa.hidden = !aparece(campo); },
    /** Uma sugestão não confirmada não vale como resposta. */
    gravar(t, confirmada) {
      for (const campo of campos.values()) {
        const valor = campo.ler().trim();
        if (valor && aparece(campo) && (confirmada || valor !== campo.c.sugestao)) t.respostas[campo.c.id] = valor;
        else delete t.respostas[campo.c.id];
      }
    },
    completa: () => [...campos.values()].every((campo) => !aparece(campo) || campo.c.tipo === "marcar" || campo.ler().trim() !== ""),
  };
}

const ligar = (endereco, texto = endereco) => el("a", { href: endereco, target: "_blank", rel: "noreferrer" }, texto);

const FORMAS = { opcoes: cartoes, canal: cartoes, lista, varias, marcar };

function escrever({ c, id, valor, ajuda, erro }) {
  const entrada = c.tipo === "area"
    ? el("textarea", { id, rows: 3, value: valor })
    : el("input", { id, type: TIPOS_DE_ENTRADA[c.tipo] ?? "text", value: valor, autocomplete: "off" });
  if (ajuda.childElementCount) entrada.setAttribute("aria-describedby", ajuda.id);
  return {
    caixa: el("div", {}, el("label", { htmlFor: id }, c.rotulo), entrada, ajuda, erro),
    ler: () => entrada.value, focar: () => entrada.focus(),
  };
}

/** Uma resposta escrita, para quando nenhuma opção serve. */
const escrita = (c, valor) => el("input", {
  type: "text", classe: "outra-resposta", value: valor, hidden: !valor, autocomplete: "off",
  placeholder: c.tipo === "canal" ? "https://… ou e-mail" : "Escreva aqui", "aria-label": `${c.rotulo}: outra resposta`,
});
const rotuloDoOutro = (c) => (c.tipo === "canal" ? "Outra página ou e-mail" : "Outra resposta");

function cartoes(partes) {
  const { c, id, valor, emLinha, ajuda, erro } = partes;
  if (!c.opcoes.length) return escrever(partes); // nada achado no site: só o campo para escrever
  const daLista = c.opcoes.some((o) => o.valor === valor);
  const outra = c.outro ? escrita(c, valor && !daLista ? valor : "") : null;
  const opcoes = c.opcoes.map((o) => el("label", { classe: "opcao-de-resposta" },
    el("input", { type: "radio", name: id, value: o.valor, checked: o.valor === valor }),
    el("span", {}, el("strong", {}, o.rotulo), o.ajuda && !emLinha ? el("span", {}, o.ajuda) : null)));
  if (outra) {
    opcoes.push(el("label", { classe: "opcao-de-resposta" },
      el("input", { type: "radio", name: id, value: OUTRO, checked: Boolean(valor) && !daLista }),
      el("span", {}, el("strong", {}, rotuloDoOutro(c)))));
  }
  if (c.tipo === "canal") ajuda.replaceChildren(); // a dica é de quem escreve, e aqui há opções prontas
  const caixa = el("fieldset", { classe: emLinha ? "em-linha" : "" }, el("legend", {}, c.rotulo), ajuda, el("div", { classe: "cartoes" }, opcoes), outra, erro);
  const marcado = () => caixa.querySelector("input[type=radio]:checked")?.value ?? "";
  caixa.addEventListener("change", (e) => {
    if (!outra || e.target.type !== "radio") return;
    outra.hidden = marcado() !== OUTRO;
    if (!outra.hidden) outra.focus();
  });
  return { caixa, ler: () => (marcado() === OUTRO ? outra.value : marcado()), focar: () => caixa.querySelector("input").focus() };
}

function lista({ c, id, valor, ajuda, erro }) {
  const daLista = c.opcoes.some((o) => o.valor === valor);
  const outra = c.outro ? escrita(c, valor && !daLista ? valor : "") : null;
  const escolha = el("select", { id },
    valor ? null : el("option", { value: "" }, "Escolha"),
    c.opcoes.map((o) => el("option", { value: o.valor }, o.rotulo)),
    outra ? el("option", { value: OUTRO }, rotuloDoOutro(c)) : null);
  escolha.value = valor && !daLista ? OUTRO : valor;
  if (ajuda.childElementCount) escolha.setAttribute("aria-describedby", ajuda.id);
  escolha.addEventListener("change", () => {
    if (!outra) return;
    outra.hidden = escolha.value !== OUTRO;
    if (!outra.hidden) outra.focus();
  });
  return {
    caixa: el("div", {}, el("label", { htmlFor: id }, c.rotulo), escolha, outra, ajuda, erro),
    ler: () => (escolha.value === OUTRO ? outra.value : escolha.value), focar: () => escolha.focus(),
  };
}

/** Marcar mais de uma. As frases marcadas viram um texto só. */
function varias({ c, valor, ajuda, erro }) {
  let resto = valor;
  const marcadas = c.opcoes.filter((o) => resto.includes(o.valor) && ((resto = resto.replace(o.valor, "")), true));
  resto = resto.trim();
  const outra = escrita(c, resto);
  const opcoes = c.opcoes.map((o) => el("label", { classe: "marcar" },
    el("input", { type: "checkbox", value: o.valor, checked: marcadas.includes(o) }), el("span", {}, o.rotulo)));
  const abrir = el("input", { type: "checkbox", checked: Boolean(resto), aoChange() { outra.hidden = !abrir.checked; if (abrir.checked) outra.focus(); } });
  const caixa = el("fieldset", {}, el("legend", {}, c.rotulo, el("span", { classe: "suave" }, " (pode marcar mais de uma)")), ajuda,
    el("div", { classe: "marcacoes" }, opcoes, el("label", { classe: "marcar" }, abrir, el("span", {}, rotuloDoOutro(c)))), outra, erro);
  return {
    caixa, focar: () => caixa.querySelector("input").focus(),
    ler: () => [...opcoes.map((o) => o.firstChild).filter((i) => i.checked).map((i) => i.value), abrir.checked ? outra.value.trim() : ""]
      .filter(Boolean).join(" "),
  };
}

function marcar({ c, valor, ajuda, erro }) {
  const entrada = el("input", { type: "checkbox", checked: valor === "sim" });
  return {
    caixa: el("div", {}, el("label", { classe: "marcar" }, entrada, el("span", {}, c.rotulo)), ajuda, erro),
    ler: () => (entrada.checked ? "sim" : "nao"), focar: () => entrada.focus(),
  };
}
