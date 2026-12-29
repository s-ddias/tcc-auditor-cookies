"""O que falta responder, uma pergunta por vez.

Dois tipos: responder (falta uma informação ou uma decisão do órgão) e conferir
(a ferramenta sugere, uma pessoa confirma). Uma pergunta em que tudo já
veio do site ou do catálogo é de conferir: basta um clique. O id de cada campo é
a chave que rascunho.py usa para completar a política e o banner.
"""

import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import date
from urllib.parse import urlsplit

from ..normalizador import Situacao
from ..rascunho import (
    BASES_SUGERIDAS, COLETA, ENVIO, NOMES, OPCIONAIS, PAIS_RECONHECIDO, SEM_PROTECAO_PUBLICADA, TEXTO_NECESSARIOS,
    VALIDADE_DA_ESCOLHA, Preenchimento, categorias_opcionais, chave_do_cookie, descrever, descrever_item, destinos,
    empresa_do_endereco, empresa_e_servicos, empresas, prazos_do_proprio_site, quem_gravou,
)
from ..regras import AMBIGUO, DESEMPENHO, NECESSARIO, PUBLICIDADE
from ..servicos import (
    A_PREFERENCIA, BRASIL, CONTROLADOR, DO_SITE, DO_VLIBRAS, IDENTIFICA, OPERADOR, PRAZO_DA_EMPRESA, PREVISAO_DO_TEMPO, PROGRAMAS, SEM_PAIS, SEM_PRAZO,
    UM_CODIGO, pertence, vistos,
)
from .recursos import Recurso, a_classificar

RESPONDER, CONFERIR = "responder", "conferir"
RESPONDIDA, DEPOIS, NOVA = "respondida", "depois", "nova"
SIM, NAO = "sim", "nao"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


@dataclass(frozen=True)
class Opcao:
    valor: str
    rotulo: str = ""
    ajuda: str = ""


@dataclass(frozen=True)
class Campo:
    id: str
    rotulo: str
    # texto, area, data, endereco; com opções: opcoes (cartões), lista (suspensa), varias (marcar mais de uma), canal; marcar (sim ou não)
    tipo: str = "texto"
    dica: str = ""
    sugestao: str = ""
    opcoes: tuple[Opcao, ...] = ()
    outro: bool = False  # além das opções, aceita uma resposta escrita
    so_se: tuple[str, str] | None = None  # (id de outro campo, valor): só aparece nesse caso. "!valor": em qualquer outro
    grupo: str = ""  # junta os campos do mesmo cookie ou da mesma empresa
    onde: str = ""  # página de onde saiu a sugestão
    link: str = ""  # página para conferir
    detalhe: str = ""  # nome curto. Com ele, o campo fica recolhido em "Detalhes da empresa"
    aviso: tuple[str, str] | None = None  # (valor, texto): o texto aparece enquanto o valor estiver escolhido


@dataclass(frozen=True)
class Saida:
    """Como resolver um caso que a resposta sozinha não resolve."""

    titulo: str
    abertura: str
    passos: tuple[str, ...]


@dataclass(frozen=True)
class Pendencia:
    id: str
    tipo: str
    pergunta: str
    explicacao: str
    fonte: str
    quem_sabe: str
    campos: tuple[Campo, ...]
    detalhes: tuple[str, ...] = field(default=())
    saidas: tuple[Saida, ...] = ()


def _opcoes(*valores: str) -> tuple[Opcao, ...]:
    return tuple(Opcao(v, v) for v in valores)


CATEGORIAS = (
    Opcao(NECESSARIO, "Sempre ligado: o site precisa", "Sem ele, o site ou um serviço não funciona."),
    Opcao("funcionalidade", "Só com permissão: recurso extra", "Por exemplo, mapa, tradução ou tamanho da letra."),
    Opcao(DESEMPENHO, "Só com permissão: mede visitas", "Conta acessos ou grava o uso do site."),
    Opcao(PUBLICIDADE, "Só com permissão: publicidade ou rede social", "Anúncios, perfis e conteúdo de redes."),
)
PAPEIS = (
    Opcao(OPERADOR, OPERADOR, "Usa os dados só para atender o órgão. Há contrato ou termo que diz isso."),
    Opcao(CONTROLADOR, CONTROLADOR, "Usa os dados também para fins próprios."),
    Opcao("Controlador em conjunto com o órgão", "Em conjunto", "A empresa e o órgão decidem juntos."),
)
PRAZOS = ("Até 6 meses", "Até 12 meses", "Até 24 meses", SEM_PRAZO)
FINALIDADES = (
    "Mantém a visita aberta enquanto a pessoa navega.", "Protege o site ou os formulários.",
    "Lembra que um aviso da página já foi mostrado.", "Lembra uma preferência, como idioma ou cidade.",
    "Guarda uma cópia de partes da página, para abrir mais rápido.", "Conta visitas.", "Serve para publicidade ou redes sociais.",
)
GUARDADOS = (UM_CODIGO, "Só um sim ou não.", A_PREFERENCIA, "Uma data e hora.", "Páginas que a pessoa visitou.",
             IDENTIFICA)
