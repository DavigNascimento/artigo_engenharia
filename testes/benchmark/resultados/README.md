# Resultados usados no artigo

Execuções de 27/11/2026, na mesma máquina (AMD Ryzen 5 5500, 16 GB, Arch Linux, Docker 29.10),
com `PORTA=8090` e 5 repetições. Cada pasta tem `meta.json`, `resumo.md` e `resumo.csv`
(gerados por `resumir.mjs`) e os dados brutos por arquitetura, cenário e repetição.

| Pasta | Condição | Parâmetros |
|---|---|---|
| `1-principal/` | Mesmo orçamento (2 CPUs / 2 GiB), `docker-compose.limites.yml` | `read,write,mixed`, 30 s, `MEDIR_BUILD=1` |
| `2-rampa/` | Mesmo orçamento | `ramp`, 60 s, `START_RATE=10`, `TARGET_RATE=1000`, `VUS=50`, `MAX_VUS=300` |
| `3-sem-limites/` | Todos os `CPUS_*=12` e `MEM_*=2048m` | `read,write,mixed`, 30 s |

## Execuções refeitas

As duas falhas abaixo ocorreram na preparação dos dados (`setup` do k6), antes da medição, e
foram causadas pelas cotas pequenas de CPU dos microsserviços. As tentativas originais estão em
`falhas-descartadas/`.

- **`1-principal/microsservicos/mixed/rep-4`**: a original terminou com o código 107 do k6
  (exceção no setup: um cadastro de cliente recebeu 503). Foi refeita isoladamente
  (`1-principal-refazer-misto/`) e copiada para o lugar, com `repeticao: 4`.
- **`2-rampa/microsservicos`**: as 5 repetições originais terminaram com o código 100
  (setup passou dos 60 s padrão ao criar 300 barbeiros e clientes). Foram refeitas com
  `SETUP_TIMEOUT=600s` (`2-rampa-microsservicos/`) e copiadas para `2-rampa/`. O monolito e o
  monolito + gateway da rampa não foram refeitos; o tempo limite do setup não afeta a medição.

Os tokens de login gravados pelo k6 nos JSONs foram substituídos por `<token removido>`.
