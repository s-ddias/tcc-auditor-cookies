import { agora, el, recolhido } from "./base.js";

export function telaComeco(app, tela) {
  if (app.visita) return telaVisita(app, tela);

  // Analisar pelo endereço
  const falha = app.falhaDaVisita;
  app.falhaDaVisita = null;
  const avisoDoEndereco = el("div", { role: "alert", id: "erro-endereco", hidden: !falha });
  const mostrarFalha = (mensagem, detalhe) => {
    avisoDoEndereco.replaceChildren(el("p", { classe: "erro" }, mensagem), detalhe ? recolhido("Detalhes técnicos", el("p", {}, detalhe)) : "");
    avisoDoEndereco.hidden = false;
    // No celular, o aviso fica abaixo do que está à vista.
    requestAnimationFrame(() => avisoDoEndereco.scrollIntoView({ block: "nearest" }));
  };
  if (falha) mostrarFalha(falha.mensagem, falha.detalhe);
  const endereco = el("input", {
    type: "text", id: "endereco", inputmode: "url", autocomplete: "url", autocapitalize: "none",
    placeholder: "www.suacidade.sp.gov.br", value: app.enderecoDigitado ?? "", "aria-describedby": "dica-endereco erro-endereco",
  });
  const analisar = el("button", { type: "submit", classe: app.trabalho ? "botao claro" : "botao" }, "Analisar o site");
  const formulario = el("form", {
    classe: app.trabalho ? "opcao larga" : "opcao larga destaque", noValidate: true,
    async aoSubmit(evento) {
      evento.preventDefault();
      analisar.disabled = true;
      try { await app.auditar(endereco.value); }
      catch (e) { mostrarFalha(e.message); endereco.focus(); }
      analisar.disabled = false;
    },
  },
    el("h2", {}, el("label", { htmlFor: "endereco" }, app.trabalho ? "Analisar outro site: qual é o endereço?" : "Qual é o endereço do site?")),
    el("div", { classe: "linha-do-endereco" }, endereco, analisar),
    el("p", { classe: "dica", id: "dica-endereco" },
      "A ferramenta abre essa página como um visitante e anota os cookies. Depois, testa o banner: clica em “Configurar” e em “Rejeitar”, " +
      "se houver. Sem “Rejeitar”, desliga o que é opcional e clica em “Salvar”. Nunca clica em “Aceitar”. Também lê as políticas publicadas no site. Leva de 1 a 2 minutos."),
    avisoDoEndereco);

  const continuar = app.trabalho && el("section", { classe: "opcao larga destaque" },
    el("h2", {}, "Continuar de onde você parou"),
    el("p", {}, app.trabalho.exemplo ? "Exemplo fictício" : app.visao.site, ". Este trabalho ficou guardado neste navegador."),
    el("div", { classe: "botoes" },
      el("button", { type: "button", classe: "botao", aoClick: () => app.ir(app.etapaGuardada > 0 ? app.etapaGuardada : 1) }, "Continuar"),
      el("button", { type: "button", classe: "botao claro", aoClick: () => app.esquecer() }, "Apagar deste navegador")));

  tela.replaceChildren(
    el("h1", {}, "Ajuste os cookies do site da prefeitura, passo a passo"),
    el("p", { classe: "abertura" },
      "Cookies são pequenos arquivos que um site guarda no aparelho de quem visita. Alguns fazem o site funcionar. " +
      "Outros avisam empresas sobre a visita, e a pessoa precisa poder dizer não."),
    el("p", { classe: "abertura" },
      "Esta ferramenta analisa o site, monta com você o banner (o aviso de cookies com os botões) e a política, e entrega um código para a TI instalar."),
    agora(continuar ? "continue o seu trabalho ou analise outro site." : "escreva o endereço do site e clique em “Analisar o site”."),
    el("div", { classe: "opcoes" },
      continuar,
      formulario,
      el("section", { classe: "opcao larga" },
        el("h2", {}, "Ver um exemplo"),
        el("p", {}, "Uma prefeitura inventada, com os erros mais comuns. Você pode mexer em tudo sem medo."),
        el("button", { type: "button", classe: "botao claro", aoClick: () => app.abrirExemplo() }, "Abrir o exemplo"))),
    el("ul", { classe: "garantias" },
      el("li", {}, el("strong", {}, "Só neste computador. "), "Não precisa de cadastro. A internet só é usada para visitar o site que você indicar."),
      el("li", {}, el("strong", {}, "Não é parecer jurídico. "), "Os textos vêm de modelos fixos. A palavra final é do encarregado ou do jurídico.")),
  );
}

const PASSOS = [
  ["conferindo", "Conferir se o site aceita a visita"],
  ["visitando", "Abrir a página, sem clicar em nada, e anotar os cookies"],
  ["clicando", "Testar os botões “Configurar” e “Rejeitar” do banner"],
  ["comparando", "Comparar com o Guia de Cookies da ANPD"],
  ["procurando", "Ler as políticas do site e procurar o encarregado e os canais"],
];

/** Enquanto a visita acontece: o que já foi feito e quanto tempo passou. */
function telaVisita(app, tela) {
  const passos = PASSOS.map(([, texto]) => el("li", {}, el("span", {}, texto), el("span", { classe: "so-leitor" })));
  const tempo = el("p", { classe: "dica" });
  const andamento = el("p", { classe: "so-leitor", role: "status" });
  const cancelar = el("button", { type: "button", classe: "botao claro", aoClick: () => app.cancelarVisita() }, "Cancelar");
  tela.replaceChildren(
    el("h1", {}, "Analisando o site"),
    el("p", { classe: "abertura" }, el("strong", {}, app.visita.endereco.replace(/^https?:\/\/|\/$/g, ""))),
    agora("espere um pouco. Quando terminar, o resultado abre sozinho."),
    el("section", { classe: "opcao destaque visita" }, el("ol", { classe: "passos" }, passos), tempo, andamento, cancelar));

  let mostrado = -1;
  app.aoAndar = ({ etapa, segundos }) => {
    const atual = PASSOS.findIndex(([id]) => id === etapa);
    passos.forEach((p, i) => {
      p.className = i < atual ? "feito" : i === atual ? "fazendo" : "";
      p.lastChild.textContent = i < atual ? " (pronto)" : i === atual ? " (fazendo agora)" : "";
    });
    if (atual !== mostrado) { andamento.textContent = `${PASSOS[atual][1]}.`; mostrado = atual; }
    tempo.textContent = segundos < 150
      ? `${segundos} ${segundos === 1 ? "segundo" : "segundos"}. Costuma levar de 1 a 2 minutos.`
      : `${Math.floor(segundos / 60)} min ${segundos % 60} s. Este site está demorando mais que o normal. Você pode esperar ou cancelar.`;
  };
  app.aoAndar({ etapa: "conferindo", segundos: 0 });
  return () => { app.aoAndar = null; };
}
