"""A lista completa de quesitos do checklist e o que foi visto em cada um.

Não muda nenhuma conclusão. Os blocos A e B vêm da auditoria. O que exige clique vem
do robô, e o que está na política vem da leitura dela: os dois como sugestão, com a foto
ou o trecho. O que a ferramenta não consegue ver depende de uma pessoa olhar.
"""

from dataclasses import dataclass
from textwrap import shorten

from ..regras import Conclusao
from ..robo import RECARGA
from .achados import ANALISAR, CERTOS, CORRIGIR, TEXTOS, certo, juntar, quem
from .ajustes import itens_da_auditoria
from .busca import e_politica
from .cliques import A_CONFIGURACAO, A_ENTRADA, MUDOU, RECARREGADO, RECUSADO, itens_do_robo

CERTO, INFORMACAO, A_MAO, SEM_RESPOSTA, NAO_SE_APLICA = "certo", "informacao", "a_mao", "sem_resposta", "nao_se_aplica"
RESULTADOS = {
    Conclusao.CONFORME: CERTO, Conclusao.NAO_CONFORME: CORRIGIR, Conclusao.ATENCAO: ANALISAR,
    Conclusao.DESCRITIVO: INFORMACAO, Conclusao.NAO_VERIFICADO: SEM_RESPOSTA,
}
AO_ABRIR, BANNER = "Ao abrir a página, antes de qualquer escolha", "O aviso de cookies que o site tem hoje"
RECUSA, POLITICA = "Depois que a pessoa rejeita", "A política publicada"
GRUPOS = {"A": AO_ABRIR, "B": BANNER, "C": RECUSA, "D": POLITICA, "E": POLITICA}
ORDEM = (AO_ABRIR, BANNER, RECUSA, POLITICA)

