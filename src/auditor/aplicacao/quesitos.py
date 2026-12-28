"""Os 21 quesitos da aplicação e o que foi visto em cada um.

A pesquisa usa os 31 do checklist. Aqui ficam só os que dão para verificar de forma objetiva
(decisões da Sabrina, 19/12/2026). Os outros viram dados da política nova ou entram em
"o que a ferramenta não avalia".

Não muda nenhuma conclusão da auditoria, de onde vêm os blocos A e B. O que exige clique vem
do robô, e o que está na política vem da leitura dela: os dois como sugestão, com a foto ou o trecho.
"""

import re
from dataclasses import dataclass
from textwrap import shorten

from ..politicas import _simples
from ..regras import Conclusao
from ..robo import RECARGA
from .achados import ANALISAR, CERTOS, CORRIGIR, TEXTOS, certo, juntar, quem
from .ajustes import itens_da_auditoria
from .cliques import A_CONFIGURACAO, A_ENTRADA, MUDOU, RECARREGADO, RECUSADO, itens_do_robo
from .politica_publicada import juntar_respostas

CERTO, NAO_SE_APLICA = "certo", "nao_se_aplica"
# Só aqui dentro: quando a ferramenta não conseguiu ver, a pessoa lê "Analisar. Não deu para testar."
A_MAO, SEM_RESPOSTA = "a_mao", "sem_resposta"
RESULTADOS = {
    Conclusao.CONFORME: CERTO, Conclusao.NAO_CONFORME: CORRIGIR, Conclusao.ATENCAO: ANALISAR,
    Conclusao.NAO_VERIFICADO: SEM_RESPOSTA,
}
AO_ABRIR, BANNER = "Ao abrir a página, antes de qualquer escolha", "O banner que o site tem hoje"
RECUSA, POLITICA = "Depois que a pessoa rejeita", "A política publicada"
GRUPOS = {"A": AO_ABRIR, "B": BANNER, "C": RECUSA, "D": POLITICA}
ORDEM = (AO_ABRIR, BANNER, RECUSA, POLITICA)

