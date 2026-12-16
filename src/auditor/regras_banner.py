"""Itens B0 a B4 e B11 do checklist v0, a partir do que o detector de banner achou.

São sugestões: todo item sai com confirmar=True, para uma pessoa conferir na
captura de tela. B5 a B10 dependem só de conferência manual.
"""

from .banner import Acao, Banner, Deteccao
from .regras import GUIA, Conclusao, Item

TITULOS = {
    "B0": "Forma de consentimento",
    "B1": "Existe banner ou aviso de cookies",
    "B2": "Rejeitar no primeiro nível",
    "B3": "Rejeitar com destaque equivalente ao aceitar",
    "B4": "Segundo nível (configurar)",
    "B11": "Consentimento tácito no texto",
}
CODIGOS = {
    "B1": ("BO1", "X7"),
    "B2": ("BO1", "EV1", "EV3"),
    "B3": ("EV2",),
    "B4": ("EV5", "BO3", "X5"),
    "B11": ("R3",),
}
# As formas de Martínez et al. (2022), até onde o código da página permite ver.
FORMAS = (
    "sem opção",
    "só aceitar",
    "aceitar/rejeitar",
    "seleção por categoria (ou controle total, se forem muitas opções)",
    "controle deslizante",
    "indefinida pelo código",
)
LGPD = {"B11": ("LGPD, art. 5º, XII",)}


def avaliar_bloco_b(
    deteccao: Deteccao | None, bloco_a: list[Item], pagina_incompleta: bool = False
) -> list[Item]:
    """deteccao=None: a página não foi salva ou não carregou."""
    if deteccao is None:
        motivo = "Não há página carregada para procurar o banner."
        return [_item(id_, Conclusao.NAO_VERIFICADO, motivo) for id_ in TITULOS]

    a = {i.id: i.conclusao for i in bloco_a}
    banner = deteccao.banner
    if banner is None:
        sem_banner = "Nenhum banner encontrado no código da página."
        return [
            _item("B0", Conclusao.NAO_VERIFICADO, sem_banner),
            _b1_sem_banner(deteccao, a, pagina_incompleta),
            *(_item(id_, Conclusao.NAO_VERIFICADO, sem_banner) for id_ in ("B2", "B3", "B4", "B11")),
        ]
    return [_b0(banner), _b1(deteccao), _b2(banner, a), _b3(banner), _b4(banner, a), _b11(banner, a)]


def forma_de_consentimento(b: Banner) -> str:
    """Uma das FORMAS."""
    aceita, recusa, configura = (
        bool(b.com_acao(x)) for x in (Acao.ACEITAR, Acao.RECUSAR, Acao.CONFIGURAR)
    )
    if b.controle_deslizante:
        return "controle deslizante"
    if b.opcoes_marcaveis:
        return "seleção por categoria (ou controle total, se forem muitas opções)"
    if aceita and recusa:
        return "aceitar/rejeitar"
    if aceita and not configura:
        return "só aceitar"
    if aceita and configura and b.categorias_no_painel >= 2:
        return "seleção por categoria"  # decisão de 16/12/2026
    if not b.botoes:
        return "sem opção"
    return "indefinida pelo código"


def _b0(b: Banner) -> Item:
    justificativa = f"Forma provável: {forma_de_consentimento(b)}."
    if b.com_acao(Acao.CONFIGURAR):
        justificativa += " Há botão de configurar: ver se ele abre a escolha por categoria."
    evidencias = [f"botão: {x.texto}" for x in b.botoes]
    if b.opcoes_marcaveis:
        evidencias.append(f"opções marcáveis: {b.opcoes_marcaveis}")
    if b.categorias_no_painel:
        evidencias.append(f"caixas de categoria no painel: {b.categorias_no_painel}")
    return _item("B0", Conclusao.DESCRITIVO, justificativa, evidencias)


def _b1(d: Deteccao) -> Item:
    evidencias = [f"plataforma: {p}" for p in d.plataformas] or ["plataforma não identificada"]
    texto = d.banner.texto
    evidencias.append(f"texto: {texto[:200]}{'…' if len(texto) > 200 else ''}")
    return _item("B1", Conclusao.CONFORME, "Há um banner no código da página.", evidencias)