USOS = ("Mostrar vídeos", "Mostrar mapas", PREVISAO_DO_TEMPO, "Mostrar notícias ou redes sociais", "Acessibilidade",
        PROGRAMAS, "Contar visitas", "Atendimento por conversa (chat)")
PAISES = (BRASIL, "Estados Unidos", "Reino Unido", "Alemanha", "França", "Irlanda", "Países Baixos", "Portugal", "Canadá",
          "Não informado pela empresa")
BASES_LEGAIS = (
    Opcao("Consentimento (LGPD, art. 7º, I)", "Consentimento", "A pessoa permite e pode voltar atrás."),
    Opcao("Legítimo interesse (LGPD, art. 7º, IX)", "Legítimo interesse", "Exige pesar o interesse do órgão e os direitos da pessoa."),
    Opcao("Execução de políticas públicas (LGPD, art. 7º, III)", "Políticas públicas", "Previstas em lei, regulamento ou convênio."),
    Opcao("Cumprimento de obrigação legal (LGPD, art. 7º, II)", "Obrigação legal", "Uma lei manda o órgão usar esses dados."),
)
CASOS = (
    Opcao(ENVIO, "Este órgão envia à empresa", "A empresa trabalha para o órgão: é transferência internacional."),
    Opcao(COLETA, "A empresa coleta direto", "Ela recebe do navegador e usa por conta própria: é coleta internacional."),
)
PROTECOES = ("Cláusulas-padrão aprovadas pela ANPD", PAIS_RECONHECIDO)
# Guia de Cookies da ANPD, p. 26-27: exemplo do centro cultural municipal
MEDICAO_SEMPRE_LIGADA = (
    "Contar visitas sem pedir permissão só combina com o exemplo do Guia da ANPD (p. 26-27) se três condições valerem: "
    "os números são agregados, sem perfil de cada pessoa; os dados não vão para outra empresa; e a pessoa pode se opor. "
    "O banner desta ferramenta não cria essa opção de se opor: combine com a TI. Se faltar uma condição, troque para "
    "“Só com permissão: mede visitas”."
)


JSDELIVR = "jsDelivr"
SAIDAS_DO_JSDELIVR = {
    DO_SITE: Saida(
        "jsDelivr: arquivos que a TI pôs no site",
        "Se a TI guardar estes arquivos no próprio site, o navegador do visitante deixa de buscá-los no jsDelivr.",
        ("Procure “jsdelivr.net” e “bootstrapcdn.com” (da mesma empresa) no código das páginas, para achar cada arquivo.",
         "Baixe a mesma versão de cada um e guarde no servidor do site.",
         "Troque os endereços em uma cópia de teste e veja se as páginas continuam funcionando.",
         "Publique e analise o site de novo.")),
    DO_VLIBRAS: Saida(
        "jsDelivr: arquivos que vêm do VLibras",
        "O site só chama o VLibras, e é ele que busca os próprios arquivos no jsDelivr. Guardar arquivos no site não resolve.",
        ("Não tire o VLibras por causa disso: acessibilidade é obrigatória em site de órgão público (Lei nº 13.146/2015, art. 63).",
         "Pergunte ao jurídico quem responde por este envio: o órgão ou quem mantém o VLibras.",
         "Quando houver uma posição, escolha a proteção no campo acima. Até lá, deixe para depois.")),
}


def _saidas_do_jsdelivr(dados: dict) -> tuple[Saida, ...]:
    """Trabalho guardado antes de 29/12/2026 não diz a origem: mostra os dois casos."""
    vistas = set()
    for host, uso in (dados.get("enderecos") or {}).items():
        if any(s.startswith(f"{JSDELIVR}|") for s in uso.get("servicos", ())):
            # O mesmo serviço tem outro endereço, bootstrapcdn.com, que o VLibras não usa.
            vistas |= set(uso.get("origens", ())) or ({DO_SITE, DO_VLIBRAS} if pertence(host, "jsdelivr.net") else {DO_SITE})
    return tuple(s for origem, s in SAIDAS_DO_JSDELIVR.items() if origem in vistas)