PERGUNTAS = {
    "A1": "Outras empresas gravam cookies não necessários?", "A2": "Há publicidade ou rede social ativa?",
    "A3": "Outra empresa conta as visitas?", "A4": "O próprio site conta as visitas?",
    "A6": "Outra empresa guarda informações fora dos cookies?",
    "B1": "Existe um banner de cookies?", "B2": "Dá para rejeitar logo na primeira tela do banner?",
    "B3": "Rejeitar tem o mesmo destaque que aceitar?", "B4": "Dá para configurar a escolha?",
    "B11": "O texto trata continuar navegando como um “sim”?",
}
DO_ROBO = {
    "B5": "As categorias têm descrição?", "B6": "Dá para escolher por finalidade?",
    "B7": "As caixas dos opcionais vêm desmarcadas?", "B8": "Dá para usar o site sem aceitar tudo?",
    "B9": "Dá para mudar de ideia depois?", "B10": "O banner evita opções demais?",
    "C1": "Os cookies não necessários param?", "C2": "Os rastreadores de outras empresas param?",
}
DA_POLITICA = {
    "D1": "Existe uma política, ela fala de cookies e está em português?", "D4": "Ela diz por quanto tempo os dados ficam guardados?",
    "D5": "Ela cita as empresas e os cookies que o site usa?",
}
CODIGOS = {"D1": "D1 e D2", "D5": "D5 e D9"}  # quesitos do checklist que aqui são um só
# O que depende de julgamento. Fica para o encarregado ou o jurídico.
NAO_AVALIA = (
    ("Se a finalidade de cada cookie está clara", "A política nova já descreve cada uma, e você confere."),
    ("Se a base legal declarada serve", "Vira pergunta na próxima etapa."),
    ("Se a lista de direitos está completa", "A política nova já traz os direitos e o canal de pedidos."),
    ("Se a política ensina a bloquear cookies no navegador", "A política nova já explica como fazer."),
    ("Se a descrição das categorias é clara", "A ferramenta só vê se existe uma descrição."),
)
FORMA_INDEFINIDA = "indefinida pelo código"  # texto de regras_banner.py
OLHE, NAO_TESTADO = "Abra o site e olhe.", "Não deu para testar."
SEM_AVISO, SEM_REJEITAR = "O site não tem banner de cookies.", "O banner não tem botão de rejeitar."
SO_ACEITAR = (
    "O banner não tem botão de rejeitar, e a ferramenta nunca clica em “Aceitar”. Aceite no seu navegador, abra a página "
    "de novo e procure um jeito de mudar a escolha."
)
# Questão 60, decidida pela Sabrina em 18/12/2026: no aviso só com "Aceitar", a ferramenta não clica em nada.
NEM_REJEITAR_NEM_PAINEL = (
    "O banner não tem botão de rejeitar. Em sites assim, quase nunca dá para mudar de ideia depois. Para conferir, aceite "
    "no seu navegador, abra a página de novo e procure."
)
# Questão 61, decidida em 19/12/2026: o B10 depende do tipo de lista, e não do número de opções.
# O Guia da ANPD recomenda agrupar os cookies em categorias e evitar lista que canse. O tipo precisa abrir o nome:
# "Analytics" é um tipo; "Google Analytics" é um serviço.
NOME_DE_TIPO = re.compile(
    r"^\W*((cookies?|tecnologias?|de|do|da|para|nao|estritamente)\W+)*(necessari|requerid|obrigatori|essencia|tecnic|funciona|preferencia"
    r"|analitic|analytics|estatistic|desempenho|performance|medicao|marketing|publici|anuncio|propaganda|personaliza|segmenta"
    r"|redes sociais|midias? socia|terceiros|rastrea|seguranca|nao classificad|outros)")
# Quando o robô não responde: começo da explicação dele, o que a pessoa lê e o resultado
SEM_RESPOSTA_DO_ROBO = (
    ("Outro aviso cobre", "Outro aviso do site cobre a página. Feche esse aviso e olhe.", A_MAO),
    ("Nenhum botão", f"Não achamos o botão na tela. {OLHE}", A_MAO),
    ("O robô não reconheceu", "Clicamos em configurar, mas não reconhecemos as opções. Veja a foto ou abra o site.", A_MAO),
    ("O banner voltou", "Rejeitamos e abrimos a página de novo, e o banner voltou: a recusa pode não ter sido guardada.", ANALISAR),
    ("Só apareceram", "Só apareceram tipos necessários.", NAO_SE_APLICA),
    ("Não achamos o botão de salvar", f"Sem “Rejeitar”, abrimos o painel, mas não achamos como salvar a escolha. {OLHE}", A_MAO),
    ("Não conseguimos desmarcar", f"Sem “Rejeitar”, abrimos o painel, mas não conseguimos desligar tudo o que é opcional. {OLHE}",
     A_MAO),
)
FOTOS = {
    **dict.fromkeys(("B1", "B2", "B3", "B8", "B11"), (A_ENTRADA,)),
    **dict.fromkeys(("B4", "B5", "B6", "B7", "B10"), (A_CONFIGURACAO,)),
    "B9": (RECARREGADO, MUDOU), "C1": (RECUSADO, RECARREGADO), "C2": (RECUSADO, RECARREGADO),
}


@dataclass(frozen=True)
class Aviso:
    """O que se sabe do aviso, juntando o código da página e a tela que o robô viu. existe=None: não dá para dizer."""

    existe: bool | None
    rejeitar: bool = False
    configurar: bool = False
    so_na_tela: bool = False


