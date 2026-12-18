"""B3 e B11 vistos pela aplicação, além das regras da pesquisa. A auditoria guardada não muda."""

from auditor.aplicacao.achados import contar_achados
from auditor.aplicacao.ajustes import itens_da_auditoria, tacito_no_aviso
from auditor.robo import avaliar_destaque
from test_aplicacao import auditoria


def botao(texto, x=0, fundo=(10, 88, 202), borda=None, largura=120, altura=40, letra=(255, 255, 255), tamanho=16, peso=400):
    return {"texto": texto, "x": x, "y": 500, "largura": largura, "altura": altura, "fundo": fundo, "borda": borda,
            "atras": [255, 255, 255], "letra": letra, "tamanho_da_letra": tamanho, "peso": peso, "quadro": 0}


def destaque(aceitar, recusar):
    return avaliar_destaque({"aceitar": aceitar, "recusar": recusar})


def test_botoes_iguais_lado_a_lado_ficam_certos():
    b3 = destaque(botao("Aceitar"), botao("Rejeitar", x=130))
    assert b3["conclusao"] == "conforme"
    assert b3["evidencias"][1] == "Rejeitar: fundo #0a58ca, borda nenhuma, 120 × 40 px, letra de 16 px"


def test_rejeitar_so_com_contorno_e_atencao_sem_ressalva_de_erro():
    """Como na regra da Sabrina: visível e ao lado, com menos destaque, é ⚠️."""
    contorno = botao("Rejeitar", x=130, fundo=None, borda=[10, 88, 202], letra=[10, 88, 202])
    b3 = destaque(botao("Aceitar"), contorno)
    assert b3["conclusao"] == "atencao"
    assert b3["justificativa"] == "Na tela, os dois têm cores ou formatos diferentes."


def test_rejeitar_pequeno_apagado_e_longe_pede_que_a_pessoa_veja_se_e_erro():
    sumido = botao("rejeitar", x=900, fundo=None, largura=50, altura=14, letra=[187, 187, 187], tamanho=11)
    b3 = destaque(botao("Aceitar"), sumido)
    assert b3["conclusao"] == "atencao"  # o ❌ fica com uma pessoa
    assert "não parece um botão" in b3["justificativa"] and "pouco contraste" in b3["justificativa"]
    assert b3["justificativa"].endswith("Pela sua regra, pode ser ❌ (bem menor, difícil de ler, longe): confira na foto.")


def test_contraste_fraco_igual_nos_dois_nao_e_diferenca():
    """Letra branca em verde claro nos dois botões: o rejeitar tem o mesmo destaque do aceitar."""
    verde = dict(fundo=[0, 220, 88], letra=[255, 255, 255])
    assert destaque(botao("Aceitar", **verde), botao("Rejeitar", x=130, **verde))["conclusao"] == "conforme"


def test_sem_os_dois_botoes_nao_ha_o_que_medir():
    assert destaque(botao("Aceitar"), None) is None


def test_b3_medido_substitui_o_do_codigo_so_na_aplicacao():
    a = auditoria()
    antes = [dict(i) for i in a["itens"]]
    a["robo"] = {"destaque": {"aceitar": botao("Aceitar"), "recusar": botao("Rejeitar", x=130)}}
    b3 = next(i for i in itens_da_auditoria(a) if i["id"] == "B3")
    assert b3["conclusao"] == "conforme" and b3["sugestao"]
    assert a["itens"] == antes


# B11: mais formas de dizer que continuar no site é um "sim"

def aviso(texto):
    return f"<!doctype html><div id=cookie-banner>{texto} <button>Aceitar</button></div>"


def test_frases_que_a_pesquisa_nao_reconhecia():
    assert tacito_no_aviso(aviso("Usamos cookies. Ao utilizá-los, você concorda com tal monitoramento.")) == "Ao utilizá-los, você concorda"
    assert tacito_no_aviso(aviso("Usamos cookies. Ao clicar em Aceitar ou continuar navegando, você concorda.")) == (
        "ou continuar navegando, você concorda")
    assert tacito_no_aviso(aviso("Usamos cookies. Permanecendo no site, você aceita os cookies.")) == "Permanecendo no site, você aceita"


def test_frases_que_nao_sao_consentimento_tacito():
    assert tacito_no_aviso(aviso("Usamos cookies. Você pode continuar navegando sem aceitar.")) == ""
    assert tacito_no_aviso(aviso("Usamos cookies. Ao rejeitar, você continua navegando normalmente.")) == ""
    assert tacito_no_aviso("<p>Página sem aviso de cookies.</p>") == ""


def test_b11_vira_sugestao_de_correcao_so_quando_a_pesquisa_disse_que_estava_certo():
    a = auditoria()
    b11 = next(i for i in a["itens"] if i["id"] == "B11")
    b11 |= {"conclusao": "conforme", "evidencias": [], "justificativa": "O texto não trata a navegação como consentimento."}
    a["consentimento_tacito"] = "Ao utilizá-los, você concorda"
    novo = next(i for i in itens_da_auditoria(a) if i["id"] == "B11")
    assert novo["conclusao"] == "nao_conforme" and novo["sugestao"] and novo["evidencias"] == ["trecho: Ao utilizá-los, você concorda"]
    assert b11["conclusao"] == "conforme"  # a auditoria guardada não mudou
    assert "B11" in {p["id"] for p in contar_achados(a)["problemas"]}
