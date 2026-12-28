"""O trabalho da pessoa: a auditoria aberta, as respostas e os textos mudados.

É um dicionário simples, porque vai e volta do navegador, que o guarda. Nada fica
guardado no servidor.
"""

from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from urllib.parse import urlsplit

from ..banner import CONSENTIMENTO_TACITO, _procurar
from ..bloqueio import DADOS, Bloqueio, gerar_bloqueio, trecho_do_banner
from ..cores import PADRAO, avisos, completar, validas
from ..normalizador import dominio_registravel
from ..rascunho import (
    NOMES, OPCIONAIS, PODE_ESCONDER, Preenchimento, RascunhoIndisponivel, categorias_dos_rastreadores, categorias_opcionais,
    chave_do_cookie, conferir_coleta, descrever, gerar_politica, textos_padrao, versao_da_escolha,
)
from . import pendencias as regras_das_pendencias
from .dados_pessoais import avaliar_conteudos
from .encontrados import listar_cookies, montar_pontos, resumir_partes
from .pendencias import CONFERIR, RESPONDER, RESPONDIDA, SIM, Pendencia
from .quesitos import NAO_AVALIA, dados_da_politica, listar_quesitos, resumir_aviso
from .recursos import (
    a_classificar, categoria, categorias_presentes, conhecidos, necessarios_classificados, opcionais_classificados,
)

FORMATO, VERSAO = "auditor-cookies-trabalho", 1
EXEMPLO = DADOS / "aplicacao" / "exemplo.json"
TIPOS_DE_PENDENCIA = (RESPONDER, CONFERIR)


class ArquivoNaoReconhecido(ValueError):
    """A mensagem aparece na tela: precisa dizer o que fazer."""


def abrir(conteudo: object) -> dict:
    """Recebe um resultado de auditoria ou um trabalho salvo e devolve o trabalho."""
    if not isinstance(conteudo, dict):
        raise ArquivoNaoReconhecido("Este arquivo não é uma auditoria nem um trabalho salvo. Escolha outro.")
    if conteudo.get("formato") == FORMATO:
        if conteudo.get("versao") != VERSAO:
            raise ArquivoNaoReconhecido("Este trabalho foi salvo por outra versão da ferramenta e não abre nesta.")
        trabalho = {
            "formato": FORMATO, "versao": VERSAO, "exemplo": conteudo.get("exemplo") is True,
            "auditoria": conteudo.get("auditoria"),
            "respostas": _textos(conteudo.get("respostas")),
            "situacoes": _situacoes(conteudo.get("situacoes")),
            "textos": _textos(conteudo.get("textos")),
            "ocultos": [x for x in _lista(conteudo.get("ocultos")) if x in PODE_ESCONDER],
            "cores": validas(conteudo.get("cores")),
        }
    elif "targetUrl" in conteudo:
        raise ArquivoNaoReconhecido(
            "Este é o registro bruto da visita ao site. Abra o arquivo de resultado, que a auditoria grava depois dele."
        )
    else:
        trabalho = {
            "formato": FORMATO, "versao": VERSAO, "exemplo": False, "auditoria": conteudo,
            "respostas": {}, "situacoes": {}, "textos": {}, "ocultos": [], "cores": {},
        }
    _conferir_auditoria(trabalho["auditoria"])
    return trabalho


def _conferir_auditoria(auditoria: object) -> None:
    listas = ("itens", "cookies", "local_storage", "rastreadores")
    if not isinstance(auditoria, dict) or any(not isinstance(auditoria.get(c), list) for c in listas) or any(
        not isinstance(auditoria.get(c), dict) for c in ("site", "coleta")
    ):
        raise ArquivoNaoReconhecido("Este arquivo não é uma auditoria nem um trabalho salvo. Escolha outro.")
    try:
        conferir_coleta(auditoria)
    except RascunhoIndisponivel as erro:
        raise ArquivoNaoReconhecido(
            "Esta auditoria ficou incompleta, e a política sairia com cookies faltando. " + str(erro)
        ) from erro


