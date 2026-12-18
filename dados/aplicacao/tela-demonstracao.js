import { agora, el, moldura, pedirJson, plural, recado, recolhido, semBanner } from "./base.js";

const ESCOLHA = "consentimento_cookies";
// Um teste por vez, na mesma caixa "O que fazer agora" das outras telas.
const TESTES = [
  ["rejeitou", "no site fictício, clique em “Rejeitar”."],
  ["aceitou", "mude de ideia. Clique em “Preferências de cookies” e depois em “Aceitar”."],
  ["retirou", "volte atrás. Clique em “Preferências de cookies” de novo e rejeite."],
];

export function telaDemonstracao(app, tela) {
  tela.replaceChildren(
    el("h1", {}, "Veja o banner funcionando"),
    el("p", { classe: "abertura" },
      "Este site é de mentira, mas o banner é o seu. Aqui você faz o papel do cidadão. Nada sai deste computador."));
  if (!app.visao.com_banner) {
    tela.append(el("p", { classe: "lembrete" },
      `${semBanner(app)} Não há banner para testar: siga para a próxima etapa.`));
    return undefined;
  }

  const quadro = el("iframe", { title: "Site fictício com o banner" });
  const manchete = el("h2", {});
  const explicacao = el("div", { classe: "narracao", "aria-live": "polite" });
  const orientacao = agora("");
  const resultado = el("section", { "aria-label": "O que aconteceu" },
    el("p", { classe: "selo" }, "O que aconteceu"), manchete, explicacao);
  const feitos = new Set();
  let pecas = [];
  let anterior = { escolha: null, cookies: [] };
  let relogio;

  // Só os cookies inventados por esta demonstração. Outros programas deste computador podem ter os deles no mesmo endereço.
  const lerCookies = () => {
    const daqui = new Set([ESCOLHA, ...pecas.flatMap((p) => p.cookies)]);
    return document.cookie.split("; ").map((c) => c.split("=")[0]).filter((c) => daqui.has(c));
  };
  const lerEscolha = () => {
    const par = document.cookie.split("; ").find((c) => c.startsWith(`${ESCOLHA}=`));
    // "versao" acompanha a escolha, mas não é um tipo de cookie.
    try { const { versao, ...escolha } = JSON.parse(decodeURIComponent(par.slice(ESCOLHA.length + 1))); return escolha; } catch { return null; }
  };
  function limpar() {
    for (const nome of lerCookies()) document.cookie = `${nome}=; Max-Age=0; Path=/`;
    anterior = { escolha: null, cookies: [] };
  }

  /** Conta só o que aconteceu de verdade na página: pedidos feitos e cookies gravados. */
  function narrar() {
    const simulador = quadro.contentWindow?.simulador;
    if (!simulador) return;
    const escolha = lerEscolha();
    const cookies = lerCookies().filter((c) => c !== ESCOLHA);
    const carregou = new Set(simulador.pedidos);
    const apagados = anterior.cookies.filter((c) => !cookies.includes(c));
    const valores = Object.values(escolha ?? {});
    const permitiu = valores.some(Boolean);
    const retirou = anterior.escolha && Object.entries(anterior.escolha).some(([c, v]) => v && !escolha?.[c]);

    if (escolha && !permitiu) feitos.add("rejeitou");
    if (escolha && valores.every(Boolean)) feitos.add("aceitou");
    if (retirou) feitos.add("retirou");

    manchete.textContent = frase(escolha, retirou);
    const opcionais = pecas.map((p, i) => [p, carregou.has(i)]).filter(([p]) => p.categoria);
    const soltas = pecas.filter((p, i) => !p.categoria && carregou.has(i));
    explicacao.replaceChildren(...[
      el("ul", { classe: "efeitos" }, opcionais.map(([p, ligou]) =>
        el("li", { classe: ligou ? "ligou" : "segurou" },
          el("span", { classe: "estado" }, ligou ? "Carregou" : "Segurado"), el("span", {}, ligou ? p.carregado : p.segurado)))),
      apagados.length ? el("p", {}, `O código também apagou ${plural(apagados.length, "cookie que tinha ficado", "cookies que tinham ficado")} no aparelho.`) : null,
      retirou ? el("p", {}, "O que as empresas receberam antes disso não volta. Por isso é importante perguntar primeiro.") : null,
      soltas.length ? el("div", { classe: "lembrete" },
        el("p", {}, el("strong", {}, "Aviso para a prefeitura. "), soltas.map((p) => p.carregado).join(" ")),
        el("button", { type: "button", classe: "ligacao", aoClick: () => app.ir(2) }, "Responder isso")) : null,
      recolhido("Detalhes técnicos",
        el("p", {}, `Cookies neste navegador: ${cookies.join(", ") || "nenhum opcional"}${escolha ? `, mais ${ESCOLHA}, que guarda a escolha` : ""}.`),
        el("p", {}, `Endereços que a página pediu: ${simulador.enderecos().join(", ") || "nenhum"}.`)),
    ].filter(Boolean));
    anterior = { escolha, cookies };
    orientar();
    // No celular a explicação fica embaixo do site: traz para a vista depois da escolha.
    if (escolha && window.matchMedia("(max-width: 55.99rem)").matches) {
      explicacao.firstChild.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function frase(escolha, retirou) {
    if (!escolha) return "Você acabou de entrar no site. Ainda não escolheu.";
    const valores = Object.values(escolha);
    if (retirou) return valores.some(Boolean) ? "Você mudou de ideia e retirou parte da permissão." : "Você mudou de ideia e rejeitou.";
    if (valores.every(Boolean)) return anterior.escolha ? "Você mudou de ideia e aceitou." : "Você aceitou.";
    if (!valores.some(Boolean)) return "Você rejeitou.";
    const nomes = app.visao.categorias.filter((c) => escolha[c.id]).map((c) => c.nome.toLowerCase());
    return `Você permitiu só: ${nomes.join(" e ")}.`;
  }

  function orientar() {
    const i = TESTES.findIndex(([id]) => !feitos.has(id));
    orientacao.firstChild.textContent = i < 0 ? "Testes feitos: " : `O que fazer agora (teste ${i + 1} de ${TESTES.length}): `;
    // Quem já escolheu outra coisa não vê mais o banner: precisa reabrir.
    const reabrir = i === 0 && anterior.escolha;
    orientacao.lastChild.textContent = i < 0 ? "você viu os três caminhos. Clique em “Continuar”, embaixo, para baixar."
      : reabrir ? "clique em “Preferências de cookies” e depois em “Rejeitar”." : TESTES[i][1];
    window.dispatchEvent(new Event("resize")); // a instrução pode ocupar outra altura: a moldura mede de novo
  }

  quadro.addEventListener("load", () => {
    const pagina = quadro.contentDocument;
    if (!quadro.contentWindow?.simulador) return;
    const agendar = (espera) => { clearTimeout(relogio); relogio = setTimeout(narrar, espera); };
    pagina.addEventListener("consentimento-cookies", () => agendar(450));
    pagina.addEventListener("click", (e) => {
      const link = e.target.closest?.("a");
      if (!link) return;
      e.preventDefault();
      recado("No site de verdade, esse link abre a política de cookies.");
    });
    agendar(350);
  });

  async function comecar() {
    const demo = await pedirJson("/api/demonstracao", app.trabalho);
    pecas = demo.pecas;
    limpar();
    feitos.clear();
    quadro.src = demo.endereco;
    orientar();
  }

  tela.append(
    orientacao,
    el("div", { classe: "duas-colunas demonstracao" },
      el("div", { classe: "painel-narracao" },
        resultado,
        el("button", { type: "button", classe: "botao claro", aoClick: comecar }, "Começar de novo")),
      moldura("Site fictício", quadro)));
  comecar();
  return () => { clearTimeout(relogio); limpar(); };
}
