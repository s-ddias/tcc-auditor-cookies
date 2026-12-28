import { agora, el, moldura, semBanner } from "./base.js";

const BANNER = [
  ["banner.titulo", "Título", 1], ["banner.texto", "Texto do banner", 4], ["banner.link", "Nome do link para a política", 1],
];
const CATEGORIAS = {
  "categoria.necessario": "Explicação dos necessários", "categoria.funcionalidade": "Explicação dos de funcionalidade",
  "categoria.desempenho": "Explicação dos de desempenho", "categoria.publicidade": "Explicação dos de publicidade",
};
// [id do texto, rótulo, linhas, seção da política que ele muda]
const POLITICA = [
  ["politica.resumo", "Em resumo (uma frase por linha)", 5, null],
  ["politica.o-que-sao", "O que são cookies", 6, "o-que-sao"],
  ["politica.compartilhamento", "Abertura da seção sobre as empresas", 3, "compartilhamento"],
  ["recusar.funcionalidade", "Funcionalidade: se a pessoa recusar", 2, "cookies"],
  ["recusar.desempenho", "Desempenho: se a pessoa recusar", 2, "cookies"],
  ["recusar.publicidade", "Publicidade: se a pessoa recusar", 2, "cookies"],
  ["politica.escolhas", "Como escolher ou mudar de ideia", 4, "escolhas"],
  ["politica.navegador", "Como apagar ou bloquear pelo navegador", 4, "navegador"],
  ["politica.direitos", "Seus direitos", 4, "direitos"],
  ["politica.mudancas", "Quando a política mudar", 6, "mudancas"],
  ["politica.o-que-mudou", "O que mudou desde a última versão", 2, "mudancas"],
];

let parteAberta = "banner";

