"""O que a tela "O que encontramos" mostra: o resumo por parte do site, os pontos e os cookies.

Não muda nenhuma conclusão: junta o que os achados e os quesitos já dizem.
"""

from ..normalizador import Situacao
from ..rascunho import NOMES, OPCIONAIS, Preenchimento, chave_do_cookie, descrever, empresa_do_endereco
from ..relatorio import descrever_validade
from .achados import ANALISAR, CORRIGIR, TEXTOS, contar_achados, juntar, quem
from .quesitos import AO_ABRIR, BANNER, CERTO, NAO_SE_APLICA, ORDEM, resumir_aviso

DO_BANNER, DO_BLOQUEIO, DA_POLITICA, DO_ORGAO = "banner", "bloqueio", "politica", "orgao"
QUEM_RESOLVE = (DO_BANNER, DO_BLOQUEIO, DA_POLITICA, DO_ORGAO)
# Sem finalidade ou base legal definida, o código não sabe o que segurar: a decisão é de uma pessoa.
SEGURADOS = {("A1", CORRIGIR), ("A2", CORRIGIR), ("A3", CORRIGIR), ("C1", CORRIGIR), ("C2", CORRIGIR), ("C2", ANALISAR)}
SEM_BANNER_NOVO = "Pelo que sabemos até aqui, este site não precisa de um banner novo. O órgão decide se corrige ou tira o banner atual."
SERA_FEITO = {
    DO_BANNER: "O banner novo já vem com isso resolvido.", DO_BLOQUEIO: "O código vai segurar isso até a pessoa aceitar.",
    DA_POLITICA: "A política nova, que você monta aqui, já traz isso.", DO_ORGAO: "Alguém do órgão precisa olhar e decidir.",
}
# Quesitos que não tinham texto de ponto: título e por que importa
OUTROS = {
    "B5": ("Tipos de cookie podem estar sem explicação", "Sem explicação, a pessoa não sabe o que está permitindo."),
    "B9": ("Pode não dar para mudar de ideia depois", "Pela LGPD, quem aceitou pode voltar atrás, de forma fácil e gratuita."),
    "B10": ("A lista de opções pode cansar", "O Guia da ANPD recomenda agrupar os cookies por tipo, para a escolha não ficar difícil."),
    "C1": ("Ficaram cookies sem explicação depois de rejeitar", "Sem saber para que servem, não dá para dizer se podiam ficar."),
}
# O código da página dizia uma coisa, e a tela mostrou outra
CONFIRA = {
    "B1": "Confira se o banner de cookies aparece", "B2": "Confira se dá para rejeitar na primeira tela do banner",
    "B4": "Confira se dá para configurar a escolha",
}
AVISO_DA_SITUACAO = {
    Situacao.REJEITADO: "O navegador não aceitou este cookie.",
    Situacao.TEMPORARIO: "Um programa tentou criar, mas ele não estava no navegador no fim da visita.",
}
ORDEM_DOS_TIPOS = [*reversed(OPCIONAIS), None, "necessario"]  # primeiro, o que depende de escolha


def montar_pontos(auditoria: dict, quesitos: list[dict], com_banner: bool) -> list[dict]:
    """Todo "Corrigir" ou "Analisar" vira um ponto (19/12/2026). O que não deu para testar fica de fora."""
    por_id = {q["id"]: q for q in quesitos}
    pontos, cobertos = [], set()
    for p in contar_achados(auditoria)["problemas"]:
        if p["id"] == "politica":
            pontos.append(_ponto(p, com_banner))
            cobertos |= {id_ for id_ in por_id if id_[0] == "D"}
            continue
        q = por_id.get(p["id"])
        if q and (q["resultado"] != p["grau"] or q["nao_testado"]):
            continue  # a tela mostrou outra coisa: vale o quesito, logo abaixo
        pontos.append(_ponto(p, com_banner, q))
        cobertos.add(p["id"])
        if p["id"] == "A2" and any(d["item"].startswith("A1.") for d in p["detalhes"]):
            cobertos.add("A1")
    pontos += [_ponto(_do_quesito(q), com_banner, q) for q in quesitos
               if q["resultado"] in (CORRIGIR, ANALISAR) and not q["nao_testado"] and q["id"] not in cobertos]
    return sorted(pontos, key=lambda p: (QUEM_RESOLVE.index(p["resolve"]), p["grau"] != CORRIGIR))