def listar(auditoria: dict, dados: dict, respostas: dict[str, str] | None = None) -> list[Pendencia]:
    """auditoria: o resultado original. dados: o mesmo, já com as classificações respondidas ou sugeridas."""
    p = Preenchimento(respostas or {})
    todas = [
        *_do_orgao(auditoria, p), *_recursos_desconhecidos(auditoria), *_cookies_desconhecidos(auditoria, dados),
        *_armazenamento_desconhecido(dados), _base_legal(dados), *_recursos(auditoria), *_guardados(auditoria, dados),
        *_empresas(dados, p), *_exterior(dados, p),
    ]
    if categorias_opcionais(dados):
        todas.append(_validade_da_escolha())
    ordem = (RESPONDER, CONFERIR)
    return sorted(todas, key=lambda x: ordem.index(x.tipo))


def situacao(p: Pendencia, respostas: dict[str, str], situacoes: dict[str, dict]) -> str:
    marcada = situacoes.get(p.id, {}).get("situacao", NOVA)
    if marcada != RESPONDIDA:
        return DEPOIS if marcada == DEPOIS else NOVA
    # Uma resposta pode abrir um campo novo: a pergunta volta para a fila.
    return NOVA if erros(p, respostas) else RESPONDIDA


def erros(p: Pendencia, respostas: dict[str, str]) -> dict[str, str]:
    """O que impede a resposta de valer, por campo."""
    return {c.id: erro for c in visiveis(p, respostas) if (erro := _erro(c, respostas.get(c.id, "").strip()))}


def _erro(c: Campo, valor: str) -> str:
    if c.tipo == "marcar":
        return ""
    if not valor:
        return "Escolha uma opção." if c.opcoes else "Preencha este campo."
    if c.tipo == "endereco" and not normalizar_endereco(valor):
        return "Escreva um endereço de página, como https://www.suacidade.gov.br/privacidade."
    if c.tipo == "canal" and not (normalizar_endereco(valor) or EMAIL.fullmatch(valor)):
        return "Escreva o endereço da página ou um e-mail."
    if c.id.endswith(".protecao") and valor == SEM_PROTECAO_PUBLICADA:
        return "Escolha uma opção."  # era aceita até 29/12/2026 e pode estar em um trabalho guardado
    if c.opcoes and not c.outro and valor not in [o.valor for o in c.opcoes]:
        return "Escolha uma opção."
    return ""


def normalizar_endereco(valor: str) -> str:
    """Aceita o que a pessoa costuma digitar; o resto volta vazio (um "javascript:" não vira link)."""
    valor = valor.strip()
    if re.fullmatch(r"https?://[^\s/]+\.[^\s/]+(/\S*)?", valor, re.I) or re.fullmatch(r"/[^\s/]\S*", valor):
        return valor
    return "https://" + valor if re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", valor) else ""


def visiveis(p: Pendencia, respostas: dict[str, str]) -> Iterator[Campo]:
    """Os campos que valem agora. Sem resposta, vale a sugestão que está na tela."""
    por_id = {c.id: c for c in p.campos}

    def aparece(c: Campo) -> bool:
        if c.so_se is None:
            return True
        outro, valor = c.so_se
        atual = respostas.get(outro, "") or por_id[outro].sugestao
        combina = atual != valor[1:] if valor.startswith("!") else atual == valor
        return combina and aparece(por_id[outro])

    return (c for c in p.campos if aparece(c))


def em_json(p: Pendencia, respostas: dict[str, str], situacoes: dict[str, dict]) -> dict:
    return asdict(p) | {"situacao": situacao(p, respostas, situacoes), "erros": erros(p, respostas)}


def _tipo(campos: tuple[Campo, ...]) -> str:
    """Só é de conferir quando nada do que aparece está vazio."""
    provisoria = Pendencia("", CONFERIR, "", "", "", "", campos)
    return CONFERIR if all(c.sugestao or c.tipo == "marcar" for c in visiveis(provisoria, {})) else RESPONDER


# O órgão: o que der, vem do próprio site