def listar_quesitos(auditoria: dict) -> list[dict]:
    aviso, robo = _aviso(auditoria), auditoria.get("robo") or {}
    linhas = [_ajustar(_da_auditoria(auditoria, i), aviso, robo) for i in itens_da_auditoria(auditoria) if i["id"] in PERGUNTAS]
    do_robo = {i["id"]: i for i in itens_do_robo(auditoria)}
    linhas += [_do_robo(auditoria, id_, do_robo.get(id_), aviso, robo) for id_ in DO_ROBO]
    linhas += _da_politica(auditoria)
    tem = (robo.get("fotos") or {}).get("nomes") or []
    for linha in linhas:
        if linha["resultado"] in (A_MAO, SEM_RESPOSTA):  # a falha foi da ferramenta, e não do site
            linha |= {"resultado": ANALISAR, "nao_testado": True, "visto": f"{NAO_TESTADO} {linha['visto']}"}
        if linha["resultado"] != NAO_SE_APLICA:
            linha["fotos"] = [nome for nome in FOTOS.get(linha["id"], ()) if nome in tem]
    return sorted(linhas, key=lambda x: (ORDEM.index(x["grupo"]), x["id"][0], int(x["id"][1:])))


def _linha(id_: str, pergunta: str, visto: str, resultado: str, onde: str = "", evidencias: list | None = None,
           sugestao: bool = False, trechos: list | None = None) -> dict:
    """sugestao: veio do robô ou da leitura da política, e alguém precisa conferir."""
    return {"grupo": GRUPOS[id_[0]], "id": id_, "codigo": CODIGOS.get(id_, id_), "pergunta": pergunta, "visto": visto,
            "resultado": resultado, "nao_testado": False, "onde": onde,
            "evidencias": evidencias or [], "fotos": [], "trechos": trechos or [], "sugestao": sugestao}


def _da_auditoria(auditoria: dict, item: dict) -> dict:
    id_, resultado = item["id"], RESULTADOS[item["conclusao"]]
    visto = item["justificativa"] if item.get("sugestao") else _visto(auditoria, item, resultado)
    return _linha(id_, PERGUNTAS[id_], visto, resultado, evidencias=item["evidencias"], sugestao=bool(item.get("sugestao")))


def _visto(auditoria: dict, item: dict, resultado: str) -> str:
    id_ = item["id"]
    if resultado == SEM_RESPOSTA:
        return "A visita não trouxe essa informação."
    if resultado == CERTO:
        return certo(auditoria, id_) if id_ in CERTOS else item["justificativa"]
    titulo = (TEXTOS.get((id_, resultado)) or TEXTOS.get((id_, CORRIGIR)) or (item["justificativa"],))[0]
    nomes = quem(auditoria, item["evidencias"]) if id_[0] == "A" else []
    return f"{titulo}: {_enumerar(nomes)}." if nomes else f"{titulo}."


def _enumerar(nomes: list[str]) -> str:
    return ", ".join(nomes[:4]) + (f" e mais {len(nomes) - 4}" if len(nomes) > 4 else "")


# O aviso e os cliques


def _aviso(auditoria: dict) -> Aviso:
    itens = {i["id"]: i["conclusao"] for i in auditoria["itens"]}
    robo = auditoria.get("robo") or {}
    botoes = robo.get("botoes")  # None: o robô não chegou a olhar
    rejeitar = itens.get("B2") == Conclusao.CONFORME or "recusar" in (botoes or {})
    configurar = (itens.get("B4") == Conclusao.CONFORME or "configurar" in (botoes or {})) and "abriu_outra_pagina" not in robo
    if itens.get("B0") == Conclusao.DESCRITIVO:
        return Aviso(True, rejeitar, configurar)
    if botoes:
        return Aviso(True, rejeitar, configurar, so_na_tela=True)
    if botoes is not None or itens.get("B1") in (Conclusao.CONFORME, Conclusao.NAO_CONFORME):
        return Aviso(False)
    return Aviso(None)


