# Testes de desempenho: cenário A (monolito) × cenário B (microsserviços)

Suíte que executa, com o **mesmo hardware, os mesmos endpoints, a mesma carga e o mesmo
orçamento de recursos** (`docker-compose.limites.yml`: banco 1 CPU / 1 GiB + camada de
aplicação 1 CPU / 1 GiB), os testes de desempenho usados na seção de Resultados do artigo.
Cada teste é repetido 3 vezes; a ordem A/B alterna entre repetições e todo teste começa com
o banco vazio (`docker compose down -v`).

| Arquivo | Função |
|---|---|
| `k6-desempenho.js` | Script k6 único (carga, estresse, pico, escalabilidade e falhas). |
| `executar.mjs` | Orquestrador: sobe cada arquitetura com os limites, roda o k6 (imagem `grafana/k6` fixada por digest, na mesma rede do Compose), amostra `docker stats`, derruba componentes, mede subida e reimplantação. |
| `consolidar.py` | Gera os CSVs, a planilha `resultados.xlsx` e os gráficos (PNG e PDF). |
| `healthcheck-*.yml` | Override de healthcheck aplicado igualmente às duas arquiteturas (ver abaixo). |
| `resultados/<data-hora>/` | Saída de cada bateria. |

## Fluxos medidos

Em cada iteração de um usuário virtual (VU): `GET /servicos` (listar serviços),
`POST /agendamentos` (criar agendamento) e `POST /agendamentos/{id}/cancelar`, que libera o
horário para a próxima iteração. Cada VU tem barbeiro e cliente próprios, criados no setup,
e alterna entre 12 horários. No teste de falhas também é lido `GET /agendamentos/{id}/pagamento`
(módulo/serviço de Pagamentos). Só entram nas métricas as requisições da fase de medição.
O aquecimento (15 s, 10 VUs) e o setup ficam de fora.

## Testes

| # | Teste | Perfil |
|---|---|---|
| 1 | Carga | 50 VUs constantes por 5 min, 1 s de espera entre iterações |
| 2 | Estresse | Taxa de chegada (iterações/s) crescente em degraus de 30 s até a ruptura (p95 > 1 s, falhas > 5% ou vazão < 90% da oferecida) |
| 3 | Pico | 10 VUs (60 s) → 200 VUs em 10 s (60 s) → 10 VUs (90 s); mede o tempo de recuperação |
| 4 | Latência e vazão | Média, p50, p90, p95, p99 e req/s, no total e por endpoint, em todos os testes acima |
| 5 | Escalabilidade | 50 VUs sem espera por 2 min, com 1, 2 e 3 instâncias. A: réplicas do app inteiro atrás do mesmo Nginx (controle "monolito + gateway"). B: réplicas só do `agendamento` |
| 6 | Recursos | CPU, memória e número de containers via `docker stats` (~2 s) durante todos os testes de carga |
| 7 | Tolerância a falhas | 20 VUs por 180 s; aos ~60 s o componente que contém Pagamentos é parado por ~50 s (A: `app`; B: `pagamentos`) e depois religado |
| 8 | Inicialização e deploy | Build completo sem cache; subida a frio (`up -d` até `/health` = 200); reimplantação de uma alteração no módulo Agendamento (A: rebuild e troca do app; B: só do serviço `agendamento`), com a indisponibilidade medida por sondagem a cada 100 ms |

## Executar

Pré-requisitos: Docker Desktop, Node.js 20+, Python 3 com `matplotlib` e `openpyxl`,
`monolito/.env` e `microsservicos/.env` com a mesma `BARBERIA_PASSWORD`, porta 8080 livre.
As imagens precisam estar construídas (`docker compose build` em cada pasta).

```powershell
node testes/desempenho/executar.mjs
python testes/desempenho/consolidar.py testes/desempenho/resultados/<data-hora>
```

Variáveis úteis: `TESTES` (lista separada por vírgula), `REPETICOES` (3), `REPLICAS` (1,2,3),
`ESTAGIOS_ESTRESSE`, `DURACAO`, `VUS`, `AQUECIMENTO`, `SAIDA`.

## Decisões que afetam a comparação

- **Healthcheck por `wget`.** O healthcheck original dos `docker-compose.yml` executa
  `node -e "fetch(...)"`, que custa cerca de 0,3 s de CPU por verificação. Com as cotas da
  divisão padrão dos microsserviços (0,05 CPU para `pagamentos` e `notificacoes`), cada
  verificação levou mais que o timeout de 3 s, e esses containers nunca ficavam saudáveis
  nesta máquina. Os arquivos `healthcheck-monolito.yml` e `healthcheck-microsservicos.yml`
  trocam o comando pelo `wget` do BusyBox (mesma requisição a `/health`, custo desprezível)
  **nas duas arquiteturas**. Os arquivos do repositório não foram alterados.
- **Final de linha.** Num clone no Windows com `core.autocrlf=true`, o script
  `microsservicos/db/init/01-bancos.sh` sai com CRLF e o Postgres não consegue executá-lo.
  Ele precisa estar com LF; o conteúdo versionado não muda.
- O k6 roda em container **dentro da rede do Compose** (alvo `app:8080` ou `gateway:8080`),
  sem passar pelo encaminhamento de portas do Docker Desktop, para que esse encaminhamento
  não vire gargalo. O `/health` de prontidão é medido a partir do host, pela porta 8080.
- Na escalabilidade, o cenário A precisa de um balanceador para ter réplicas. Por isso usa o
  controle "monolito + gateway" (app 0,85 CPU + gateway 0,15 CPU = 1 CPU com uma réplica).
  Cada réplica extra acrescenta a sua cota: +0,85 CPU no A, +0,35 CPU no B. O resultado é
  reportado também como ganho de vazão por CPU adicionada.