def _do_orgao(auditoria: dict, p: Preenchimento) -> Iterator[Pendencia]:
    do_site = auditoria.get("do_site") or {}
    achados = do_site.get("valores", {})

    def campo(id_: str, rotulo: str, tipo: str = "texto", dica: str = "") -> Campo:
        achado = achados.get(id_, {})
        return Campo(id_, rotulo, tipo, dica, achado.get("valor", ""), onde=achado.get("onde", ""))

    orgao = (
        campo("orgao.nome", "Nome do órgão", dica="Exemplo: Prefeitura Municipal de Vila Fictícia"),
        campo("orgao.endereco", "Endereço", dica="Rua, número, cidade e CEP"),
        campo("orgao.cnpj", "CNPJ", dica="Exemplo: 00.000.000/0001-00. Costuma estar no rodapé do site ou na nota fiscal"),
        campo("orgao.contato", "Contato do órgão", dica="Telefone, e-mail ou página de contato"),
    )
    yield Pendencia(
        "orgao", _tipo(orgao), "Quem é responsável pelo site?",
        "A política precisa dizer qual órgão decide como os dados são usados. A lei chama esse órgão de controlador. "
        "Em geral, é a própria prefeitura.",
        "LGPD, art. 9º, III e IV", "Gabinete, jurídico ou comunicação", orgao,
    )
    encarregado = (
        campo("encarregado.nome", "Nome completo"),
        campo("encarregado.contato", "Contato do encarregado", dica="E-mail ou telefone"),
    )
    yield Pendencia(
        "encarregado", _tipo(encarregado), "Quem é o encarregado de dados?",
        "É a pessoa que recebe pedidos dos cidadãos sobre dados pessoais. "
        + ("Achamos este nome no site. Confira se ainda é a pessoa certa." if encarregado[0].sugestao else
           "Procuramos na página inicial e nas políticas do site, e não achamos. O nome e o contato precisam estar publicados."),
        "LGPD, art. 41, § 1º; Resolução CD/ANPD nº 18/2024, arts. 8º e 9º", "Jurídico, ouvidoria ou gabinete", encarregado,
    )
    canais = tuple(Opcao(c["endereco"], c["nome"], c["endereco"]) for c in do_site.get("canais", []))
    # Vêm do mais ao menos próprio: o formulário de dados pessoais, se houver, e depois a ouvidoria.
    canal = (Campo("direitos.canal", "Página de atendimento", "canal", "Cole o endereço da página ou escreva um e-mail",
                   canais[0].valor if canais else "", canais, outro=True),)
    yield Pendencia(
        "direitos", _tipo(canal), "Em que página o cidadão pede acesso ou correção dos dados?",
        "Qualquer pessoa pode pedir, de graça, para ver, corrigir ou apagar os próprios dados. A política leva direto a essa página. "
        + ("Achamos estas no site e marcamos a mais indicada. Se o pedido for feito em outra, troque." if canais
           else "Não achamos essa página no site."),
        "LGPD, art. 9º, VII, e art. 18; Guia de Cookies da ANPD, p. 16 e 31", "Encarregado ou ouvidoria", canal,
    )
    yield _politicas(auditoria, achados)


def _politicas(auditoria: dict, achados: dict) -> Pendencia:
    privacidade, cookies = achados.get("privacidade.endereco", {}), achados.get("politica.endereco", {})
    mesma = bool(cookies) and cookies["valor"] == privacidade.get("valor")
    raiz = urlsplit(auditoria["site"]["url_final"])
    novo = f"{raiz.scheme}://{raiz.netloc}/politica-de-cookies"
    campos = (
        Campo("privacidade.endereco", "Página da Política de Privacidade", "endereco",
              "Cole o endereço. Exemplo: https://www.suacidade.gov.br/privacidade", privacidade.get("valor", ""),
              onde=privacidade.get("onde", "")),
        Campo("politica.mesma", "A política de cookies vai ficar nessa mesma página", "marcar", sugestao=SIM if mesma else NAO),
        Campo("politica.endereco", "Página da política de cookies", "endereco",
              "" if cookies and not mesma else "Não achamos essa página no site. Este é só um endereço sugerido: combine com a TI.",
              cookies["valor"] if cookies and not mesma else novo, so_se=("politica.mesma", NAO),
              onde=cookies.get("onde", "") if not mesma else ""),
        Campo("politica.data", "Data da política", "data", sugestao=date.today().isoformat()),
    )
    return Pendencia(
        "publicacao", _tipo(campos), "Onde ficam as políticas do site?",
        "O banner e a política de cookies têm links para essas páginas.",
        "Guia de Cookies da ANPD, p. 28-29", "TI ou comunicação", campos,
    )


# O que a ferramenta não conhece