def _ajustar(linha: dict, aviso: Aviso, robo: dict) -> dict:
    """Junta à resposta da auditoria o que só a tela mostra."""
    id_, botoes = linha["id"], robo.get("botoes") or {}

    def trocar(visto: str, resultado: str, sugestao: bool = True) -> dict:
        return linha | {"visto": visto, "resultado": resultado, "sugestao": sugestao}

    if id_[0] != "B" or linha["sugestao"] and aviso.existe is not False:  # já vem da tela ou do texto do aviso
        return linha
    if id_ == "B1":
        if not aviso.so_na_tela:
            return linha
        quando = ", mas só quando abrimos a página pela segunda vez" if robo.get("aviso") == RECARGA else ", mas não está no código da página"
        return trocar(f"O banner apareceu na tela{quando}. Confira na foto.", ANALISAR)
    if aviso.existe is False:
        return trocar(SEM_AVISO, NAO_SE_APLICA, False)
    if id_ == "B3" and linha["resultado"] == SEM_RESPOSTA and aviso.existe and not aviso.so_na_tela and not aviso.rejeitar:
        return trocar(SEM_REJEITAR, NAO_SE_APLICA, False)
    if id_ in ("B2", "B4"):
        achado = botoes.get("recusar" if id_ == "B2" else "configurar")
        if id_ == "B4" and "abriu_outra_pagina" in robo:
            return trocar(f"O botão “{achado[0]}” abriu outra página, e não uma tela de escolha.", ANALISAR)
        if achado and linha["resultado"] != CERTO:
            return trocar(f"Na tela, há o botão “{achado[0]}”. Confira na foto.", ANALISAR)
        if aviso.so_na_tela:
            return trocar(f"{TEXTOS[id_, CORRIGIR][0]}.", CORRIGIR)
    if aviso.so_na_tela:
        return trocar("Veja na foto ou abra o site.", A_MAO, False)
    return linha


def _do_robo(auditoria: dict, id_: str, item: dict | None, aviso: Aviso, robo: dict) -> dict:
    def linha(visto: str, resultado: str, evidencias: list | None = None, sugestao: bool = False) -> dict:
        return _linha(id_, DO_ROBO[id_], visto, resultado, evidencias=evidencias, sugestao=sugestao)

    if aviso.existe is False:
        return linha(SEM_AVISO, NAO_SE_APLICA)
    if aviso.existe:
        if id_ in ("B5", "B6", "B7", "B10") and not aviso.configurar:
            return linha("O banner não tem tela de configurar.", NAO_SE_APLICA)
        tentou_o_painel = "pelo_painel" in robo or "painel" in robo  # sem "Rejeitar", o robô recusou pelo painel
        if id_ in ("C1", "C2") and not aviso.rejeitar and not tentou_o_painel:
            return linha(SEM_REJEITAR, NAO_SE_APLICA)
        if id_ == "B9" and not aviso.rejeitar and not tentou_o_painel:
            return linha(SO_ACEITAR, A_MAO) if aviso.configurar else linha(NEM_REJEITAR_NEM_PAINEL, ANALISAR, sugestao=True)
    if item is None:
        return linha(" ".join(filter(None, (robo.get("erro"), OLHE))), A_MAO)
    if item["conclusao"] == Conclusao.NAO_VERIFICADO and not (id_ == "B5" and item["evidencias"]):
        for comeco, visto, resultado in SEM_RESPOSTA_DO_ROBO:
            if item["justificativa"].startswith(comeco):
                return linha(visto, resultado, sugestao=resultado == ANALISAR)
        return linha(f"O teste dos botões não terminou. {OLHE}", A_MAO)
    visto, resultado = _resposta_do_robo(auditoria, item)
    if id_ in ("B9", "C1", "C2") and "pelo_painel" in robo:
        visto = f"{_pelo_painel(robo['pelo_painel'])} {visto}"
    return linha(visto, resultado, [e for e in item["evidencias"] if e], sugestao=True)


