import { el, pedirJson, perguntar, recado } from "./base.js";
import { telaComeco } from "./tela-comeco.js";
import { telaAchados } from "./tela-achados.js";
import { telaPendencias } from "./tela-pendencias.js";
import { telaTextos } from "./tela-textos.js";
import { telaDemonstracao } from "./tela-demonstracao.js";
import { telaBaixar } from "./tela-baixar.js";

const ETAPAS = [
  ["Começo", telaComeco], ["O que encontramos", telaAchados], ["O que falta responder", telaPendencias],
  ["Banner e política", telaTextos], ["Veja funcionando", telaDemonstracao], ["Baixar", telaBaixar],
];
const GUARDADO = "auditor-de-cookies";
const pegar = (id) => document.getElementById(id);

/** Tudo o que as telas usam. O trabalho é o que a pessoa fez; a visão é o que o Python calculou dele. */
const app = {
  trabalho: null, visao: null, etapa: 0,

  /** Muda o trabalho, guarda neste navegador e recalcula. */
  async mudar(alterar) {
    alterar(app.trabalho);
    guardar();
    const pedido = ++app.ultimoPedido;
    const visao = await pedirJson("/api/visao", app.trabalho);
    if (pedido === app.ultimoPedido) {
      app.visao = visao;
      desenharEtapas();
      if (app.etapa === 2) desenharNavegacao();
    }
    return app.visao;
  },
  ultimoPedido: 0,

  async abrirExemplo() {
    if (app.trabalho && !(await podeTrocar())) return;
    Object.assign(app, await pedirJson("/api/exemplo"));
    guardar();
    app.ir(1);
  },

  /** Visita o site e abre o resultado. Enquanto isso, a etapa 1 mostra o andamento. */
  async auditar(endereco) {
    app.enderecoDigitado = endereco;
    if (app.trabalho && !(await podeTrocar())) return;
    app.visita = await pedirJson("/api/auditar", { endereco });
    app.ir(0);
    acompanhar(app.visita);
  },
  cancelarVisita() {
    const { codigo } = app.visita;
    app.visita = null;
    app.ir(0);
    pedirJson("/api/cancelar", { codigo });
    recado("Visita cancelada.");
  },
  visita: null, falhaDaVisita: null, aoAndar: null,

  ir(etapa) {
    const destino = `#etapa-${etapa + 1}`;
    if (location.hash === destino) desenhar(); else location.hash = destino;
  },
  /** O relatório tem endereço próprio, para o botão de voltar do navegador funcionar. */
  relatorio: false,
  abrirRelatorio() { location.hash = "#etapa-2-relatorio"; },
  /** Fecha o trabalho e apaga a cópia deste navegador. */
  esquecer() {
    localStorage.removeItem(GUARDADO);
    Object.assign(app, { trabalho: null, visao: null });
    app.ir(0);
  },
};

async function acompanhar(visita) {
  let resposta;
  try {
    do {
      await new Promise((r) => setTimeout(r, 1000));
      if (app.visita !== visita) return; // cancelada
      resposta = await pedirJson("/api/andamento", { codigo: visita.codigo });
      if (resposta.etapa) app.aoAndar?.(resposta);
    } while (resposta.etapa);
  } catch (e) { resposta = { erro_da_visita: e.message }; }
  if (app.visita !== visita) return;
  app.visita = null;
  if (resposta.erro_da_visita) {
    app.falhaDaVisita = { mensagem: resposta.erro_da_visita, detalhe: resposta.detalhe };
    app.ir(0);
    return;
  }
  Object.assign(app, resposta, { enderecoDigitado: "" });
  guardar();
  app.ir(1);
}

async function podeTrocar() {
  const resposta = await perguntar("Começar outro trabalho?",
    "A ferramenta guarda um trabalho por vez. As respostas do trabalho aberto agora serão apagadas.",
    [["", "Continuar no atual", true], ["trocar", "Apagar e começar outro"]]);
  return resposta !== "";
}