def _recursos_desconhecidos(auditoria: dict) -> Iterator[Pendencia]:
    """Fora do catálogo. Com pista do que faz, entra em uma lista para conferir. Sem pista, é uma pergunta."""
    com_pista, detalhes = [], []
    for r in a_classificar(auditoria):
        s = r.servico
        if r.proprio or s.conhecido:
            continue
        tecnico = (f"Endereços: {', '.join(r.hosts)}", *((f"Tipos de arquivo: {', '.join(s.tipos)}",) if any(s.tipos) else ()))
        campos = _campos_do_desconhecido(r, auditoria, agrupar=True)
        if _tipo(campos) == CONFERIR:
            com_pista += campos
            detalhes.append(f"{r.chave}. {'. '.join(tecnico)}")
            continue
        yield Pendencia(
            f"recurso:{r.chave}", RESPONDER, f"Para que o site usa “{r.chave}”?",
            (f"A empresa é {s.empresa}. " if s.empresa else "")
            + "É um recurso pouco comum, e o endereço não basta para saber se o site precisa dele. " + _apresentacao(auditoria, r)
            + "Quem fez o site costuma saber. Até alguém responder, ele carrega sem pedir permissão.",
            "Guia de Cookies da ANPD, p. 10-12 e 31", "TI ou empresa que mantém o site",
            _campos_do_desconhecido(r, auditoria, agrupar=False), tecnico)
    if com_pista:
        yield Pendencia(
            "recursos_outros", CONFERIR, "Estes recursos menos comuns estão certos?",
            "São endereços que poucos sites usam, muitas vezes de quem fez o site. Preenchemos pelo que cada um trouxe na "
            "visita. Corrija só o que você souber que é diferente.",
            "Guia de Cookies da ANPD, p. 10-12 e 31", "TI ou empresa que mantém o site", tuple(com_pista), tuple(detalhes))


def _apresentacao(auditoria: dict, r: Recurso) -> str:
    texto = (auditoria.get("apresentacoes") or {}).get(r.chave)
    return f"No próprio site, a empresa se apresenta assim: “{texto}”. " if texto else ""


def _campos_do_desconhecido(r: Recurso, auditoria: dict, agrupar: bool) -> tuple[Campo, ...]:
    s, base, grupo = r.servico, f"recurso:{r.chave}", r.chave if agrupar else ""
    categoria, motivo = r.sugestao or ("", "")
    apresentacao = _apresentacao(auditoria, r).strip()

    def detalhe(nome: str) -> str:
        return "" if agrupar else nome  # na lista para conferir, cada item já vem recolhido

    campos = [Campo(f"{base}.categoria", "Como tratar", "lista" if agrupar else "opcoes",
                    f"{motivo} {apresentacao}".strip() if agrupar else motivo, categoria, CATEGORIAS, grupo=grupo,
                    link=f"https://{r.chave}/" if apresentacao else "")]
    if not s.para_que:
        usos = dict.fromkeys(filter(None, (s.palpite_do_uso, *USOS)))
        campos.append(Campo(f"{base}.servico", "O que ele faz", "lista", "", s.palpite_do_uso, _opcoes(*usos), True, grupo=grupo))
    if not s.empresa:
        campos.append(Campo(f"{base}.empresa", "De quem é", dica="" if agrupar else "Se souber o nome da empresa, troque. Senão, deixe o endereço",
                            sugestao=r.chave, grupo=grupo, detalhe=detalhe("De quem é")))
    if not s.pais:
        campos.append(Campo(f"{base}.pais", "Em que país fica", "lista", "", SEM_PAIS, _opcoes(SEM_PAIS, *PAISES), True, grupo=grupo,
                            detalhe=detalhe("País")))
    return (
        *campos,
        Campo(f"papel:{r.chave}", "Papel da empresa", "lista",
              "" if agrupar else "Sugerimos “Controlador” por cautela. Se há contrato com o órgão, troque por “Operador”",
              CONTROLADOR, PAPEIS, grupo=grupo, detalhe=detalhe("Papel")),
        Campo(f"prazo:{r.chave}", "Por quanto tempo ela guarda os dados", "lista", "", PRAZO_DA_EMPRESA,
              _opcoes(PRAZO_DA_EMPRESA, "Enquanto durar o contrato", *PRAZOS), True, grupo=grupo, detalhe=detalhe("Prazo")),
    )


def _cookies_desconhecidos(auditoria: dict, dados: dict) -> Iterator[Pendencia]:
    for c in _gravados(auditoria):
        if c["categoria"] not in (None, AMBIGUO):
            continue
        sabido, chave = descrever(c, dados), chave_do_cookie(c)
        if sabido.get("categoria"):
            continue  # entra na lista para conferir
        yield Pendencia(
            f"cookie:{chave}", RESPONDER, f"Para que serve o cookie “{c['nome']}”?",
            f"Ele foi criado por {_dono(c)}, e nem o nome dá uma pista. Quem fez o site costuma saber.",
            "Guia de Cookies da ANPD, p. 10-12 (tipos de cookie)", "TI ou empresa que mantém o site",
            (Campo(f"{chave}.categoria", "Como tratar", "opcoes", opcoes=CATEGORIAS),
             *_descricao(chave, sabido)),
            (_tecnico(c),),
        )


