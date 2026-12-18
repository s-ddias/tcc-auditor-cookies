# Origem dos dados

| Arquivo | Origem | Versão | Licença |
|---|---|---|---|
| `easyprivacy.txt` | Lista EasyPrivacy (https://easylist.to), cópia sem alterações da que vem no WEC v5.0.0 | 202602230940 | Ver https://easylist.to/pages/licence.html |
| `fornecedores.json` | Elaboração própria: finalidade de cookies e empresa de cada domínio, com a fonte em cada entrada. O campo `dados` vem do formato observado nas coletas do piloto, sem guardar valores. O campo `guarda` traz o prazo em que a empresa guarda os dados, ou onde encontrá-lo. O DuckDuckGo Tracker Radar (CC BY-NC-SA 4.0) foi só consultado para conferir o dono de domínios, não copiado | 0.3 | A do projeto |
| `cookie-db-pt.json` | Base de cookies com as categorias do Guia da ANPD. Parte da Open Cookie Database (Jaco Kwakman, cópia de 14/12/2026), com categorias traduzidas e entradas próprias. A fonte está em cada entrada | 0.1.2 | Apache 2.0, em `LICENSE-open-cookie-database.txt` |
| `servicos-conhecidos.json` | Elaboração própria, só para a aplicação: tipo sugerido, papel, prazo e país de cada serviço. A fonte está em cada entrada; quando a empresa não publica, o campo da fonte fica vazio. Consulta em 16/12/2026. Não é usado nas regras nem nos números da pesquisa | 0.1 | A do projeto |
| `servicos-bloqueio.json` | Elaboração própria: endereços que o código do banner reconhece e segura | 0.3 | A do projeto |

A Public Suffix List vem dentro da biblioteca `publicsuffixlist`, com a versão fixada no `pyproject.toml`.