function guardar() {
  try { localStorage.setItem(GUARDADO, JSON.stringify({ trabalho: app.trabalho, etapa: app.etapa })); }
  catch { recado("Este navegador não deixou guardar o seu trabalho. Não feche a página antes de baixar o pacote."); }
}
async function recuperar() {
  try {
    const { trabalho, etapa } = JSON.parse(localStorage.getItem(GUARDADO)) ?? {};
    if (!trabalho) return;
    Object.assign(app, await pedirJson("/api/abrir", trabalho));
    app.etapaGuardada = etapa;
  } catch { localStorage.removeItem(GUARDADO); }
}

function desenharEtapas() {
  pegar("etapas").replaceChildren(
    el("p", { classe: "etapas-celular" }, `Etapa ${app.etapa + 1} de ${ETAPAS.length}: `, el("strong", {}, ETAPAS[app.etapa][0])),
    el("ol", {}, ETAPAS.map(([nome], i) => {
      const atual = i === app.etapa;
      const faltam = i === 2 && app.visao ? app.visao.pendencias.filter((p) => p.situacao !== "respondida").length : 0;
      return el("li", { classe: atual ? "atual" : i < app.etapa ? "passou" : "" },
        el("button", {
          type: "button", disabled: (!app.trabalho || Boolean(app.visita)) && i > 0, "aria-current": atual ? "step" : null, aoClick: () => app.ir(i),
        }, el("span", { classe: "numero", "aria-hidden": "true" }, String(i + 1)),
        el("span", {}, nome, faltam ? ["\u00a0", el("span", { classe: "faltam", title: `faltam ${faltam}` },
          el("span", { classe: "so-leitor" }, "faltam "), String(faltam))] : null)));
    })));
}
function desenharTopo() {
  pegar("trabalho-aberto").replaceChildren(...(app.trabalho ? [
    el("span", { classe: "site" }, app.trabalho.exemplo ? "Exemplo fictício" : app.visao.site),
    el("span", { classe: "guardado" }, "Guardado neste navegador"),
  ] : []));
}
function desenharNavegacao() {
  const { etapa } = app;
  // Com pergunta à espera, o botão principal da tela é o de responder: este fica discreto.
  const discreto = etapa === 2 && app.visao?.pendencias.some((p) => p.situacao === "nova");
  pegar("navegacao").replaceChildren(...(app.trabalho && etapa > 0 ? [
    el("button", { type: "button", classe: "botao claro", aoClick: () => app.ir(app.relatorio ? 1 : etapa - 1) }, "Voltar"),
    etapa < ETAPAS.length - 1
      ? el("button", { type: "button", id: "continuar", classe: discreto ? "botao claro" : "botao", aoClick: () => app.ir(etapa + 1) },
        "Continuar", el("span", { classe: "proxima-etapa" }, `: ${ETAPAS[etapa + 1][0]}`))
      : null,
  ].filter(Boolean) : []));
}

let aoSair = null;
function desenhar() {
  const pedida = Number(/^#etapa-([1-6])(-relatorio)?$/.exec(location.hash)?.[1] ?? 1) - 1;
  app.etapa = app.trabalho && !app.visita ? pedida : 0;
  app.relatorio = app.etapa === 1 && location.hash.endsWith("-relatorio");
  if (app.trabalho && app.etapa > 0) guardar();
  aoSair?.();
  const [nome, tela] = ETAPAS[app.etapa];
  const conteudo = pegar("conteudo");
  conteudo.className = `tela tela-${app.etapa + 1}`;
  aoSair = tela(app, conteudo) ?? null;
  document.title = `${nome} | Auditor de cookies`;
  desenharTopo();
  desenharEtapas();
  desenharNavegacao();
  window.scrollTo(0, 0);
  // Quem usa teclado ou leitor de tela começa pelo título da etapa nova.
  const titulo = conteudo.querySelector("h1");
  if (titulo && desenhou) { titulo.tabIndex = -1; titulo.focus({ preventScroll: true }); }
  desenhou = true;
}
let desenhou = false;

window.addEventListener("hashchange", desenhar);
window.addEventListener("unhandledrejection", (e) => recado(e.reason?.message || "Algo deu errado. Tente de novo."));
await recuperar();
desenhar();
