"""Conta os problemas da auditoria em linguagem comum.

Não muda nenhuma conclusão: só traduz os itens do checklist.
"""

from urllib.parse import urlsplit

from ..bloqueio import servicos
from ..fornecedores import buscar_dominio
from ..regras import Conclusao
from .ajustes import itens_da_auditoria
from .cliques import itens_do_robo
from .recursos import pertence

CORRIGIR, ANALISAR = "corrigir", "analisar"
GRAUS = {Conclusao.NAO_CONFORME: CORRIGIR, Conclusao.ATENCAO: ANALISAR}

PERGUNTAR = "Na próxima etapa, você confere a nossa sugestão ou diz para que serve."
SEGURAR = "O código vai segurar isso até a pessoa aceitar."
NOVO_BANNER = "O banner novo já vem com isso resolvido."
COMECAR_DESLIGADO = (
    "A ANPD recomenda que cookies que dependem de permissão comecem desligados. "
    "Aqui, eles entram antes da escolha."
)

# (item, grau): título, o que acontece, por que importa, o que será feito. {de} e {para} viram "do YouTube", "para o YouTube".
TEXTOS = {
    ("A1", CORRIGIR): (
        "Outras empresas gravam cookies sem perguntar",
        "Assim que a página abre, cookies {de} são gravados no aparelho de quem visita.",
        COMECAR_DESLIGADO, SEGURAR),
    ("A1", ANALISAR): (
        "Há cookies de outras empresas sem explicação",
        "Cookies {de} são gravados no aparelho de quem visita, e não sabemos ao certo para que servem.",
        "Sem saber a finalidade, não dá para dizer se o cookie pode ficar ligado.", PERGUNTAR),
    ("A2", CORRIGIR): (
        "Publicidade ou rede social já recebe dados da visita",
        "Assim que a página abre, dados da visita já vão {para}. A pessoa ainda não escolheu nada.",
        "Com esses dados, a empresa pode montar um perfil de interesses e mostrar anúncios. Para a ANPD, "
        "publicidade dificilmente dispensa a permissão da pessoa.", SEGURAR),
    ("A2", ANALISAR): (
        "Pode haver publicidade, mas falta confirmar",
        "Cookies {de} ainda não têm finalidade conhecida.",
        "Se servirem para publicidade, precisam da permissão da pessoa.", PERGUNTAR),
    ("A3", CORRIGIR): (
        "A contagem de visitas também alimenta publicidade",
        "Os dados da visita vão {para}, e há sinal de que também servem para anúncios.",
        "Contar visitas pode ser aceitável. Usar a visita do cidadão para anúncios é outra finalidade.", SEGURAR),
    ("A3", ANALISAR): (
        "Outra empresa conta as visitas do site",
        "Assim que a página abre, dados sobre o uso do site vão {para}.",
        "Isso não é irregular por si só. Depende da base legal, que é o motivo permitido pela lei. "
        "Quem define é o órgão.", SEGURAR + " Na próxima etapa, você confere a base legal que sugerimos."),
    ("A4", ANALISAR): (
        "O próprio site mede as visitas",
        "O site tem uma ferramenta de medição no endereço dele.",
        "Pode ser aceitável, se os números forem gerais, sem identificar ninguém, e se a pessoa puder se opor.",
        "Na próxima etapa, você decide se ela depende de permissão."),
    ("A6", ANALISAR): (
        "Outra empresa guarda informações no navegador",
        "Além dos cookies, dados {de} ficam guardados em outro espaço do navegador, que não vence sozinho.",
        "Se a informação identificar a pessoa, valem os mesmos cuidados dos cookies.",
        "Na próxima etapa, você informa para que serve. Isso entra na política."),
    ("B1", CORRIGIR): (
        "O site não avisa sobre os cookies",
        "Não encontramos nenhum aviso de cookies, mas o site usa cookies que não são necessários.",
        "Sem aviso, a pessoa não sabe o que acontece e não pode escolher.",
        "Vamos montar um banner, que é o aviso com os botões de escolha."),
    ("B1", ANALISAR): (
        "Não sabemos se o aviso de cookies aparece",
        "Não conseguimos confirmar se existe um aviso de cookies visível para quem visita.",
        "Se ele não aparece, a pessoa não pode escolher.",
        "Vamos montar um banner. Abra o site e confira se já existe outro, para não ficarem dois."),
    ("B2", CORRIGIR): (
        "O aviso não tem botão para rejeitar",
        "Quem visita o site pode aceitar, mas não encontra um botão para dizer não.",
        "Aceitar só vale como escolha quando rejeitar também é possível.", NOVO_BANNER),
    ("B3", ANALISAR): (
        "Aceitar e rejeitar podem não ter o mesmo destaque",
        "Os dois botões usam estilos diferentes no código do site.",
        "Um botão de rejeitar apagado ou escondido empurra a pessoa para o aceite.", NOVO_BANNER),
    ("B4", CORRIGIR): (
        "Não dá para escolher por tipo de cookie",
        "O aviso atual não oferece uma opção de configurar.",
        "A pessoa pode querer permitir a contagem de visitas e recusar a publicidade.", NOVO_BANNER),
    ("B11", CORRIGIR): (
        "O aviso trata continuar navegando como um “sim”",
        "O texto diz, em resumo, que quem continua no site concorda com os cookies.",
        "Pela LGPD, concordar exige uma ação clara. Só continuar navegando não vale.", NOVO_BANNER),
}
TEXTOS |= {  # o que o robô viu ao clicar
    ("B6", ANALISAR): (
        "A tela de configurar não deixa escolher",
        "Clicamos em configurar, e nenhum tipo de cookie pôde ser ligado ou desligado.",
        "Cada finalidade deve poder ter a sua própria escolha.", NOVO_BANNER),
    ("B7", CORRIGIR): (
        "Cookies opcionais já vêm ligados na tela de escolha",
        "Quem abre as configurações encontra tipos opcionais já marcados.",
        "Pelo Guia da ANPD, caixa já marcada não vale como permissão. Os opcionais devem começar desligados.", NOVO_BANNER),
    ("B8", ANALISAR): (
        "O aviso cobre a página até a pessoa escolher",
        "O aviso ocupa a tela e fica na frente do conteúdo.",
        "O Guia da ANPD recomenda não condicionar o acesso ao site a aceitar tudo.", NOVO_BANNER),
    ("C1", CORRIGIR): (
        "Cookies opcionais continuam depois de rejeitar",
        "Clicamos em rejeitar e abrimos a página de novo. Cookies opcionais continuavam no aparelho.",
        "O botão existe, mas não cumpre o que promete. Rejeitar precisa valer de verdade.", SEGURAR),
    ("C2", CORRIGIR): (
        "Outras empresas recebem dados mesmo depois de rejeitar",
        "Clicamos em rejeitar e abrimos a página de novo. Dados da visita ainda foram {para}.",
        "A pessoa disse não, e a visita dela foi informada do mesmo jeito.", SEGURAR),
    ("C2", ANALISAR): (
        "Um programa de rastreamento ainda carrega depois de rejeitar",
        "Clicamos em rejeitar e abrimos a página de novo. O programa {de} ainda carregou, mas não vimos envio de dados.",
        "Só baixar o programa já mostra o endereço IP da pessoa à empresa.", SEGURAR),
}
# O que falta na política: como dizer e de onde vem a exigência
NA_POLITICA = {
    "D2": ("o texto em português", ("Guia ANPD, p. 33: evitar política só em outro idioma",)),
    "D3": ("para que servem os cookies", ("LGPD, art. 9º, I", "Guia ANPD, p. 19 e 28")),
    "D4": ("por quanto tempo os dados ficam guardados", ("LGPD, art. 9º, II", "Guia ANPD, p. 19 e 28")),
    "D5": ("com quem os dados são compartilhados", ("LGPD, art. 9º, V", "Guia ANPD, p. 28")),
    "D7": ("os direitos da pessoa e como pedir", ("LGPD, art. 18", "Guia ANPD, p. 16 e 31")),
    "E1": ("a base legal dos cookies que não são necessários", ("LGPD, art. 23, I", "Guia ANPD, p. 20-21 e 24-27")),
}
PRECISA_INFORMAR = "Quem visita o site tem direito de saber, com facilidade, o que é feito com os dados."
SO_NECESSARIOS = "O aviso atual pode confundir: ele fala de escolha, mas não encontramos cookies que dependam dela."