export function telaTextos(app, tela) {
  const { com_banner: comBanner } = app.visao;
  if (!comBanner) parteAberta = "politica";
  const quadro = el("iframe", { title: "Prévia" });
  const editor = el("div", { classe: "editor" });
  const abas = el("div", { classe: "abas", role: "group", "aria-label": "O que você quer mudar" },
    [["banner", "Banner"], ["politica", "Política de cookies"]].map(([parte, nome]) =>
      el("button", { type: "button", aoClick: () => { parteAberta = parte; desenhar(); } }, nome)));
  const previa = el("div", { classe: "previa" });
  const avisos = new Map();
  let painelAberto = false;

  /** Coloca o texto de agora na prévia. Os códigos não rodam aqui: para testar, há a próxima etapa. */
  function atualizarPrevia() {
    const pagina = quadro.contentDocument;
    if (!pagina?.body) return;
    if (parteAberta === "banner") {
      pagina.getElementById("alvo").innerHTML = app.visao.banner;
      const painel = pagina.getElementById("bc-categorias");
      if (painel) painel.hidden = !painelAberto;
    } else {
      const { scrollTop } = pagina.scrollingElement ?? { scrollTop: 0 };
      const nova = new DOMParser().parseFromString(app.visao.politica, "text/html");
      pagina.head.replaceChildren(...nova.head.childNodes);
      pagina.body.replaceChildren(...nova.body.childNodes);
      pagina.scrollingElement.scrollTop = scrollTop;
    }
    for (const [id, caixa] of avisos) {
      caixa.textContent = app.visao.avisos_de_texto[id] ?? "";
      caixa.hidden = !caixa.textContent;
    }
    mostrarAvisosDeCor();
  }
  quadro.addEventListener("load", () => {
    const pagina = quadro.contentDocument;
    if (pagina.URL === "about:blank") return;
    // Os links e botões da prévia não levam a lugar nenhum: só os do sumário descem até a seção.
    pagina.addEventListener("click", (e) => {
      const link = e.target.closest?.("a");
      if (!link) return;
      e.preventDefault();
      const destino = link.getAttribute("href") ?? "";
      if (destino.startsWith("#")) pagina.getElementById(destino.slice(1))?.scrollIntoView();
    });
    atualizarPrevia();
  });

  /** Em uma coluna, a prévia fica presa no alto: o campo em uso não pode ficar embaixo dela. */
  function descobrir(entrada) {
    if (getComputedStyle(previa).position !== "sticky" || previa.getBoundingClientRect().right <= editor.getBoundingClientRect().left + 1
      || previa.getBoundingClientRect().left >= editor.getBoundingClientRect().right) return;
    const sobra = entrada.parentElement.getBoundingClientRect().top - previa.getBoundingClientRect().bottom - 8;
    if (sobra < 0) window.scrollBy(0, sobra);
  }

  function campo([id, rotulo, linhas = 2, secao]) {
    const original = app.visao.textos[id];
    if (original === undefined) return null;
    const html = `texto-${id}`;
    const entrada = el("textarea", { id: html, rows: linhas, value: app.trabalho.textos[id] ?? original });
    const voltar = el("button", {
      type: "button", classe: "ligacao", hidden: app.trabalho.textos[id] === undefined,
      "aria-label": `Voltar ao texto original: ${rotulo}`,
      aoClick() { entrada.value = original; gravar(); entrada.focus(); },
    }, "Voltar ao texto original");
    const aviso = el("p", { classe: "erro", role: "alert", hidden: true });
    avisos.set(id, aviso);
    const ocultar = id in app.visao.pode_esconder ? naoExibir(id, rotulo, (escondido) => { entrada.disabled = escondido; }) : null;
    let espera;
    const gravar = () => {
      const mudou = entrada.value.trim() !== "" && entrada.value !== original;
      voltar.hidden = !mudou;
      clearTimeout(espera);
      espera = setTimeout(async () => {
        await app.mudar((t) => { if (mudou) t.textos[id] = entrada.value; else delete t.textos[id]; });
        atualizarPrevia();
      }, 120);
    };
    entrada.addEventListener("input", gravar);
    // Campo vazio não vale: volta ao original quando a pessoa sai dele.
    entrada.addEventListener("blur", () => { if (!entrada.value.trim()) { entrada.value = original; gravar(); } });
    entrada.addEventListener("focus", () => {
      if (id.startsWith("categoria.") && parteAberta === "banner" && !painelAberto) { painelAberto = true; atualizarPrevia(); }
      if (secao) quadro.contentDocument?.getElementById(secao)?.scrollIntoView();
      else if (parteAberta === "politica") quadro.contentDocument?.scrollingElement?.scrollTo(0, 0);
      descobrir(entrada);
    });
    return el("div", { classe: "campo" },
      el("div", { classe: "campo-topo" }, el("label", { htmlFor: html }, rotulo), ocultar?.caixa), entrada, ocultar?.risco, aviso, voltar);
  }

  /** Só nos textos de apoio: o que a lei ou o Guia da ANPD pede aparece sempre. */
  function naoExibir(id, rotulo, aoMudar) {
    const escondido = () => app.trabalho.ocultos.includes(id);
    const risco = el("p", { classe: "risco", role: "status" });
    const mostrar = () => {
      risco.hidden = !escondido();
      risco.textContent = `Não vai aparecer. ${app.visao.pode_esconder[id]}`;
      aoMudar(escondido());
    };
    const caixa = el("label", { classe: "nao-exibir" }, el("input", {
      type: "checkbox", checked: escondido(), "aria-label": `Não exibir: ${rotulo}`,
      async aoChange(e) {
        const { checked } = e.target;
        app.trabalho.ocultos = checked ? [...app.trabalho.ocultos, id] : app.trabalho.ocultos.filter((x) => x !== id);
        mostrar();
        await app.mudar(() => {});
        atualizarPrevia();
      },
    }), "Não exibir");
    mostrar();
    return { caixa, risco };
  }

  const avisoDeCor = el("div", { role: "status" });
  function mostrarAvisosDeCor() {
    const textos = app.visao.avisos_de_cor;
    if ([...avisoDeCor.children].map((p) => p.textContent).join() === textos.join()) return; // não repete no leitor de tela
    avisoDeCor.replaceChildren(...textos.map((t) => el("p", { classe: "risco" }, t)));
  }

  /** A cor combina com o site. O tamanho e o formato dos dois botões continuam iguais. */
  function coresDosBotoes() {
    let espera;
    const gravar = (alterar) => {
      alterar(app.trabalho.cores);
      clearTimeout(espera);
      espera = setTimeout(async () => { await app.mudar(() => {}); atualizarPrevia(); }, 120);
    };
    const escolher = (id, rotulo) => {
      const html = `cor-${id}`;
      const paleta = el("input", { type: "color", value: app.visao.cores[id], "aria-label": `${rotulo}: escolher na paleta` });
      const codigo = el("input", { type: "text", id: html, value: app.visao.cores[id], maxLength: 7, spellcheck: false, autocomplete: "off" });
      const erro = el("p", { classe: "erro", role: "alert", hidden: true }, "Use o código com # e 6 letras ou números, como #0b5c8a.");
      const valer = (cor) => { paleta.value = cor; erro.hidden = true; gravar((c) => { c[id] = cor; }); };
      paleta.addEventListener("input", () => { codigo.value = paleta.value; valer(paleta.value); });
      codigo.addEventListener("change", () => {
        const cor = `#${codigo.value.trim().replace(/^#/, "").toLowerCase()}`;
        if (/^#[0-9a-f]{6}$/.test(cor)) { codigo.value = cor; valer(cor); } else erro.hidden = false;
      });
      return {
        caixa: el("div", { classe: "campo cor" }, el("label", { htmlFor: html }, rotulo), el("div", { classe: "linha-da-cor" }, paleta, codigo), erro),
        por(cor) { paleta.value = codigo.value = cor; erro.hidden = true; },
      };
    };
    const iguais = app.trabalho.cores.rejeitar === undefined;
    const aceitar = escolher("aceitar", iguais ? "“Aceitar” e “Rejeitar”" : "“Aceitar”");
    const rejeitar = escolher("rejeitar", "“Rejeitar”");
    const contorno = escolher("contorno", "“Configurar” e links");
    rejeitar.caixa.hidden = iguais;
    const nomear = (juntos) => { aceitar.caixa.querySelector("label").textContent = juntos ? "“Aceitar” e “Rejeitar”" : "“Aceitar”"; };
    const mesma = el("input", {
      type: "checkbox", id: "mesma-cor", checked: iguais,
      aoChange(e) {
        const { checked } = e.target;
        rejeitar.caixa.hidden = checked;
        nomear(checked);
        const { aceitar: atual } = { ...app.visao.cores, ...app.trabalho.cores };
        rejeitar.por(atual);
        gravar((c) => { if (checked) delete c.rejeitar; else c.rejeitar = atual; });
      },
    });
    return el("div", { classe: "travado" },
      el("h2", {}, "Cores dos botões"),
      el("p", {}, "Use as cores do site. Escolha na paleta ou cole o código da cor."),
      el("div", { classe: "campo" }, el("label", { classe: "marcar" }, mesma,
        el("span", {}, el("strong", {}, "Mesma cor em “Aceitar” e “Rejeitar” (recomendado)")))),
      aceitar.caixa, rejeitar.caixa, contorno.caixa, avisoDeCor,
      el("button", {
        type: "button", classe: "ligacao",
        aoClick() {
          const { trabalho } = app;
          for (const cor of [aceitar, rejeitar, contorno]) cor.por(app.visao.cor_padrao);
          mesma.checked = true; rejeitar.caixa.hidden = true; nomear(true);
          gravar(() => { trabalho.cores = {}; });
        },
      }, "Voltar às cores originais"),
      el("p", {}, "O tamanho e o formato dos dois botões são sempre iguais, e os opcionais começam desligados. " +
        "Se rejeitar fosse mais difícil, a escolha não seria livre."),
      el("p", { classe: "fonte" }, "Fonte: Guia de Cookies da ANPD, p. 30, 31 e 33."));
  }

  function desenhar() {
    avisos.clear();
    const doBanner = parteAberta === "banner";
    [...abas.children].forEach((b, i) => b.setAttribute("aria-pressed", String((i === 0) === doBanner)));
    editor.replaceChildren(...(doBanner ? partesDoBanner() : partesDaPolitica()));
    quadro.title = doBanner ? "Prévia do banner" : "Prévia da política de cookies";
    previa.replaceChildren(moldura("Prévia", quadro));
    quadro.src = doBanner ? "previa-banner.html" : "previa-politica.html";
  }

  function partesDoBanner() {
    return [
      el("p", {}, "O banner é o aviso de cookies que aparece quando alguém entra no site."),
      ...BANNER.map(campo).filter(Boolean),
      coresDosBotoes(),
      el("h2", {}, "Painel “Configurar”"),
      el("p", {}, "Quem clica em “Configurar” escolhe por tipo de cookie. Estas explicações também entram na política."),
      ...Object.entries(CATEGORIAS).map(([id, nome]) => campo([id, nome])).filter(Boolean),
    ];
  }
  function partesDaPolitica() {
    const marcas = (app.visao.politica.match(/<mark/g) ?? []).length;
    return [
      el("p", {}, "A política é a página que explica tudo com calma. As tabelas e os nomes vêm da auditoria e das suas respostas."),
      marcas ? el("p", { classe: "lembrete" },
        `Os trechos coloridos na prévia (${marcas}) ainda dependem de resposta. `,
        el("button", { type: "button", classe: "ligacao", aoClick: () => app.ir(2) }, "Ir para as perguntas")) : "",
      ...(comBanner ? [] : [campo(["categoria.necessario", CATEGORIAS["categoria.necessario"]])]),
      ...POLITICA.map(campo).filter(Boolean),
    ];
  }

  tela.replaceChildren(
    el("h1", {}, comBanner ? "Reveja os textos do banner e da política" : "Reveja os textos da política"),
    el("p", { classe: "abertura" }, "Os textos já vêm prontos, de um modelo fixo. O que você mudar aparece na prévia na mesma hora."),
    agora("leia a prévia e mude o que quiser. Se estiver bom, siga em frente."),
    el("p", { classe: "nota" }, "“Não exibir” só aparece nos textos de apoio. O que a lei ou o Guia da ANPD pede dá para reescrever, mas não para esconder."),
    comBanner ? "" : el("p", { classe: "lembrete" },
      `${semBanner(app)} Por isso, não há banner para montar.`),
    el("div", { classe: "duas-colunas textos" }, comBanner ? abas : "", previa, editor));
  desenhar();
}