def _b1_sem_banner(d: Deteccao, a: dict[str, Conclusao], pagina_incompleta: bool) -> Item:
    if d.escondido or d.plataformas:
        return _item(
            "B1", Conclusao.ATENCAO,
            "Há sinais de banner no código, mas nenhum visível.",
            [f"plataforma: {p}" for p in d.plataformas],
        )
    if pagina_incompleta:
        return _item("B1", Conclusao.ATENCAO, "Nenhum banner, mas a página carregou incompleta: repetir a coleta.")
    if Conclusao.NAO_CONFORME in (a["A1"], a["A2"]):
        return _item("B1", Conclusao.NAO_CONFORME, "Há cookies ou rastreadores não necessários e nenhum banner.")
    if _so_necessarios(a):
        return _item("B1", Conclusao.CONFORME, "Nenhum banner, mas só há cookies necessários: pode ser dispensável.")
    return _item("B1", Conclusao.ATENCAO, "Nenhum banner, e o bloco A não permite dizer se ele é dispensável.")


def _b2(b: Banner, a: dict[str, Conclusao]) -> Item:
    recusar = b.com_acao(Acao.RECUSAR)
    if recusar:
        return _item("B2", Conclusao.CONFORME, "Há opção de rejeitar.", [x.texto for x in recusar])
    return _falha_de_forma("B2", "Não há opção de rejeitar no primeiro nível.", a)


def _b3(b: Banner) -> Item:
    aceitar, recusar = b.com_acao(Acao.ACEITAR), b.com_acao(Acao.RECUSAR)
    if not aceitar or not recusar:
        return _item("B3", Conclusao.NAO_VERIFICADO, "Não há os dois botões para comparar (ver B2).")
    evidencias = [f"{x.texto}: {' '.join(x.aparencia)}" for x in (*aceitar, *recusar)]
    if {x.aparencia for x in aceitar} & {x.aparencia for x in recusar}:
        return _item("B3", Conclusao.CONFORME, "Aceitar e rejeitar usam o mesmo estilo no código.", evidencias)
    return _item("B3", Conclusao.ATENCAO, "Aceitar e rejeitar usam estilos diferentes: comparar na captura.", evidencias)


def _b4(b: Banner, a: dict[str, Conclusao]) -> Item:
    configurar = b.com_acao(Acao.CONFIGURAR)
    if configurar:
        return _item("B4", Conclusao.CONFORME, "Há opção de configurar.", [x.texto for x in configurar])
    if b.opcoes_marcaveis:
        return _item("B4", Conclusao.CONFORME, "As opções de escolha já aparecem no banner.")
    return _falha_de_forma("B4", "Não há opção de configurar.", a)


def _b11(b: Banner, a: dict[str, Conclusao]) -> Item:
    if not b.trecho_tacito:
        return _item("B11", Conclusao.CONFORME, "O texto não trata a navegação como consentimento.")
    return _falha_de_forma(
        "B11", "O texto trata a navegação como consentimento.", a, [f"trecho: {b.trecho_tacito}"]
    )


def _falha_de_forma(
    id_: str, problema: str, a: dict[str, Conclusao], evidencias: list[str] | tuple = ()
) -> Item:
    if _so_necessarios(a):
        return _item(
            id_, Conclusao.ATENCAO,
            f"{problema} Como só há cookies necessários, o banner é desnecessário ou impreciso.",
            evidencias,
        )
    if not any(a[x] in (Conclusao.NAO_CONFORME, Conclusao.ATENCAO) for x in ("A1", "A2", "A3", "A4")):
        return _item(
            id_, Conclusao.ATENCAO,
            f"{problema} O bloco A não foi verificado por completo: não dá para saber se o consentimento era preciso.",
            evidencias,
        )
    return _item(id_, Conclusao.NAO_CONFORME, problema, evidencias)


def _so_necessarios(a: dict[str, Conclusao]) -> bool:
    return all(a[x] == Conclusao.CONFORME for x in ("A1", "A2", "A3", "A4"))


def _item(id_: str, conclusao: Conclusao, justificativa: str, evidencias: list[str] | tuple = ()) -> Item:
    base = tuple(GUIA[c] for c in CODIGOS.get(id_, ())) + LGPD.get(id_, ())
    return Item(id_, TITULOS[id_], conclusao, justificativa, tuple(evidencias), base, confirmar=True)