CERTOS = {
    "A1": "Nenhuma outra empresa grava cookies opcionais logo na abertura.",
    "A2": "Não encontramos publicidade nem rede social ativa na abertura.",
    "A3": "Não encontramos outra empresa contando visitas.",
    "A4": "Não encontramos medição feita pelo próprio site.",
    "A6": "Nenhuma outra empresa guarda dados no navegador além dos cookies.",
    "B1": "O site tem um aviso de cookies.",
    "B2": "O aviso tem opção de rejeitar.",
    "B3": "Aceitar e rejeitar têm o mesmo destaque.",
    "B4": "O aviso deixa escolher por tipo de cookie.",
    "B11": "O texto do aviso não trata a navegação como um “sim”.",
    "B7": "Na tela de configurar, os tipos opcionais vêm desligados.",
    "B8": "O aviso não cobre a página: dá para navegar sem responder.",
    "C1": "Depois de rejeitar, só ficam cookies necessários.",
    "C2": "Depois de rejeitar, nenhuma outra empresa rastreia a visita.",
}


def contar_achados(auditoria: dict) -> dict:
    da_auditoria = itens_da_auditoria(auditoria)
    itens = {i["id"]: i for i in da_auditoria}
    do_robo = itens_do_robo(auditoria)
    problemas = [
        _problema(auditoria, itens, i) for i in [*da_auditoria, *filter(_vira_achado, do_robo)]
        if i["conclusao"] in GRAUS and not _repetido(i, itens)
    ]
    problemas += filter(None, [_da_politica(auditoria.get("politica_publicada"))])
    # Sem aviso, ou sem botão de rejeitar, os itens do banner não se aplicam: não é falha da visita.
    pagina_lida = itens["B1"]["conclusao"] != Conclusao.NAO_VERIFICADO if "B1" in itens else False
    problemas.sort(key=lambda p: p["grau"] != CORRIGIR)  # mantém a ordem do checklist em cada grupo
    return {
        "problemas": problemas,
        "certos": [certo(auditoria, i["id"]) for i in [*da_auditoria, *do_robo]
                   if i["conclusao"] == Conclusao.CONFORME and i["id"] in CERTOS],
        "sem_resposta": [i["titulo"] for i in auditoria["itens"]
                         if i["conclusao"] == Conclusao.NAO_VERIFICADO and not (pagina_lida and i["id"][0] == "B")],
    }