PERGUNTAS = {
    "A1": "Outras empresas gravam cookies não necessários?", "A2": "Há publicidade ou rede social ativa?",
    "A3": "Outra empresa conta as visitas?", "A4": "O próprio site conta as visitas?",
    "A5": "Por quanto tempo os cookies ficam no aparelho?", "A6": "Outra empresa guarda informações fora dos cookies?",
    "A7": "Quantos endereços de fora o site chama?",
    "B0": "Que escolha o aviso oferece?", "B1": "Existe um aviso de cookies?", "B2": "Dá para rejeitar logo no primeiro aviso?",
    "B3": "Rejeitar tem o mesmo destaque que aceitar?", "B4": "Dá para configurar a escolha?",
    "B11": "O texto trata continuar navegando como um “sim”?",
}
DO_ROBO = {
    "B5": "Os tipos de cookie são explicados pela finalidade?", "B6": "Dá para escolher por finalidade?",
    "B7": "As caixas dos opcionais vêm desmarcadas?", "B8": "Dá para usar o site sem aceitar tudo?",
    "B9": "Dá para mudar de ideia depois, com facilidade?", "B10": "O aviso evita opções demais?",
    "C1": "Os cookies não necessários param?", "C2": "Os rastreadores de outras empresas param?",
}
DA_POLITICA = {
    "D1": "Há um link para a política?", "D2": "A política está em português?", "D3": "Ela diz a finalidade de cada uso?",
    "D4": "Ela diz por quanto tempo os dados ficam guardados?", "D5": "Ela diz com quem os dados são compartilhados?",
    "D6": "Ela diz quem é o encarregado de dados?", "D7": "Ela explica os direitos e como pedir?", "D8": "Ela ensina a bloquear cookies pelo navegador?",
    "D9": "Ela cita os cookies que o site usa?", "E1": "Ela diz a base legal dos cookies não necessários?",
}
OLHE = "Abra o site e olhe."
SEM_AVISO, SEM_REJEITAR = "O site não tem aviso de cookies.", "O aviso não tem botão de rejeitar."
SO_ACEITAR = (
    "O aviso não tem botão de rejeitar, e a ferramenta nunca clica em “Aceitar”. Aceite no seu navegador, abra a página "
    "de novo e procure um jeito de mudar a escolha."
)
# Questão 60, decidida pela Sabrina em 18/12/2026: no aviso só com "Aceitar", a ferramenta não clica em nada.
NEM_REJEITAR_NEM_PAINEL = (
    "O aviso não tem botão de rejeitar. Em sites assim, quase nunca dá para mudar de ideia depois. Para conferir, aceite "
    "no seu navegador, abra a página de novo e procure."
)
# Quando o robô não responde: começo da explicação dele, o que a pessoa lê e o resultado
SEM_RESPOSTA_DO_ROBO = (
    ("Outro aviso cobre", "Outro aviso do site cobre a página. Feche esse aviso e olhe.", A_MAO),
    ("Nenhum botão", f"Não achamos o botão na tela. {OLHE}", A_MAO),
    ("O robô não reconheceu", "Clicamos em configurar, mas não reconhecemos as opções. Veja a foto ou abra o site.", A_MAO),
    ("O banner voltou", "Rejeitamos e abrimos a página de novo, e o aviso voltou: a recusa pode não ter sido guardada.", ANALISAR),
    ("Só apareceram", "Só apareceram tipos necessários.", NAO_SE_APLICA),
    ("Não achamos o botão de salvar", f"Sem “Rejeitar”, abrimos o painel, mas não achamos como salvar a escolha. {OLHE}", A_MAO),
    ("Não conseguimos desmarcar", f"Sem “Rejeitar”, abrimos o painel, mas não conseguimos desligar tudo o que é opcional. {OLHE}",
     A_MAO),
)
FOTOS = {
    **dict.fromkeys(("B0", "B1", "B2", "B3", "B8", "B11"), (A_ENTRADA,)),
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
    linhas += [_da_politica(auditoria, id_) for id_ in DA_POLITICA]
    tem = (robo.get("fotos") or {}).get("nomes") or []
    for linha in linhas:
        if linha["resultado"] != NAO_SE_APLICA:
            linha["fotos"] = [nome for nome in FOTOS.get(linha["id"], ()) if nome in tem]
    return sorted(linhas, key=lambda x: (ORDEM.index(x["grupo"]), x["id"][0], int(x["id"][1:])))


def _linha(id_: str, pergunta: str, visto: str, resultado: str, onde: str = "", evidencias: list | None = None,
           sugestao: bool = False, trechos: list | None = None) -> dict:
    """sugestao: veio do robô ou da leitura da política, e alguém precisa conferir."""
    return {"grupo": GRUPOS[id_[0]], "id": id_, "pergunta": pergunta, "visto": visto, "resultado": resultado, "onde": onde,
            "evidencias": evidencias or [], "fotos": [], "trechos": trechos or [], "sugestao": sugestao}


def _da_auditoria(auditoria: dict, item: dict) -> dict:
    id_, resultado = item["id"], RESULTADOS[item["conclusao"]]
    visto = item["justificativa"] if item.get("sugestao") else _visto(auditoria, item, resultado)
    return _linha(id_, PERGUNTAS[id_], visto, resultado, evidencias=item["evidencias"], sugestao=bool(item.get("sugestao")))


def _visto(auditoria: dict, item: dict, resultado: str) -> str:
    id_ = item["id"]
    if resultado == SEM_RESPOSTA:
        return "Não deu para verificar nesta visita."
    if resultado == CERTO:
        return certo(auditoria, id_) if id_ in CERTOS else item["justificativa"]
    if id_ == "A5":
        return _validades(auditoria)
    if id_ in ("A7", "B0"):
        return item["justificativa"].replace("Endereços de terceiros contatados", "Endereços de fora")
    titulo = (TEXTOS.get((id_, resultado)) or TEXTOS.get((id_, CORRIGIR)) or (item["justificativa"],))[0]
    nomes = quem(auditoria, item["evidencias"]) if id_[0] == "A" else []
    return f"{titulo}: {_enumerar(nomes)}." if nomes else f"{titulo}."


def _enumerar(nomes: list[str]) -> str:
    return ", ".join(nomes[:4]) + (f" e mais {len(nomes) - 4}" if len(nomes) > 4 else "")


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
        return trocar(f"O aviso apareceu na tela{quando}. Confira na foto.", ANALISAR)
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
            return linha("O aviso não tem tela de configurar.", NAO_SE_APLICA)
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
        return f"Sem “Rejeitar” no aviso, recusamos pelo painel: desligamos {juntar(nomes)} e salvamos."
    return "Sem “Rejeitar” no aviso, recusamos pelo painel."


def _resposta_do_robo(auditoria: dict, item: dict) -> tuple[str, str]:
    id_, resultado, evidencias = item["id"], RESULTADOS[item["conclusao"]], item["evidencias"]
    if id_ == "B5":  # dizer se a explicação está clara é de uma pessoa
        opcoes = auditoria["robo"].get("opcoes") or []
        explicados = sum(_tem_explicacao(o) for o in opcoes)
        # Recolhida, a explicação existe, mas a pessoa precisa clicar para ler. A foto mostra tudo aberto.
        recolhida = " Parte estava recolhida: abrimos para ler." if auditoria["robo"].get("explicacoes_abertas") else ""
        if opcoes and explicados == len(opcoes):
            return f"Cada tipo tem uma explicação.{recolhida} Leia e diga se está clara.", ANALISAR
        if explicados:
            return f"Alguns tipos têm explicação; outros, só o nome.{recolhida} Leia e diga se basta.", ANALISAR
        if recolhida:
            return "Só lemos os nomes dos tipos. Abrimos o que estava recolhido: veja na foto se há explicação.", ANALISAR
        return "Só vimos os nomes dos tipos, sem explicação. Pode haver texto recolhido: confira no site.", ANALISAR
    if id_ == "B9":
        mudar = auditoria["robo"].get("mudar")
        cliques = juntar([f"“{e}”" for e in evidencias]) if evidencias else ""
        if mudar and mudar["reabriu"]:
            ordem = ", nessa ordem," if len(evidencias) > 1 else ""
            return f"Depois de recusar, clicamos em {cliques}{ordem} e a escolha abriu de novo. Veja na foto se é fácil de achar.", ANALISAR
        if mudar and mudar.get("coberto"):
            return f"Achamos {cliques}, mas outra janela do site cobria e não deu para clicar. Feche essa janela no site e confira.", ANALISAR
        if mudar and evidencias:
            return f"Clicamos em {cliques}, mas a escolha não abriu de novo. Procure no site antes de concluir.", ANALISAR
        if resultado == CERTO:  # análise feita antes de o robô clicar para testar
            return f"Isto parece reabrir a escolha: {_enumerar(evidencias)}. Confira se funciona e se é fácil de ver.", ANALISAR
        return "Não achamos um jeito de mudar a escolha depois. Procure no site antes de concluir.", ANALISAR
    if id_ == "B10":
        return f"{len(evidencias)} {'opção' if len(evidencias) == 1 else 'opções'} na tela de configurar.", INFORMACAO
    nomes = quem(auditoria, evidencias) if id_ == "C2" else [shorten(e.split(" (")[0], 45, placeholder="…") for e in evidencias]
    return {
        ("B6", CERTO): "Dá para ligar e desligar cada tipo de cookie.",
        ("B6", ANALISAR): "Nenhum tipo pode ser ligado ou desligado.",
        ("B7", CERTO): "Os tipos opcionais vêm desligados.",
        ("B7", CORRIGIR): f"Já vem ligado: {_enumerar(nomes)}.".replace("….", "…"),
        ("B7", ANALISAR): f"Já vem ligado: {_enumerar(nomes)}. Mas não achamos cookies que dependam de escolha.",
        ("B8", CERTO): CERTOS["B8"],
        ("B8", ANALISAR): "O aviso cobre a página até a escolha. Veja se dá para usar o site sem aceitar tudo.",
        ("C1", CERTO): CERTOS["C1"],
        ("C1", CORRIGIR): f"Continuam depois de rejeitar: {_enumerar(nomes)}.",
        ("C1", ANALISAR): f"Ficaram cookies que não conhecemos: {_enumerar(nomes)}. Veja para que servem.",
        ("C2", CERTO): CERTOS["C2"],
        ("C2", CORRIGIR): f"Ainda recebem dados: {_enumerar(nomes)}.",
        ("C2", ANALISAR): f"O programa ainda carrega, mas não vimos envio de dados: {_enumerar(nomes)}.",
    }[id_, resultado], resultado


def _tem_explicacao(opcao: dict) -> bool:
    """O nome de um tipo é curto. Às vezes a explicação vem junto, no mesmo rótulo."""
    palavras, do_nome = len(opcao["texto"].split()), len(opcao["nome"].split())
    return palavras >= min(do_nome + 3, 8)


# A política publicada


def _da_politica(auditoria: dict, id_: str) -> dict:
    pergunta, do_site = DA_POLITICA[id_], auditoria.get("do_site")
    if do_site is None:  # análise feita antes de a ferramenta procurar isso
        return _linha(id_, pergunta, OLHE, A_MAO)
    valores, publicada = do_site.get("valores", {}), auditoria.get("politica_publicada") or {}
    if id_ == "D6":
        return _encarregado(pergunta, valores, publicada.get("paginas") or [])
    resposta, paginas = (publicada.get("respostas") or {}).get(id_), publicada.get("paginas") or []
    if id_ == "D1" and (not resposta or resposta["resultado"] == A_MAO):
        link = valores.get("politica.endereco") or valores.get("privacidade.endereco")
        onde = link["valor"] if link else paginas[0]["endereco"] if paginas else ""
        visto = "Achamos este link. Confira se a página fala de cookies." if onde else "Não achamos na página inicial."
        return _linha(id_, pergunta, visto, ANALISAR, onde, sugestao=True)
    if not resposta:
        return _linha(id_, pergunta, OLHE, A_MAO)
    resultado, trechos = resposta["resultado"], resposta["trechos"]
    # Sem trecho para mostrar, vai o link da página: é nela que se confere a falta.
    onde = "" if trechos or resultado == NAO_SE_APLICA or not paginas else paginas[0]["endereco"]
    return _linha(id_, pergunta, resposta["visto"], resultado, onde, [f"Falta: {nome}" for nome in resposta["faltam"]],
                  resultado not in (A_MAO, NAO_SE_APLICA), trechos)


def _encarregado(pergunta: str, valores: dict, paginas: list[dict]) -> dict:
    nome, contato = valores.get("encarregado.nome"), valores.get("encarregado.contato")
    if not nome:
        return _linha("D6", pergunta, "Não achamos o nome nas páginas que lemos.", ANALISAR, sugestao=True)
    visto = f"Achamos {nome['valor']}" + (f", {contato['valor']}." if contato else ", mas sem o contato.")
    # Se o site tem uma política, é nela que a pessoa procura. Uma página sobre a LGPD só conta quando é tudo o que há.
    politicas = [p["endereco"] for p in paginas if e_politica(p["titulo"], p["endereco"])]
    if politicas and nome["onde"] not in politicas:
        return _linha("D6", pergunta, visto[:-1] + ", em outra página do site, e não na política. Veja se basta.", ANALISAR, nome["onde"],
                      sugestao=True)
    return _linha("D6", pergunta, visto, CERTO if contato else ANALISAR, nome["onde"], sugestao=True)