def _pelo_painel(desmarcadas: list[str]) -> str:
    if desmarcadas:
        nomes = [shorten(n, 45, placeholder="…") for n in desmarcadas]
        return f"Sem “Rejeitar” no banner, recusamos pelo painel: desligamos {juntar(nomes)} e salvamos."
    return "Sem “Rejeitar” no banner, recusamos pelo painel."


def _resposta_do_robo(auditoria: dict, item: dict) -> tuple[str, str]:
    id_, resultado, evidencias = item["id"], RESULTADOS.get(item["conclusao"]), item["evidencias"]  # o B10 só descreve
    if id_ == "B5":  # só diz se existe uma descrição. Se ela é clara, quem diz é uma pessoa
        opcoes = auditoria["robo"].get("opcoes") or []
        explicados = sum(_tem_explicacao(o) for o in opcoes)
        # Recolhida, a explicação existe, mas a pessoa precisa clicar para ler. A foto mostra tudo aberto.
        recolhida = " Parte estava recolhida: abrimos para ler." if auditoria["robo"].get("explicacoes_abertas") else ""
        if opcoes and explicados == len(opcoes):
            return f"Cada categoria tem uma descrição.{recolhida}", CERTO
        if explicados:
            return f"Algumas categorias têm descrição; outras, só o nome.{recolhida}", ANALISAR
        if recolhida:
            return "Só lemos os nomes das categorias. Abrimos o que estava recolhido: veja na foto se há descrição.", ANALISAR
        return "Só vimos os nomes das categorias, sem descrição. Pode haver texto recolhido: confira no site.", ANALISAR
    if id_ == "B9":
        mudar = auditoria["robo"].get("mudar")
        cliques = juntar([f"“{e}”" for e in evidencias]) if evidencias else ""
        # Risco aceito pela Sabrina em 19/12/2026: uma opção quase escondida também sai "Certo".
        if mudar and mudar["reabriu"]:
            ordem = ", nessa ordem," if len(evidencias) > 1 else ""
            return f"Depois de recusar, clicamos em {cliques}{ordem} e a escolha abriu de novo.", CERTO
        if mudar and mudar.get("coberto"):
            return f"Achamos {cliques}, mas outra janela do site cobria e não deu para clicar. Feche essa janela no site e confira.", ANALISAR
        if mudar and evidencias:
            return f"Clicamos em {cliques}, mas a escolha não abriu de novo. Procure no site antes de concluir.", ANALISAR
        if resultado == CERTO:  # análise feita antes de o robô clicar para testar
            return f"Isto parece reabrir a escolha: {_enumerar(evidencias)}. Confira se funciona e se é fácil de ver.", ANALISAR
        return "Não achamos um jeito de mudar a escolha depois. Procure no site antes de concluir.", ANALISAR
    if id_ == "B10":
        return _tipo_de_lista(auditoria, [e.rsplit(": ", 1)[0] for e in evidencias])  # "Nome: desligada"
    nomes = quem(auditoria, evidencias) if id_ == "C2" else [shorten(e.split(" (")[0], 45, placeholder="…") for e in evidencias]
    return {
        ("B6", CERTO): "Dá para ligar e desligar cada tipo de cookie.",
        ("B6", ANALISAR): "Nenhum tipo pode ser ligado ou desligado.",
        ("B7", CERTO): "Os tipos opcionais vêm desligados.",
        ("B7", CORRIGIR): f"Já vem ligado: {_enumerar(nomes)}.".replace("….", "…"),
        ("B7", ANALISAR): f"Já vem ligado: {_enumerar(nomes)}. Mas não achamos cookies que dependam de escolha.",
        ("B8", CERTO): CERTOS["B8"],
        ("B8", ANALISAR): "O banner cobre a página até a escolha. Veja se dá para usar o site sem aceitar tudo.",
        ("C1", CERTO): CERTOS["C1"],
        ("C1", CORRIGIR): f"Continuam depois de rejeitar: {_enumerar(nomes)}.",
        ("C1", ANALISAR): f"Ficaram cookies que não conhecemos: {_enumerar(nomes)}. Veja para que servem.",
        ("C2", CERTO): CERTOS["C2"],
        ("C2", CORRIGIR): f"Ainda recebem dados: {_enumerar(nomes)}.",
        ("C2", ANALISAR): f"O programa ainda carrega, mas não vimos envio de dados: {_enumerar(nomes)}.",
    }[id_, resultado], resultado