def _vira_achado(item: dict) -> bool:
    """Só o que o robô viu com clareza. O resto fica na lista de quesitos, para alguém conferir."""
    grau = GRAUS.get(item["conclusao"])
    return (item["id"], grau) in TEXTOS or item["id"][0] == "B" and (item["id"], CORRIGIR) in TEXTOS


def _da_politica(publicada: dict | None) -> dict | None:
    """Um ponto só, para analisar: a leitura é por regras fixas e pode não reconhecer o que está escrito de outro jeito."""
    if not publicada:
        return None
    problema = {"id": "politica", "grau": ANALISAR, "importa": PRECISA_INFORMAR, "detalhes": []}
    if not publicada["paginas"]:
        return problema | {
            "titulo": "Não achamos a política do site",
            "acontece": "Na página inicial, não vimos um link para uma política de privacidade ou de cookies.",
            "sera_feito": "Vamos montar o texto de uma política. Abra o site e confira se já existe outra."}
    faltam = {id_: r for id_, r in publicada["respostas"].items() if id_ in NA_POLITICA and r["resultado"] == CORRIGIR}
    if not faltam:
        return None
    lidas = [p["endereco"] for p in publicada["paginas"]]
    return problema | {
        "titulo": "A política publicada parece incompleta",
        "acontece": f"Lemos o que o site publica sobre privacidade e não achamos {juntar([NA_POLITICA[id_][0] for id_ in faltam])}.",
        "sera_feito": f"A política nova, que você monta aqui, já tem lugar para {'tudo isso' if len(faltam) > 1 else 'isso'}.",
        "detalhes": [{"item": id_, "justificativa": r["visto"], "evidencias": lidas, "fontes": NA_POLITICA[id_][1]}
                     for id_, r in faltam.items()]}