def _descricao(chave: str, sabido: dict, grupo: str = "") -> Iterator[Campo]:
    """Para que serve e o que guarda. Com sugestão, é só conferir."""
    if not sabido.get("certa"):
        yield Campo(f"{chave}.finalidade", "Para que serve", "lista", _pista(sabido), sabido.get("finalidade", ""),
                    _opcoes(*dict.fromkeys(filter(None, (sabido.get("finalidade"), *FINALIDADES)))), True, grupo=grupo)
    yield Campo(f"{chave}.dados", "O que guarda", "varias", "", sabido.get("dados") or "",
                _opcoes(*dict.fromkeys(filter(None, (sabido.get("dados"), *GUARDADOS)))), True, grupo=grupo)


def _pista(sabido: dict) -> str:
    return "Nossa pista é só o nome. Se tiver dúvida, pergunte à TI." if sabido.get("pelo_nome") else ""


def _armazenamento_desconhecido(dados: dict) -> Iterator[Pendencia]:
    """Uma pergunta por quem gravou: a mesma pessoa costuma saber de todas."""
    grupos: dict[str, list[dict]] = {}
    for i in dados["local_storage"]:
        if not descrever_item(i, dados).get("finalidade"):
            grupos.setdefault(quem_gravou(i), []).append(i)
    for quem, itens in grupos.items():
        desconhecido, varias = quem.startswith("["), len(itens) > 1
        campos = []
        for i in itens:
            chave, grupo = f"armazenamento:{i['chave']}", i["chave"] if varias else ""
            campos += _descricao(chave, descrever_item(i, dados), grupo)
            if desconhecido:
                campos.append(Campo(f"{chave}.quem", "Quem gravou", "lista", opcoes=_opcoes("Este site"), outro=True, grupo=grupo))
        dono = "não sabemos" if desconhecido else {"Este site": "o próprio site"}.get(quem, quem)
        yield Pendencia(
            f"armazenamento:{quem}", RESPONDER,
            f"Para que servem estas {len(itens)} informações?" if varias
            else f"Para que serve a informação “{itens[0]['chave']}”?",
            f"{'Elas ficam' if varias else 'Ela fica'} no navegador de quem visita, como um cookie, mas sem data para vencer. "
            f"Quem gravou: {dono}.",
            "Guia de Cookies da ANPD, p. 8-9 e 16", "TI ou empresa que mantém o site", tuple(campos),
            tuple(f"localStorage, chave {i['chave']}, gravada por {i['origem'] or 'origem não identificada'}" for i in itens),
        )


def _base_legal(dados: dict) -> Pendencia:
    return Pendencia(
        "base_legal", RESPONDER, "Qual é a base legal de cada tipo de cookie?",
        "Base legal é o motivo, previsto em lei, que permite usar os dados. Marcamos uma sugestão pela finalidade: legítimo "
        "interesse para o que o site precisa para funcionar e consentimento para o que depende de permissão. A decisão é do "
        "encarregado ou do jurídico. Se um cookie necessário fizer parte de uma atividade típica do poder público, como "
        "cobrar imposto, confira se outra base cabe melhor. Se isso valer só para alguns cookies, escolha “Outra resposta” "
        "e escreva a base de cada grupo.",
        "LGPD, arts. 7º e 23, I; Guia de Cookies da ANPD, p. 17-27", "Encarregado ou jurídico",
        tuple(Campo(f"base_legal.{c}", NOMES[c], "opcoes", OPCIONAIS[c][1] if c in OPCIONAIS else TEXTO_NECESSARIOS,
                    BASES_SUGERIDAS[c], BASES_LEGAIS, outro=True)
              for c in (NECESSARIO, *categorias_opcionais(dados))),
    )


# O que a ferramenta já sabe: a pessoa só confere


