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

    @property
    def incompleta(self) -> bool:
        return self.total > 0 and self.com_erro / self.total > LIMITE


def ler_carga(har: Path) -> Carga | None:
    """None: não há registro de rede para conferir."""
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
    return Carga(len(ultima), sum(s == 429 or s >= 500 for s in ultima.values()))