def _tipo_de_lista(auditoria: dict, nomes: list[str]) -> tuple[str, str]:
    """Uma caixa para cada tipo, ou para cada cookie? O nome da caixa é a única pista. Na dúvida, uma pessoa olha."""
    total, gravados = len(nomes), {c["nome"] for c in auditoria["cookies"]}

    def e_cookie(nome: str) -> bool:  # "_ga*", "avisosPortal" entre aspas ou um cookie visto nesta visita
        primeiro = (nome.split() or [""])[0].strip("\"'“”‘’:;,()")
        return "_" in primeiro or "*" in primeiro or not NOME_DE_TIPO.search(_simples(nome)) and (
            nome[:1] in ("\"", "'", "“", "‘") or primeiro in gravados)

    cookies = sum(map(e_cookie, nomes))
    tipos = sum(bool(NOME_DE_TIPO.search(_simples(n))) and not e_cookie(n) for n in nomes)
    quantas = "Há 1 opção" if total == 1 else f"São {total} opções"
    if tipos == total:
        return f"{quantas}, {'para um' if total == 1 else 'uma para cada'} tipo de cookie.", CERTO
    if cookies == total:
        return (f"{quantas}, {'para um cookie só' if total == 1 else 'uma para cada cookie'}. O Guia da ANPD recomenda agrupar os "
                "cookies por tipo, para a lista não cansar."), ANALISAR
    if cookies:
        return (f"{quantas}, e pelo menos {cookies} {'é um cookie avulso' if cookies == 1 else 'são cookies avulsos'}, e não "
                f"{'um tipo' if cookies == 1 else 'tipos'}. Veja se dá para decidir só pelos tipos."), ANALISAR
    return f"{quantas}, e não deu para saber se {'ela' if total == 1 else 'cada uma'} é um tipo de cookie. Confira na foto.", ANALISAR


def _tem_explicacao(opcao: dict) -> bool:
    """O nome de um tipo é curto. Às vezes a explicação vem junto, no mesmo rótulo."""
    palavras, do_nome = len(opcao["texto"].split()), len(opcao["nome"].split())
    return palavras >= min(do_nome + 3, 8)


# A política publicada


def _da_politica(auditoria: dict) -> list[dict]:
    do_site, publicada = auditoria.get("do_site"), auditoria.get("politica_publicada") or {}
    if do_site is None:  # análise feita antes de a ferramenta procurar isso
        return [_linha(id_, pergunta, OLHE, A_MAO) for id_, pergunta in DA_POLITICA.items()]
    respostas, paginas = juntar_respostas(publicada), publicada.get("paginas") or []
    linhas = []
    for id_, pergunta in DA_POLITICA.items():
        r = respostas.get(id_)
        if id_ == "D1" and publicada and not paginas:
            linhas.append(_linha(id_, pergunta, "Não achamos um link para ela na página inicial.", ANALISAR, sugestao=True))
        elif not r:
            linhas.append(_linha(id_, pergunta, OLHE, A_MAO))
        else:
            # Sem trecho para mostrar, vai o link da página: é nela que se confere a falta.
            onde = "" if r["trechos"] or r["resultado"] == NAO_SE_APLICA or not paginas else paginas[0]["endereco"]
            linhas.append(_linha(id_, pergunta, r["visto"], r["resultado"], onde, [f"Falta: {nome}" for nome in r["faltam"]],
                                 r["resultado"] not in (A_MAO, NAO_SE_APLICA), r["trechos"]))
    return linhas


