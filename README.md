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

## Montar o banner e a política (aplicação)

A pessoa escreve o endereço do site, e a ferramenta faz o resto. Abre no navegador e roda só neste computador, sem cadastro. A internet é usada para visitar o site indicado e, quando ele carrega algo fora do catálogo, a página inicial da empresa desconhecida:

```powershell
.venv\Scripts\python -m auditor abrir
```

No Windows, também dá para clicar duas vezes em `abrir.cmd`. Para fechar, feche a janela do terminal ou aperte `Ctrl+C`. A porta é a 8765; se estiver em uso, o programa tenta as seguintes. `--porta` escolhe outra e `--sem-navegador` só mostra o endereço.

São seis telas, nesta ordem:

| Tela | Para quê |
|---|---|
| 1. Começo | Escrever o endereço do site, ou abrir o exemplo fictício |
| 2. O que encontramos | Ler o resumo por parte do site, os pontos pelo que resolve cada um e todos os cookies encontrados. O relatório completo, com os quesitos, abre à parte |
| 3. O que falta responder | Conferir o que a ferramenta já respondeu, como os dados do órgão e o que cada cookie guarda, e completar o que falta, uma pergunta por vez |
| 4. Banner e política | Rever os textos e as cores dos botões, com prévia na mesma hora |
| 5. Veja funcionando | Testar o bloqueio em um site fictício, com a internet simulada |
| 6. Baixar | Baixar o pacote `.zip`, com as instruções para a TI, o código, o banner e a política |

- **A visita:** usa o mesmo coletor e as mesmas regras de `coletar` e `avaliar`, e leva de 1 a 2 minutos. Precisa do Node.js e do WEC v5 (ver abaixo). Respeita o `robots.txt`. Primeiro, abre a página indicada sem clicar em nada e anota os cookies. Os arquivos da visita são apagados no fim.
- **O teste dos botões:** depois, um robô abre a página de novo, clica em "Configurar" e em "Rejeitar", se houver, recarrega e compara. Nunca clica em "Aceitar". Na aplicação, quando o banner não tem "Rejeitar" mas tem tela de opções, ele desliga o que é opcional e clica em "Salvar"; quando só tem "Aceitar", não clica em nada. Na aplicação, ele também mede na tela o destaque dos dois botões (B3), abre as explicações recolhidas (B5) e, depois de rejeitar, clica no que parece reabrir a escolha, como um ícone fixo, para ver se ela volta (B9). O robô da pesquisa (`python -m auditor.robo`) continua igual. Precisa do Playwright: `.venv\Scripts\python -m pip install -e ".[robo]"`. Sem ele, a análise funciona, e esses quesitos ficam para uma pessoa olhar. As fotos da tela ficam só na memória do programa, as das duas últimas visitas, e somem quando ele fecha.
- **O que ela procura no site:** nome, CNPJ, endereço e telefone do órgão, encarregado de dados, páginas de atendimento e endereços das políticas. Para isso, lê também até 5 páginas de privacidade do mesmo site, abertas no mesmo navegador do robô (sem ele, baixa só o que o servidor entrega). Cada achado mostra de onde veio e espera confirmação.
- **A leitura da política:** regras fixas, sem IA, procuram nas páginas lidas três coisas: se existe uma política que fala de cookies, em português (D1 e D2); se ela diz o prazo (D4); e se cita as empresas e os cookies vistos na visita (D5 e D9). Cada resposta vem com o trecho que a sustenta e um link que abre a página nele. O que falta sai como "Analisar", porque o texto pode dizer o mesmo de outro jeito. Ficam de fora o aviso de cookies, os menus e o que flutua sobre a página. Política em PDF não é lida e fica para uma pessoa, com o link; se algum documento não foi lido, a ferramenta não diz que algo falta. Só os trechos são guardados (`src/auditor/aplicacao/politica_publicada.py`).
- **O que ela sugere:** para os serviços de `dados/servicos-conhecidos.json`, o tipo, o papel da empresa, o prazo e o país, com a fonte quando a empresa publica. São sugestões da ferramenta, não decisões: uma pessoa confirma.
- **Empresas fora do catálogo:** a ferramenta sugere o uso pelo tipo de arquivo e pelo endereço. Lê também a página inicial de até 4 dessas empresas, respeitando o `robots.txt`, e mostra como cada uma se apresenta. Só o endereço da empresa é pedido; nada sobre o site analisado é enviado.
- **Quesitos:** a pesquisa usa os 31 do checklist; a aplicação mostra 21, só os que dá para verificar de forma objetiva. A auditoria responde 10; o teste dos botões sugere resposta em até 8 (B5 a B10, C1 e C2), com a foto ao lado; e a leitura da política, em 3, com o trecho ao lado. As situações são "Certo", "Corrigir", "Analisar" e "Não se aplica". O que a ferramenta não conseguiu ver sai "Analisar", com o texto "Não deu para testar". Validade dos cookies (A5), empresas chamadas (A7), encarregado (D6) e canal de pedidos (D7) aparecem como dados para a política nova; a forma de consentimento (B0), como resumo do banner. Finalidade clara (D3), bloqueio no navegador (D8) e base legal (E1) ficam em "O que a ferramenta não avalia". As sugestões do robô não mudam as conclusões da auditoria. O B3 medido na tela e as frases a mais do B11 (como "Ao utilizá-los, você concorda") também aparecem só como sugestão: a auditoria guardada continua com as regras da pesquisa.
- **Dado pessoal:** o WEC não avalia isso. A ferramenta estima pelo tipo do conteúdo, para uma pessoa confirmar.
- **Conteúdo dos cookies:** o programa lê o valor só para dizer o formato (um código, uma data). O valor não é guardado nem mostrado.
- **O que não dá para mudar:** "Rejeitar" não pode ser retirado, e "Aceitar" e "Rejeitar" têm sempre o mesmo tamanho e formato. As cores podem mudar; a ferramenta recomenda a mesma nos dois. Os opcionais começam desligados.
- **Não exibir:** só cinco textos de apoio podem ser escondidos: o título do banner e, na política, o resumo, "O que são cookies", a abertura da seção sobre as empresas e "O que mudou". O que a lei ou o Guia da ANPD pede pode ser reescrito, mas não escondido.
- **Base legal:** vem sugerida pela finalidade (legítimo interesse nos necessários, consentimento nos opcionais). A política mostra `[CONFERIR]` até alguém confirmar.
- **Textos:** vêm de modelos fixos, não de IA, e não são parecer jurídico.
- **Pacote incompleto:** enquanto faltar resposta, o nome do arquivo e as instruções trazem o aviso.
- **Quando o banner volta a perguntar:** só se mudar o uso dos dados (tipos, serviços, finalidade, papel ou prazo das empresas, ou o responsável). Correção de texto não faz o banner voltar.
- **Onde fica o trabalho:** no próprio navegador, um por vez, com botão para apagar. Limpar os dados do navegador apaga o trabalho.