def _recursos(auditoria: dict) -> Iterator[Pendencia]:
    campos = []
    for r in a_classificar(auditoria):
        if not (r.proprio or r.servico.conhecido):
            continue
        categoria, motivo = r.sugestao
        campos.append(Campo(
            f"recurso:{r.chave}.categoria", _para_que(r), "lista",
            "Parece contar visitas no próprio site. Se não depender de permissão, a política precisa dizer o motivo legal."
            if r.proprio else motivo, categoria, CATEGORIAS, grupo=r.nome, link=r.servico.entrada.get("fonte") or "",
            aviso=(NECESSARIO, MEDICAO_SEMPRE_LIGADA) if r.proprio else None))
    if campos:
        yield Pendencia(
            "recursos", CONFERIR, "O que carrega sempre e o que só carrega com permissão?",
            "Já separamos para você, pelo que cada recurso faz. Olhe a lista e mude só o que for diferente no seu site.",
            "Guia de Cookies da ANPD, p. 10-12, 25-27 e 31", "TI ou empresa que mantém o site",
            tuple(sorted(campos, key=lambda c: (c.sugestao == NECESSARIO, c.grupo.lower()))),
            tuple(f"{r.nome}: {', '.join(f'{r.hosts[0]}{c}' for c in r.caminhos) or ', '.join(r.servico.enderecos)}"
                  for r in a_classificar(auditoria) if r.proprio or r.servico.conhecido),
        )


def _para_que(r: Recurso) -> str:
    return "Contar visitas" if r.proprio else r.servico.para_que


def _guardados(auditoria: dict, dados: dict) -> Iterator[Pendencia]:
    """Cookies e armazenamento local em que há o que sugerir, em uma lista só."""
    campos, detalhes = [], []
    for c in _gravados(auditoria):
        sabido, chave = descrever(c, dados), chave_do_cookie(c)
        sem_tipo = c["categoria"] in (None, AMBIGUO)
        if sem_tipo and not sabido.get("categoria"):
            continue
        grupo = f"{c['nome']} ({_dono(c)})"
        if sem_tipo:
            campos.append(Campo(f"{chave}.categoria", "Como tratar", "lista", sugestao=sabido["categoria"], opcoes=CATEGORIAS,
                                grupo=grupo))
        campos += _descricao(chave, sabido, grupo)
        detalhes.append(_tecnico(c))
    for i in dados["local_storage"]:
        sabido, chave = descrever_item(i, dados), f"armazenamento:{i['chave']}"
        if sabido.get("finalidade"):
            quem = quem_gravou(i)
            campos += _descricao(chave, sabido, f"{i['chave']} ({'quem gravou não aparece' if quem.startswith('[') else _minuscula(quem)})")
            if quem.startswith("["):
                campos.append(Campo(f"{chave}.quem", "Quem gravou", "lista", sugestao="Este site", opcoes=_opcoes("Este site"),
                                    outro=True, grupo=campos[-1].grupo))
            detalhes.append(f"localStorage, chave {i['chave']}, gravada por {i['origem'] or 'origem não identificada'}")
    if campos:
        campos = tuple(campos)
        yield Pendencia(
            "guardados", _tipo(campos), "Está certo o que dizemos de cada cookie?",
            "Descrevemos pelo que o fabricante publica e pelo que vimos na visita. Corrija só o que estiver errado.",
            "LGPD, art. 9º, I e II; Guia de Cookies da ANPD, p. 28", "TI ou empresa que mantém o site", campos, tuple(detalhes),
        )


def _minuscula(quem: str) -> str:
    return "este site" if quem == "Este site" else quem


def _empresas(dados: dict, p: Preenchimento) -> Iterator[Pendencia]:
    campos = []
    entradas = {s.chave: s.entrada for s in vistos(dados)}
    for e in sorted(empresas(dados, p), key=lambda e: e["nome"].lower()):
        if not e["conhecido"]:
            continue  # tem pergunta própria
        entrada = entradas[e["chave"]]
        grupo = e["nome"] if e["nome"] in (e["empresa"] or "") or not e["empresa"] else f"{e['nome']} ({e['empresa']})"
        prazos = dict.fromkeys((*entrada.get("prazo_opcoes", ()), entrada["prazo"], *(() if entrada.get("prazo_opcoes") else PRAZOS)))
        campos += [
            Campo(f"papel:{e['chave']}", "Papel", "lista",
                  "A empresa diz isso nos termos dela." if entrada.get("papel_fonte")
                  else "A empresa não publica com clareza. Sugerimos pelo que ela faz com os dados.",
                  entrada["papel"], PAPEIS, grupo=grupo, link=entrada.get("papel_fonte") or ""),
            Campo(f"prazo:{e['chave']}", "Guarda os dados", "lista",
                  entrada.get("prazo_dica") or ("" if entrada.get("prazo_fonte") else "Procuramos e não achamos um prazo publicado."),
                  entrada["prazo"], _opcoes(*prazos), True, grupo=grupo, link=entrada.get("prazo_fonte") or ""),
        ]
    for x in prazos_do_proprio_site(dados):
        campos.append(Campo(f"prazo:{x['servico']}", "Guarda os dados", "lista", "Está nas configurações da ferramenta.", "",
                            _opcoes("Até 6 meses", "Até 12 meses", "Até 24 meses", "Não apagamos automaticamente"), True,
                            grupo=f"{x['servico']} (no próprio site)"))
    if campos:
        campos = tuple(campos)
        yield Pendencia(
            "empresas", _tipo(campos), "O que cada empresa faz com os dados da visita?",
            "Procuramos nas páginas das próprias empresas o papel e o prazo de cada uma. Não precisa ir atrás de contrato: "
            "mude só se você souber de algo diferente. “Operador” segue as ordens do órgão. “Controlador” usa os dados também "
            "para fins próprios.",
            "LGPD, art. 5º, VI e VII, e art. 9º, II, V e VI; Guia de Cookies da ANPD, p. 17 e 28", "Encarregado ou jurídico", campos,
        )


