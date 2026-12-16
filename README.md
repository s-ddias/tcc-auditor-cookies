# Auditor de cookies

Ferramenta que analisa cookies e banners de consentimento em sites de prefeituras, com base na LGPD e no Guia Orientativo "Cookies e Proteção de Dados Pessoais" da ANPD (v1.0, 2022). É o produto de um TCC de Engenharia de Computação da Univesp.

> Os resultados são indícios técnicos. Não são parecer jurídico.

## O que já funciona

Lê o `inspection.json` gerado pelo [Website Evidence Collector](https://code.europa.eu/EDPS/website-evidence-collector) (WEC, v5) e informa, para cada cookie:

| Campo | O que diz |
|---|---|
| Situação | `gravado`, `rejeitado` (o navegador recusou, porque o domínio é um sufixo público, como `sp.gov.br`) ou `temporario` (não estava mais no navegador no fim da coleta) |
| Domínio | próprio ou de terceiro, pela Public Suffix List |
| Origem | quem criou o cookie: o próprio site ou um terceiro |
| Rastreador | se a origem está na lista EasyPrivacy |
| Categoria | a da base de cookies, quando o WEC roda com `--cookie-db` |

Com isso, avalia o **bloco A** do checklist (o que acontece antes de qualquer clique):

| Item | Verifica | Resultado possível |
|---|---|---|
| A1 | Cookies de terceiros não necessários | ✅ ❌ ⚠️ |
| A2 | Publicidade ou redes sociais | ✅ ❌ ⚠️ ➖ |
| A3 | Analítico de terceiro: ❌ se também alimenta publicidade; senão, ⚠️ | ✅ ❌ ⚠️ ➖ |
| A4 | Analítico próprio | ✅ ⚠️ ➖ |
| A5 | Validade dos cookies | só descreve |
| A6 | localStorage gravado por terceiro | ✅ ⚠️ |
| A7 | Terceiros contatados | só descreve |

⚠️ significa que uma pessoa precisa analisar. ➖ significa não verificado: a coleta foi feita sem `--cookie-db`. Se a página não carregou, todos os itens saem como ➖. Se carregou incompleta, os achados valem, mas nenhum item do bloco A recebe ✅.

Também procura o **banner** no `source.html` que o WEC salva na mesma pasta:

| Item | Verifica |
|---|---|
| B0 | Forma de consentimento (só descreve) |
| B1 | Se existe banner, e de qual plataforma |
| B2 | Se há opção de rejeitar no primeiro nível |
| B3 | Se aceitar e rejeitar usam o mesmo estilo no código |
| B4 | Se há opção de configurar |
| B11 | Se o texto trata a navegação como consentimento ("ao continuar navegando, você concorda") |

O bloco B é só sugestão: uma pessoa precisa confirmar na captura de tela. O detector não enxerga banners dentro de iframe ou shadow DOM, nem percebe elementos escondidos por folha de estilo. Se o banner só entra no código depois de a página ser salva, ele também não é visto.

## Instalar (Windows, PowerShell)

Precisa do Python 3.13.

```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Avaliar um site

```powershell
.venv\Scripts\python -m auditor avaliar caminho\para\inspection.json
```

Para gravar o resultado completo em JSON, com a base legal de cada item:

```powershell
.venv\Scripts\python -m auditor avaliar caminho\para\inspection.json --saida resultados\cidade.json
```

Se a base de cookies mudar, use `--cookie-db cookie-db-pt.json` para refazer as categorias sem visitar o site de novo.

Para gerar um relatório em HTML, para ler ou imprimir:

```powershell
.venv\Scripts\python -m auditor avaliar caminho\para\inspection.json --relatorio resultados\cidade.html
```

O relatório inclui a captura de tela, que pode mostrar dados pessoais exibidos pelo site. Não publique sem conferir.

Para gerar os rascunhos de banner e de política de cookies:

```powershell
.venv\Scripts\python -m auditor avaliar caminho\para\inspection.json --rascunho resultados\cidade-rascunho
```

São modelos para revisão jurídica, com os trechos a completar marcados como `[PREENCHER]` e as sugestões a confirmar como `[CONFERIR]`. O banner só guarda e avisa a escolha: a equipe do site precisa impedir que os recursos opcionais carreguem antes dela.

## Coletar em lote

Precisa do Node.js e do WEC v5 instalados. A amostra é um CSV com as colunas `cod_ibge`, `municipio`, `url_oficial` e `exclusao_amostra` (sim ou não).

Sem `--executar`, o comando só mostra o plano e não visita nenhum site:

```powershell
.venv\Scripts\python -m auditor coletar amostra.csv --cookie-db cookie-db-pt.json
```

Para coletar (use `--limite 3` para começar com poucos, ou `--municipio Nome` para um só):

```powershell
.venv\Scripts\python -m auditor coletar amostra.csv --cookie-db cookie-db-pt.json --executar --local "cidade e tipo de rede"
```

O coletor espera 8 segundos depois de a página carregar, porque alguns banners demoram a aparecer. A primeira coleta usou 3 segundos: para repeti-la igual, acrescente `--espera 3`.

- Visita um site por vez, só a página inicial, e respeita o `robots.txt` (grupo `User-agent: *`).
- Cada cidade tem uma pasta em `saida/`. O `saida/registro.jsonl` guarda data, local, versões e resultado de cada tentativa.
- Rodar de novo retoma só o que falta ou falhou.

| Status | Significado |
|---|---|
| `coletado` | Deu certo |
| `bloqueado_robots` | O `robots.txt` proíbe: não usar na amostra |
| `robots_nao_conferido` | Não deu para ler o `robots.txt`: não usar |
| `pagina_com_erro` | A página respondeu com erro ou bloqueio (ex.: 403) |
| `pagina_incompleta` | O servidor recusou mais de 5% dos scripts e estilos (erro 429 ou 5xx) ou uma das aberturas da página (ex.: 403): repetir mais tarde |
| `falha` | O WEC não terminou (ex.: tempo esgotado) |

## Juntar os resultados da amostra

Gera números e gráficos da amostra, sem nomes, a partir da pasta com os JSONs gravados por `avaliar --saida`:

```powershell
.venv\Scripts\python -m auditor agregar resultados\coleta --amostra amostra.csv --registro saida\registro.jsonl
```

Grava em `resultados\coleta\agregado` (ou na pasta de `--saida`) uma página HTML, os gráficos em SVG e uma tabela CSV. Sem `--amostra` e `--registro`, o comando funciona, mas não conta os sites excluídos ou com falha.

- Só entram nas porcentagens os sites com coleta válida. Se o registro e o JSON discordam, vale o mais restritivo.
- Em cada item, o que não foi verificado sai do total. Os itens B2 a B4 e B11 contam só os sites com banner.
- Ficam fora da conta dos itens de consentimento os sites sem indício de cookies não necessários, salvo se o banner oferece recusar ou configurar.
- Com `--correcoes correcoes.json`, o programa aplica correções feitas à mão nos itens do banner, com motivo, autor e data. Os JSONs dos sites não mudam. O formato está em `src/auditor/correcoes.py`.
- Com `--banners-conferidos`, a página deixa de dizer que os banners são sugestão. Use só depois de conferir todos nas capturas.
- Não há linha por site, nome de cookie nem trecho de banner. Uma empresa só aparece se estiver no catálogo e em 3 sites ou mais.
- Antes de gravar, o programa procura nomes e domínios da amostra na saída. Se achar, não grava nada.

Isso evita expor os sites, mas não garante anonimato: quem conhece a amostra pode visitar os sites e comparar.

JSONs antigos, sem o campo `banner`, precisam ser refeitos com `avaliar` (sem nova visita).

## Testar

```powershell
.venv\Scripts\python -m pytest
```

Os dados em `tests/dados` vêm de coletas reais, reduzidas e anonimizadas.

## Licença

Ainda não definida.