Limites conhecidos do bloqueio:

- Não segura o que um script do próprio site envia por `fetch` ou `sendBeacon`, nem imagens em `srcset`.
- Não apaga cookies gravados no endereço de outras empresas nem os `HttpOnly`.
- Um site com política de segurança de conteúdo (CSP) pode precisar liberar o código.
- A auditoria vê só a página inicial: recursos de outras páginas precisam ser conferidos pela TI.
- Testado só no Chrome e em páginas fictícias. O pacote não foi instalado em nenhum site real.

O código da aplicação está em `src/auditor/aplicacao/` (regras e servidor) e `dados/aplicacao/` (telas).

## Coletar em lote

Precisa do Node.js e do WEC v5 instalados:

```powershell
npm config set "@EDPS:registry" "https://code.europa.eu/api/v4/projects/812/packages/npm/"
```
```powershell
npm install --global @EDPS/website-evidence-collector@5.0.0
```

A amostra é um CSV com as colunas `cod_ibge`, `municipio`, `url_oficial` e `exclusao_amostra` (sim ou não).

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

Os dados em `tests/dados` vêm de coletas reais, reduzidas e anonimizadas. Os testes de navegador usam páginas fictícias, sem sair deste computador, e são pulados se não houver Chrome ou Playwright.

## Licença

Ainda não definida.

## Bloqueio de cookies (protótipo)

Primeira versão da demonstração, anterior à aplicação. Para o uso normal, prefira `auditor abrir`.

Segura os recursos opcionais conhecidos (`dados/servicos-bloqueio.json`) até a pessoa escolher no banner. Para ver funcionando numa página fictícia, só neste computador:

```powershell
.venv\Scripts\python -m auditor.demonstracao
```

- O código entra no começo do `<head>`, antes de tudo. Nos scripts, vídeos e imagens opcionais escritos direto na página, troque `src` por `data-cookies-src`. Sem a troca, o arquivo ainda pode ser pedido ao terceiro, e o código avisa no console.
- Recurso não reconhecido é liberado, com aviso para a prefeitura, e o código sai marcado como incompleto.
- Ao retirar a permissão, apaga os cookies conhecidos gravados no endereço do site. Não consegue apagar os que ficam no endereço de terceiros nem os `HttpOnly`.
- Ao aceitar, a página fictícia acessa de verdade o Google e o YouTube.