# O que não é quesito: resumo do aviso e dados para a política nova


def resumir_aviso(auditoria: dict) -> str:
    """Que escolha o aviso de hoje oferece (o B0 da pesquisa). Só descreve."""
    aviso = _aviso(auditoria)
    if aviso.existe is False:
        return SEM_AVISO
    b0 = next((i for i in auditoria["itens"] if i["id"] == "B0" and i["conclusao"] == Conclusao.DESCRITIVO), None)
    forma = re.match(r"Forma provável: (.+?)\.", b0["justificativa"]) if b0 else None
    if forma and forma[1] != FORMA_INDEFINIDA:
        return f"Tipo de escolha: {forma[1].split(' (')[0]}."
    botoes = (auditoria.get("robo") or {}).get("botoes") or {}
    vistos = [nome for acao, nome in (("aceitar", "aceitar"), ("recusar", "rejeitar"), ("configurar", "configurar")) if acao in botoes]
    return f"Botões vistos na tela: {juntar(vistos)}." if vistos else "Não deu para dizer que escolha ele oferece."


def dados_da_politica(auditoria: dict) -> list[dict]:
    """O que a visita achou e a política nova aproveita. A pessoa confere tudo na próxima etapa."""
    def dado(titulo: str, visto: str, onde: str = "") -> dict:
        return {"titulo": titulo, "visto": visto, "onde": onde}

    de_fora = next((i["evidencias"] for i in auditoria["itens"] if i["id"] == "A7"), [])
    nomes = quem(auditoria, de_fora)
    quantos = f"{len(de_fora)} {'endereço' if len(de_fora) == 1 else 'endereços'} de fora: {_enumerar(nomes)}."
    saida = [dado("Validade de cada cookie", _validades(auditoria)),
             dado("Empresas que o site chama", quantos if de_fora else "Não vimos nenhuma nesta visita.")]
    if (do_site := auditoria.get("do_site")) is None:
        return saida
    valores, canais = do_site.get("valores", {}), do_site.get("canais") or []

    def achado(titulo: str, campo: str, contato: str, falta: str) -> dict:
        if not (nome := valores.get(campo)):
            return dado(titulo, falta)
        mais = valores.get(contato)
        return dado(titulo, f"{nome['valor']}{', ' + mais['valor'] if mais else '. Não achamos o contato'}.", nome["onde"])

    return [
        *saida,
        achado("Órgão responsável", "orgao.nome", "orgao.contato", "Não achamos o nome no site. Vira pergunta."),
        achado("Encarregado de dados", "encarregado.nome", "encarregado.contato",
               "Não achamos nas páginas que lemos. A lei pede que o nome e o contato fiquem publicados (LGPD, art. 41, § 1º)."),
        dado("Canal para pedidos", f"{canais[0]['nome']}." if canais else "Não achamos no site. Vira pergunta.",
             canais[0]["endereco"] if canais else ""),
    ]


def _validades(auditoria: dict) -> str:
    gravados = [c for c in auditoria["cookies"] if c["situacao"] == "gravado"]
    if not gravados:
        return "Nenhum cookie gravado."
    maior = max(gravados, key=lambda c: c["validade_dias"] or 0)
    na_visita = sum(c["sessao"] for c in gravados)
    frases = [f"{len(gravados)} {'cookie' if len(gravados) == 1 else 'cookies'} ao todo"]
    if na_visita:
        frases.append(f"{na_visita} só durante a visita")
    if maior["validade_dias"]:
        frases.append(f"o mais longo é {maior['nome']}, com {round(maior['validade_dias'])} dias")
    return "; ".join(frases) + ". O Guia da ANPD não fixa um máximo."