def _do_quesito(q: dict) -> dict:
    id_, grau = q["id"], q["resultado"]
    if (id_, grau) in TEXTOS:
        titulo, _, importa, _ = TEXTOS[id_, grau]
    elif id_ in OUTROS:
        titulo, importa = OUTROS[id_]
    else:
        titulo = CONFIRA.get(id_, q["pergunta"])
        importa = TEXTOS[id_, CORRIGIR][2] if (id_, CORRIGIR) in TEXTOS else "Alguém precisa olhar e decidir."
    return {"id": id_, "grau": grau, "titulo": titulo, "acontece": q["visto"], "importa": importa, "sera_feito": "",
            "detalhes": [{"item": f"{q['codigo']}. {q['pergunta']}", "justificativa": q["visto"], "evidencias": q["evidencias"],
                          "fontes": []}]}


def _ponto(p: dict, com_banner: bool, q: dict | None = None) -> dict:
    id_ = p["id"]
    if id_ == "politica" or id_[0] == "D":
        resolve = DA_POLITICA
    elif id_[0] == "B":
        resolve = DO_BANNER if com_banner else DO_ORGAO
    else:
        resolve = DO_BLOQUEIO if (id_, p["grau"]) in SEGURADOS else DO_ORGAO
    sera_feito = SEM_BANNER_NOVO if id_[0] == "B" and not com_banner else p["sera_feito"] or SERA_FEITO[resolve]
    return p | {"resolve": resolve, "sera_feito": sera_feito, "fotos": q["fotos"] if q else [],
                "sugestao": bool(q and q["sugestao"])}


def resumir_partes(auditoria: dict, quesitos: list[dict]) -> list[dict]:
    """Quantos quesitos de cada parte do site estão em cada situação. Só conta: não há nota."""
    partes = []
    for grupo in ORDEM:
        do_grupo = [q for q in quesitos if q["grupo"] == grupo]
        contar = lambda resultado: sum(q["resultado"] == resultado and not q["nao_testado"] for q in do_grupo)  # noqa: B023
        partes.append({
            "parte": grupo, "corrigir": contar(CORRIGIR), "analisar": contar(ANALISAR), "certo": contar(CERTO),
            "nao_testados": sum(q["nao_testado"] for q in do_grupo),
            "nao_se_aplica": bool(do_grupo) and all(q["resultado"] == NAO_SE_APLICA for q in do_grupo),
            "frase": _frase(auditoria, grupo, do_grupo),
        })
    return partes


def _frase(auditoria: dict, grupo: str, quesitos: list[dict]) -> str:
    if grupo == BANNER:
        return resumir_aviso(auditoria)
    pendentes = [q for q in quesitos if q["resultado"] in (CORRIGIR, ANALISAR) and not q["nao_testado"]]
    if grupo == AO_ABRIR and pendentes:
        nomes = quem(auditoria, [e for q in pendentes for e in q["evidencias"]])
        if nomes:
            mais = [f"mais {len(nomes) - 3}"] if len(nomes) > 3 else []
            return f"Já funcionam antes da escolha: {juntar([*nomes[:3], *mais])}."
    if grupo == AO_ABRIR and all(q["resultado"] == CERTO for q in quesitos):
        return "Nada opcional funciona antes da escolha."
    ordem = (CORRIGIR, ANALISAR, NAO_SE_APLICA, CERTO)
    return min(quesitos, key=lambda q: ordem.index(q["resultado"]))["visto"] if quesitos else ""


def listar_cookies(dados: dict, p: Preenchimento) -> list[dict]:
    """Todos os cookies da visita, até os que não ficaram. Vale primeiro o que a pessoa já respondeu."""
    linhas = []
    for c in dados["cookies"]:
        tipo = c["categoria"] if c["categoria"] in NOMES else None
        dono = "Este site" if c["origem_propria"] else empresa_do_endereco(c["origem"] or f"https://{c['dominio']}/")
        linhas.append({
            "nome": c["nome"], "dominio": c["dominio"], "dono": dono or "Não identificado", "tipo": tipo,
            "nome_do_tipo": NOMES.get(tipo, "Ainda não sabemos"), "validade": descrever_validade(c).capitalize(),
            "para_que": p.resposta(f"{chave_do_cookie(c)}.finalidade", descrever(c, dados).get("finalidade") or "Ainda não sabemos."),
            "situacao": AVISO_DA_SITUACAO.get(c["situacao"], ""),
        })
    return sorted(linhas, key=lambda x: (bool(x["situacao"]), ORDEM_DOS_TIPOS.index(x["tipo"]), x["dono"].lower(), x["nome"].lower()))
