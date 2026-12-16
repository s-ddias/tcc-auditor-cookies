"""Verifica, no requests.har, se a página do site carregou por inteiro.

Um servidor sobrecarregado pode entregar a página e recusar parte dos scripts e
estilos. O banner e os cookies que dependem deles somem, e o site pareceria
diferente do que é.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

# Acima disto, a coleta não vale. No piloto, foram 0% nos sites normais e 27%
# no site com problema.
LIMITE = 0.05


@dataclass(frozen=True)
class Carga:
    """Scripts e estilos pedidos e quantos ficaram indisponíveis."""

    total: int
    com_erro: int
    # Uma das aberturas da página foi negada (ex.: 403 de um serviço contra robôs).
    pagina_recusada: bool = False

    @property
    def incompleta(self) -> bool:
        return self.pagina_recusada or (self.total > 0 and self.com_erro / self.total > LIMITE)

    @property
    def motivo(self) -> str:
        if self.pagina_recusada:
            return "O site recusou uma das aberturas da página (bloqueio ou erro)."
        return f"{self.com_erro} de {self.total} scripts e estilos indisponíveis."


def ler_carga(har: Path, paginas: tuple[str, ...] = ()) -> Carga | None:
    """paginas: endereços da página inicial. None: não há registro de rede para conferir."""
    if not har.exists():
        return None
    entradas = json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]
    # O WEC abre a página mais de uma vez: vale a última resposta de cada arquivo.
    ultima = {
        e["request"]["url"]: e["response"]["status"]
        for e in entradas
        if urlsplit(e["request"]["url"]).path.lower().endswith((".js", ".css"))
    }
    # 404 é arquivo que não existe, um defeito do próprio site. Aqui interessa
    # o servidor que recusou: excesso de pedidos (429) ou indisponível (5xx).
    # Na página em si, qualquer recusa conta: o WEC a abre mais de uma vez, e os
    # cookies, o código e a captura podem vir de aberturas diferentes.
    enderecos = {p.rstrip("/") for p in paginas}
    recusada = any(
        e["response"]["status"] >= 400 for e in entradas if e["request"]["url"].rstrip("/") in enderecos
    )
    return Carga(len(ultima), sum(s == 429 or s >= 500 for s in ultima.values()), recusada)
