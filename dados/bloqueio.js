(() => {
  "use strict";
  const CONFIG = @@CONFIG@@;
  const MARCA = "data-cookies-src"; // endereço guardado até a pessoa permitir
  const SELETOR = "script, iframe, img, link[rel~=stylesheet], link[" + MARCA + "]";
  const avisos = [];
  const retidos = new Map(); // elemento -> { url, servico }
  let escolha = lerEscolha();

  function lerEscolha() {
    const par = document.cookie.split("; ").find((c) => c.startsWith(CONFIG.cookie + "="));
    try {
      const guardada = par && JSON.parse(decodeURIComponent(par.slice(CONFIG.cookie.length + 1)));
      // Se o uso dos dados mudou, a escolha antiga não vale: o banner pergunta de novo.
      return guardada && (!CONFIG.versao || guardada.versao === CONFIG.versao) ? guardada : {};
    } catch { return {}; }
  }
  // Sem escolha registrada, nada opcional é permitido.
  function permitida(categoria) {
    if (categoria === "todas") return CONFIG.categorias.length > 0 && CONFIG.categorias.every((c) => escolha[c] === true);
    return escolha[categoria] === true;
  }
  const pertence = (host, dominio) => host === dominio || host.endsWith("." + dominio);

  const atributoDe = (elemento) => elemento instanceof HTMLLinkElement ? "href" : "src";

  function lerEndereco(endereco) {
    try {
      const url = new URL(endereco, document.baseURI);
      return /^https?:$/.test(url.protocol) ? url : null;
    } catch { return null; }
  }
  const proprio = (url) =>
    url.hostname === location.hostname || Boolean(CONFIG.dominio && pertence(url.hostname, CONFIG.dominio));
  function reconhecer(url) {
    return CONFIG.servicos.find((s) =>
      s.dominios.some((d) => pertence(url.hostname, d)) &&
      (!s.caminho || url.pathname.startsWith(s.caminho)) &&
      (!s.id || new RegExp(s.id).test(url.searchParams.get("id") || "")));
  }
  // Endereço necessário: "host" ou "host/caminho", quando o mesmo host serve para várias coisas.
  const liberado = (url) => CONFIG.liberados.some((endereco) => {
    const [host, ...caminho] = endereco.split("/");
    return pertence(url.hostname, host) && url.pathname.startsWith("/" + caminho.join("/"));
  });
  function avisar(tipo, host, texto) {
    if (avisos.some((a) => a.tipo === tipo && a.host === host)) return;
    avisos.push({ tipo, host, texto });
    console.warn("[Bloqueio de cookies] " + texto);
  }
  // Devolve o serviço a segurar agora, ou null para deixar passar.
  function deveSegurar(endereco) {
    const url = lerEndereco(endereco);
    if (!url) return null;
    // A lista vem antes: a medição do próprio site também pode depender da escolha.
    const servico = reconhecer(url);
    if (servico) return permitida(servico.categoria) ? null : servico;
    if (!proprio(url) && !liberado(url)) {
      avisar("nao-reconhecido", url.hostname,
        url.hostname + " não está na lista e foi liberado. Classifique este endereço e gere o código de novo.");
    }
    return null;
  }

  // Recursos criados por outros scripts: o endereço é conferido antes de o navegador usá-lo.
  const atribuir = Element.prototype.setAttribute;
  const origem = new Map();
  for (const classe of [HTMLScriptElement, HTMLIFrameElement, HTMLImageElement, HTMLLinkElement]) {
    const atributo = classe === HTMLLinkElement ? "href" : "src";
    const original = Object.getOwnPropertyDescriptor(classe.prototype, atributo);
    origem.set(classe, original);
    Object.defineProperty(classe.prototype, atributo, {
      ...original,
      set(valor) {
        const servico = deveSegurar(String(valor));
        if (servico) segurar(this, String(valor), servico);
        else { retidos.delete(this); original.set.call(this, valor); }
      },
    });
  }
  Element.prototype.setAttribute = function (nome, valor) {
    const atributo = atributoDe(this);
    if (String(nome).toLowerCase() === atributo && [...origem.keys()].some((c) => this instanceof c)) this[atributo] = valor;
    else atribuir.call(this, nome, valor);
  };

  function segurar(elemento, url, servico) {
    retidos.set(elemento, { url, servico });
    if (elemento instanceof HTMLIFrameElement && elemento.isConnected) mostrarEspaco(elemento, url, servico);
  }
  function liberar() {
    for (const [elemento, { url, servico }] of [...retidos]) {
      if (!permitida(servico.categoria)) continue;
      retidos.delete(elemento);
      tirarEspaco(elemento);
      elemento.removeAttribute(MARCA);
      elemento[atributoDe(elemento)] = url;
    }
  }

  // No lugar do vídeo, um aviso com as saídas para quem não quer permitir.
  const espacos = new Map();
  function mostrarEspaco(iframe, url, servico) {
    if (espacos.has(iframe)) return;
    const caixa = document.createElement("div");
    caixa.className = "bc-espaco";
    caixa.style.cssText = "border:1px solid #52606d;padding:1rem;max-width:40rem;background:#f1f5f9;color:#1f2933";
    const texto = document.createElement("p");
    texto.textContent = "Este conteúdo vem de outra empresa (" + servico.nome + ") e só aparece com a sua permissão.";
    const botao = document.createElement("button");
    botao.type = "button";
    botao.textContent = "Escolher cookies";
    botao.style.cssText = "min-height:44px;padding:.5rem 1rem;font:inherit";
    botao.addEventListener("click", () => document.getElementById("bc-reabrir")?.click());
    caixa.append(texto, botao);
    const video = /youtube(?:-nocookie)?\.com\/embed\/([\w-]+)/.exec(url);
    if (video) {
      const link = document.createElement("a");
      link.href = "https://www.youtube.com/watch?v=" + video[1];
      link.textContent = "Ver no site do YouTube";
      link.rel = "noreferrer";
      link.style.marginLeft = "1rem";
      caixa.append(link);
    }
    espacos.set(iframe, { caixa, display: iframe.style.display });
    iframe.style.display = "none";
    iframe.before(caixa);
  }
  function tirarEspaco(iframe) {
    const espaco = espacos.get(iframe);
    if (!espaco) return;
    espaco.caixa.remove();
    iframe.style.display = espaco.display;
    espacos.delete(iframe);
  }

  // Recursos escritos no HTML da página.
  function examinar(elemento) {
    const atributo = atributoDe(elemento);
    const guardado = elemento.getAttribute(MARCA);
    if (guardado !== null) {
      if (retidos.has(elemento) || elemento.hasAttribute(atributo)) return;
      // O src passa pela conferência acima. Um iframe ainda em criação ignora o endereço: espera-se a vez dele.
      const url = lerEndereco(guardado);
      const servico = url && reconhecer(url);
      if (elemento instanceof HTMLIFrameElement && !(servico && !permitida(servico.categoria))) {
        setTimeout(() => { if (!elemento.hasAttribute("src")) elemento.src = guardado; });
      } else elemento[atributo] = guardado;
      return;
    }
    if (retidos.has(elemento)) {
      if (elemento instanceof HTMLIFrameElement) mostrarEspaco(elemento, retidos.get(elemento).url, retidos.get(elemento).servico);
      return;
    }
    const endereco = elemento.getAttribute(atributo);
    const servico = endereco && deveSegurar(endereco);
    if (!servico) return;
    avisar("tarde-demais", new URL(endereco, document.baseURI).hostname,
      servico.nome + " está escrito direto na página. O navegador pode ter buscado o arquivo antes do bloqueio: " +
      "troque " + atributo + " por " + MARCA + ".");
    if (elemento instanceof HTMLScriptElement) elemento.type = "text/bloqueado";
    elemento.removeAttribute(atributo);
    segurar(elemento, endereco, servico);
  }
  new MutationObserver((mudancas) => {
    for (const { addedNodes } of mudancas) for (const no of addedNodes) {
      if (no.nodeType !== Node.ELEMENT_NODE) continue;
      if (no.matches(SELETOR)) examinar(no);
      no.querySelectorAll(SELETOR).forEach(examinar);
    }
  }).observe(document, { childList: true, subtree: true });

  // Cookies do próprio endereço que ficaram de um serviço não permitido.
  function apagarCookies() {
    const padroes = CONFIG.servicos.filter((s) => !permitida(s.categoria)).flatMap((s) => s.cookies);
    const combina = (nome) => padroes.some((p) => p.endsWith("*") ? nome.startsWith(p.slice(0, -1)) : nome === p);
    const partes = location.hostname.split(".");
    const dominios = ["", ...partes.map((_, i) => "; Domain=" + partes.slice(i).join("."))];
    for (const nome of document.cookie.split("; ").map((c) => c.split("=")[0])) {
      if (combina(nome)) for (const d of dominios) document.cookie = nome + "=; Max-Age=0; Path=/" + d;
    }
  }

  document.addEventListener("consentimento-cookies", (e) => {
    escolha = { ...e.detail };
    apagarCookies();
    liberar();
  });
  apagarCookies();
  window.bloqueioCookies = {
    avisos,
    retidos: () => [...retidos.values()].map((r) => r.servico.nome),
  };
})();