def _exterior(dados: dict, p: Preenchimento) -> Iterator[Pendencia]:
    campos, saidas = [], ()
    for g in destinos(dados, p):
        if g["pais_sugerido"] in (None, BRASIL):
            continue  # sem país, quem pergunta é o campo da empresa desconhecida
        chave = g["chave"]
        grupo = empresa_e_servicos(g)
        if JSDELIVR in g["servicos"] and not g["protecao_sugerida"]:
            saidas = _saidas_do_jsdelivr(dados)
        campos += [
            Campo(f"{chave}.pais", "País", "lista", "", g["pais_sugerido"], _opcoes(*dict.fromkeys((g["pais_sugerido"], *PAISES))),
                  True, grupo=grupo, link=g["link"] or ""),
            Campo(f"{chave}.caso", "Como os dados vão", "lista", "", g["caso_sugerido"], CASOS, so_se=(f"{chave}.pais", f"!{BRASIL}"),
                  grupo=grupo),
            Campo(f"{chave}.protecao", "Proteção", "lista",
                  "Não achamos as cláusulas aprovadas pela ANPD para esta empresa. A lei pede uma proteção para este envio "
                  "(LGPD, art. 33): mostre ao jurídico e responda quando souber." if not g["protecao_sugerida"] else "",
                  g["protecao_sugerida"], _opcoes(*PROTECOES), True, so_se=(f"{chave}.caso", ENVIO), grupo=grupo),
        ]
    if campos:
        campos = tuple(campos)
        tipo = _tipo(campos)
        yield Pendencia(
            "exterior", tipo, "Quais empresas recebem os dados fora do Brasil?",
            ("Você não precisa descobrir nada. " if tipo == CONFERIR else
             "Falta só a proteção usada no envio, nas empresas destacadas. O resto já vem sugerido. ")
            + "Usamos dois critérios. Primeiro, o país da empresa dona do endereço. Depois, o papel "
            "dela: se trabalha para o órgão, é o órgão que envia os dados; se usa os dados por conta própria, é ela que coleta "
            "direto do navegador. A ANPD trata cada caso de um jeito, e a palavra final é do jurídico.",
            "Resolução CD/ANPD nº 19/2024, arts. 3º, V, 5º, 6º, 9º e 17; Resolução CD/ANPD nº 32/2026 (União Europeia)",
            "Jurídico ou encarregado", campos, saidas=saidas,
        )


def _validade_da_escolha() -> Pendencia:
    return Pendencia(
        "validade", CONFERIR, "Por quanto tempo o site lembra a escolha da pessoa?",
        "Depois desse prazo, o banner aparece de novo. O Guia da ANPD não fixa um número: "
        f"{VALIDADE_DA_ESCOLHA // 30} meses é uma proposta desta ferramenta.",
        "Proposta da ferramenta, sem norma que fixe o prazo", "Encarregado",
        (Campo("banner.dias", "Prazo", "opcoes", sugestao=str(VALIDADE_DA_ESCOLHA), opcoes=(
            Opcao("90", "3 meses", "Pergunta mais vezes."), Opcao("180", "6 meses", "Um meio-termo."),
            Opcao("365", "1 ano", "Pergunta menos vezes."))),),
    )


# Apoio


def _gravados(dados: dict) -> list[dict]:
    return [c for c in dados["cookies"] if c["situacao"] == Situacao.GRAVADO]


def _dono(c: dict) -> str:
    if c["origem_propria"]:
        return "este site"
    return empresa_do_endereco(c["origem"] or f"https://{c['dominio']}/")


def _tecnico(c: dict) -> str:
    origem = urlsplit(c["origem"] or "").hostname or "origem não identificada"
    return f"Cookie {c['nome']}, no endereço {c['dominio']}, criado por {origem}"