def _textos(valor: object) -> dict[str, str]:
    return {str(k): v for k, v in valor.items() if isinstance(v, str)} if isinstance(valor, dict) else {}


def _lista(valor: object) -> list[str]:
    return sorted({v for v in valor if isinstance(v, str)}) if isinstance(valor, list) else []


def _situacoes(valor: object) -> dict[str, dict]:
    if not isinstance(valor, dict):
        return {}
    return {
        str(k): {"situacao": str(v.get("situacao", ""))}
        for k, v in valor.items() if isinstance(v, dict)
    }


@dataclass(frozen=True)
class Trabalho:
    """Calcula tudo o que as telas mostram a partir do que a pessoa já fez."""

    auditoria: dict
    respostas: dict[str, str]
    situacoes: dict[str, dict]
    textos: dict[str, str]
    exemplo: bool = False
    ocultos: frozenset[str] = frozenset()
    cores: dict[str, str] = field(default_factory=dict)

    @classmethod
    def de(cls, conteudo: object) -> "Trabalho":
        t = abrir(conteudo)
        return cls(t["auditoria"], t["respostas"], t["situacoes"], t["textos"], t["exemplo"], frozenset(t["ocultos"]), t["cores"])

    @cached_property
    def site(self) -> str:
        return urlsplit(self.auditoria["site"]["url_final"]).hostname or ""

    @cached_property
    def dados(self) -> dict:
        """A auditoria com as classificações que a pessoa fez ou, até ela confirmar, com as sugeridas."""
        necessarios = [
            {"nome": r.nome, "categoria": c} for r in a_classificar(self.auditoria)
            if (c := categoria(r, self.respostas)) and c not in OPCIONAIS
        ]
        dados = self.auditoria | {
            "servicos_classificados": [{"nome": s["nome"], "categoria": s["categoria"]} for s in self.servicos] + necessarios}

        def tipo(c: dict) -> str | None:
            resposta = self.respostas.get(f"{chave_do_cookie(c)}.categoria")
            return resposta or (c["categoria"] if c["categoria"] in NOMES else descrever(c, dados).get("categoria") or c["categoria"])

        categorias = set(categorias_presentes(self.auditoria, self.respostas))
        if self.sem_classificacao:  # enquanto falta responder, vale também o que a auditoria suspeita
            categorias |= categorias_dos_rastreadores(self.auditoria)
        return dados | {
            "cookies": [c | {"categoria": tipo(c)} for c in self.auditoria["cookies"]],
            "categorias_dos_recursos": sorted(categorias),
        }

    @cached_property
    def categorias(self) -> list[str]:
        return categorias_opcionais(self.dados)

    @cached_property
    def pendencias(self) -> list[Pendencia]:
        return regras_das_pendencias.listar(self.auditoria, self.dados, self.respostas)

    def situacao(self, p: Pendencia) -> str:
        return regras_das_pendencias.situacao(p, self.respostas, self.situacoes)

    @cached_property
    def faltam(self) -> list[Pendencia]:
        return [p for p in self.pendencias if self.situacao(p) != RESPONDIDA]

    @property
    def completo(self) -> bool:
        return not self.faltam

    @cached_property
    def preenchimento(self) -> Preenchimento:
        """Só o que vale agora: um campo escondido não entra no documento."""
        respostas = {}
        for p in self.pendencias:
            for c in regras_das_pendencias.visiveis(p, self.respostas):
                valor = self.respostas.get(c.id, "").strip()
                if c.tipo in ("endereco", "canal") and "@" not in valor:
                    valor = regras_das_pendencias.normalizar_endereco(valor)
                elif c.tipo == "data":
                    valor = _data_por_extenso(valor)
                if valor:
                    respostas[c.id] = valor
        if respostas.get("politica.mesma") == SIM and "privacidade.endereco" in respostas:
            respostas["politica.endereco"] = respostas["privacidade.endereco"]
        return Preenchimento(respostas, self.textos, self.ocultos, self.cores)

    @cached_property
    def servicos(self) -> list[dict]:
        """O que o código segura neste site: lista conhecida mais o que a pessoa classificou."""
        return conhecidos(self.auditoria) + opcionais_classificados(self.auditoria, self.respostas)

    @cached_property
    def sem_classificacao(self) -> list:
        return [r for r in a_classificar(self.auditoria)
                if not categoria(r, self.respostas)]

    @cached_property
    def bloqueio(self) -> Bloqueio:
        return gerar_bloqueio(
            self.categorias, [h for r in self.sem_classificacao for h in r.hosts], dominio_registravel(self.site),
            necessarios_classificados(self.auditoria, self.respostas),
            tuple(opcionais_classificados(self.auditoria, self.respostas)),
            versao_da_escolha(self.dados, self.preenchimento),
        )

    @cached_property
    def banner(self) -> str:
        return trecho_do_banner(self.dados, self.preenchimento) if self.categorias else ""

    def politica(self, quadro: str = "") -> str:
        return gerar_politica(self.dados, bool(self.categorias), self.preenchimento, quadro)

    @cached_property
    def avisos_de_texto(self) -> dict[str, str]:
        """Textos mudados que criam um problema que a auditoria apontaria."""
        avisos = {}
        for chave in self.textos_editaveis:
            texto = self.preenchimento.texto(chave, "")
            if chave.startswith(("banner.", "categoria.")) and (trecho := _procurar(CONSENTIMENTO_TACITO, texto)):
                avisos[chave] = (
                    f"O trecho “{trecho}” trata continuar navegando como um “sim”. Pela LGPD, isso não vale como "
                    "consentimento. Reescreva."
                )
        return avisos

    @cached_property
    def textos_editaveis(self) -> dict[str, str]:
        return textos_padrao(self.dados)


