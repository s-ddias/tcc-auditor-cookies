# Origem dos dados

| Arquivo | Origem | Versão | Licença |
|---|---|---|---|
| `easyprivacy.txt` | Lista EasyPrivacy (https://easylist.to), cópia sem alterações da que vem no WEC v5.0.0 | 202602230940 | Ver https://easylist.to/pages/licence.html |
| `fornecedores.json` | Elaboração própria: finalidade de cookies e empresa de cada domínio, com a fonte em cada entrada. O campo `dados` vem do formato observado nas coletas do piloto, sem guardar valores. O campo `guarda` traz o prazo em que a empresa guarda os dados, ou onde encontrá-lo. O DuckDuckGo Tracker Radar (CC BY-NC-SA 4.0) foi só consultado para conferir o dono de domínios, não copiado | 0.3 | A do projeto |

A Public Suffix List vem dentro da biblioteca `publicsuffixlist`, com a versão fixada no `pyproject.toml`.