def certo(auditoria: dict, id_: str) -> str:
    if id_ == "B1" and not (auditoria.get("banner") or {}).get("encontrado"):
        return "O site não tem aviso de cookies, mas parece poder dispensá-lo."
    return CERTOS[id_]


def _repetido(item: dict, itens: dict) -> bool:
    """Os mesmos cookies de publicidade caem no A1 e no A2: para quem lê, é um problema só."""
    a2 = itens.get("A2")
    return (
        item["id"] == "A1" and a2 is not None
        and item["conclusao"] == a2["conclusao"] == Conclusao.NAO_CONFORME
        and set(item["evidencias"]) <= set(a2["evidencias"])
    )


def _problema(auditoria: dict, itens: dict, item: dict) -> dict:
    grau = GRAUS[item["conclusao"]]
    # Um item do banner em "atenção" é o mesmo problema, com ressalva.
    texto = TEXTOS.get((item["id"], grau)) or TEXTOS[(item["id"], CORRIGIR)]
    titulo, acontece, importa, sera_feito = texto
    if grau == ANALISAR and (item["id"], ANALISAR) not in TEXTOS:
        importa = SO_NECESSARIOS
    tecnicos = [item] + ([itens["A1"]] if item["id"] == "A2" and "A1" in itens and _repetido(itens["A1"], itens) else [])
    return {
        "id": item["id"], "grau": grau, "titulo": titulo,
        "acontece": item.get("acontece") or _frase(acontece, quem(auditoria, item["evidencias"])),
        "importa": importa, "sera_feito": sera_feito,
        "detalhes": [
            {
                "item": f"{t['id']}. {t['titulo']}", "justificativa": t["justificativa"],
                "evidencias": t["evidencias"], "fontes": t["base_legal"],
            }
            for t in tecnicos
        ],
    }


def _frase(modelo: str, nomes: list[str]) -> str:
    if len(nomes) > 3:
        nomes = [*nomes[:3], f"outras {len(nomes) - 3} empresas" if len(nomes) > 4 else "outra empresa"]
    nomes = nomes or ["outra empresa"]
    return modelo.replace("{de}", juntar([com_artigo("de", n) for n in nomes])).replace(
        "{para}", juntar([com_artigo("para", n) for n in nomes]))


def juntar(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]


def com_artigo(preposicao: str, nome: str) -> str:
    """"do YouTube", "para o YouTube". Só os serviços da lista levam artigo: o resto é nome de empresa."""
    if nome == "este site":
        return "deste site" if preposicao == "de" else f"{preposicao} este site"
    if nome not in {s["nome"] for s in servicos()}:
        return f"{preposicao} {nome}"
    artigo = "os" if nome.startswith("Anúncios") else "o"
    return f"d{artigo} {nome}" if preposicao == "de" else f"{preposicao} {artigo} {nome}"


def quem(auditoria: dict, evidencias: list[str]) -> list[str]:
    """Nomes que a pessoa reconhece, na ordem em que aparecem: "YouTube", não "www.youtube.com"."""
    nomes = []
    for e in evidencias:
        host = _host_da_evidencia(auditoria, e)
        if host and (nome := nome_do_host(host)) not in nomes:
            nomes.append(nome)
    return nomes


def nome_do_host(host: str) -> str:
    for s in servicos():
        if any(pertence(host, d) for d in s["dominios"]) and "googletagmanager.com" not in s["dominios"]:
            return s["nome"]
    if pertence(host, "googletagmanager.com"):
        return "Google Analytics"
    return (buscar_dominio(host) or {}).get("empresa") or host


def _host_da_evidencia(auditoria: dict, evidencia: str) -> str | None:
    """As evidências vêm como "cookie (domínio)", endereço completo ou só o domínio."""
    if evidencia.startswith(("http://", "https://")):
        return urlsplit(evidencia).hostname
    if evidencia.endswith(")") and " (" in evidencia:
        nome, dentro = evidencia[:-1].rsplit(" (", 1)
        if dentro.startswith(("http://", "https://")):
            return urlsplit(dentro).hostname
        for c in auditoria["cookies"]:
            if c["nome"] == nome and c["dominio"] == dentro:
                return urlsplit(c["origem"] or "").hostname or dentro
        return dentro if "." in dentro else None
    return evidencia