def visao(trabalho: Trabalho) -> dict:
    """Tudo o que as telas precisam, já calculado."""
    contagem = {
        tipo: {
            "total": sum(p.tipo == tipo for p in trabalho.pendencias),
            "faltam": sum(p.tipo == tipo for p in trabalho.faltam),
        }
        for tipo in TIPOS_DE_PENDENCIA
    }
    quesitos = listar_quesitos(trabalho.auditoria)
    return {
        "site": trabalho.site,
        "partes": resumir_partes(trabalho.auditoria, quesitos),
        "pontos": montar_pontos(trabalho.auditoria, quesitos, bool(trabalho.categorias)),
        "cookies": listar_cookies(trabalho.dados, trabalho.preenchimento),
        "pendencias": [regras_das_pendencias.em_json(p, trabalho.respostas, trabalho.situacoes) for p in trabalho.pendencias],
        "contagem": contagem,
        "completo": trabalho.completo,
        "com_banner": bool(trabalho.categorias),
        "categorias": [{"id": c, "nome": OPCIONAIS[c][0]} for c in trabalho.categorias],
        "textos": trabalho.textos_editaveis,
        "avisos_de_texto": trabalho.avisos_de_texto,
        "cores": completar(trabalho.cores),
        "cor_padrao": PADRAO,
        "avisos_de_cor": avisos(trabalho.cores),
        "pode_esconder": PODE_ESCONDER,
        "quesitos": quesitos,
        "resumo_do_aviso": resumir_aviso(trabalho.auditoria),
        "dados_da_politica": dados_da_politica(trabalho.auditoria),
        "nao_avalia": [{"titulo": titulo, "porque": porque} for titulo, porque in NAO_AVALIA],
        "conteudos": avaliar_conteudos(trabalho.dados, trabalho.preenchimento),
        "banner": trabalho.banner,
        "politica": trabalho.politica(),
        "servicos": [{"nome": s["nome"], "categoria": s["categoria"]} for s in trabalho.servicos],
        "sem_classificacao": [r.nome for r in trabalho.sem_classificacao],
    }


def _data_por_extenso(valor: str) -> str:
    try:
        return date.fromisoformat(valor).strftime("%d/%m/%Y")
    except ValueError:
        return ""
