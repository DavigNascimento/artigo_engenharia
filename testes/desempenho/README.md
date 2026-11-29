# Escalabilidade, tolerância a falhas e deploy

Complementa o benchmark de vazão e latência (`testes/benchmark/`) com três testes que ele não
cobre. Os três rodam com o **mesmo hardware, os mesmos endpoints, a mesma carga e o mesmo
orçamento de recursos** (`docker-compose.limites.yml`: banco 1 CPU / 1 GiB + camada de aplicação
1 CPU / 1 GiB). Cada teste é repetido 5 vezes, a ordem A/B alterna entre repetições e todo
teste começa com o banco vazio (`docker compose down -v`).

A suíte foi proposta por Pedro Henrique Moraes no PR #4. Lá ela também tinha testes de carga,
estresse e pico. Esses testes ficaram de fora porque se sobrepõem ao `testes/benchmark/`, que
tem o controle "monolito + gateway" e a condição sem limites.

| Arquivo | Função |
|---|---|
| `k6-desempenho.js` | Script k6 da escalabilidade e da tolerância a falhas. |
| `executar.mjs` | Orquestrador: sobe cada arquitetura com os limites, roda o k6 (imagem `grafana/k6` fixada por digest, na mesma rede do Compose), amostra `docker stats`, derruba componentes, mede subida e reimplantação. |
| `consolidar.py` | Gera os CSVs, a planilha `resultados.xlsx` e os gráficos (PNG e PDF), com média ± IC 95%. |
| `healthcheck-*.yml` | Override de healthcheck aplicado igualmente às duas arquiteturas (ver abaixo). |
| `resultados/<data-hora>/` | Saída de cada bateria. |

## Fluxos medidos

Em cada iteração de um usuário virtual (VU): `GET /servicos` (listar serviços),
`POST /agendamentos` (criar agendamento) e `POST /agendamentos/{id}/cancelar`, que libera o
horário para a próxima iteração. Cada VU tem barbeiro e cliente próprios, criados no setup,
e alterna entre 12 horários. No teste de falhas também é lido `GET /agendamentos/{id}/pagamento`
(módulo ou serviço de Pagamentos). Só entram nas métricas as requisições da fase de medição.
O aquecimento (15 s, 10 VUs) e o setup ficam de fora.

## Testes

| Teste | Perfil |
|---|---|
| Escalabilidade | 50 VUs sem espera por 2 min, com 1, 2 e 3 instâncias. A: réplicas do app inteiro atrás do mesmo Nginx (controle "monolito + gateway"). B: réplicas só do `agendamento` |
| Tolerância a falhas | 20 VUs por 180 s. Aos ~60 s, o container que contém Pagamentos é parado por ~50 s (A: `app`; B: `pagamentos`) e depois religado. A disponibilidade é medida em blocos de 1 s |
| Inicialização e deploy | Build completo sem cache; subida a frio (`up -d` até `/health` = 200); reimplantação de uma alteração no módulo Agendamento (A: rebuild e troca do app; B: só do serviço `agendamento`), com a indisponibilidade medida por sondagem a cada 100 ms |

## Executar

Pré-requisitos: Docker com Compose v2.24+, Node.js 20+, Python 3 com `matplotlib` e
`openpyxl`, `monolito/.env` e `microsservicos/.env` com a mesma `BARBERIA_PASSWORD`, imagens
construídas (`docker compose build` em cada pasta) e a porta escolhida livre.

```sh
PORTA=8090 node testes/desempenho/executar.mjs
python testes/desempenho/consolidar.py testes/desempenho/resultados/<data-hora>
```

Variáveis úteis: `TESTES` (lista separada por vírgula), `REPETICOES` (5), `REPLICAS` (1,2,3),
`DURACAO`, `VUS`, `AQUECIMENTO`, `SAIDA`, `PORTA` (8080). Uma bateria completa leva cerca de
2 h 30. O teste de inicialização cria um arquivo temporário em `src/agendamento/` de cada
arquitetura e o remove no fim. Se a execução for interrompida, apague
`*/src/agendamento/_marcador_deploy.js` e reconstrua as imagens.

## Decisões que afetam a comparação

- **Healthcheck por `wget`.** O healthcheck original dos `docker-compose.yml` executa
  `node -e "fetch(...)"`, que abre um processo Node a cada verificação. Com as cotas de
  0,05 CPU de `pagamentos` e `notificacoes`, cada verificação pode passar do timeout de 3 s
  (no Windows, esses containers nunca ficavam saudáveis). Os arquivos
  `healthcheck-monolito.yml` e `healthcheck-microsservicos.yml` trocam o comando pelo `wget`
  do BusyBox (mesma requisição a `/health`, custo desprezível) **nas duas arquiteturas**. Os
  arquivos do repositório não foram alterados. Por isso os tempos de subida desta suíte não
  são diretamente comparáveis aos do `testes/benchmark/`.
- O k6 roda em container **dentro da rede do Compose** (alvo `app:8080` ou `gateway:8080`),
  sem passar pelo encaminhamento de portas. O `/health` de prontidão é medido a partir do
  host, pela porta publicada.
- Na escalabilidade, o cenário A precisa de um balanceador para ter réplicas. Por isso usa o
  controle "monolito + gateway" (app 0,85 CPU + gateway 0,15 CPU = 1 CPU com uma réplica).
  Cada réplica extra acrescenta a sua cota: +0,85 CPU no A e +0,35 CPU no B. O orçamento
  cresce com as réplicas, e o banco continua com 1 CPU. O resultado é reportado também como
  ganho de vazão por CPU adicionada.
- No teste de falhas, derrubar o componente de Pagamentos no monolito significa derrubar o
  processo inteiro, porque os módulos rodam juntos. O teste mede o alcance da falha em cada
  arquitetura, não uma falha de mesma natureza.
- Use a disponibilidade por bloco de tempo, não a taxa de falhas por contagem. Com o app de A
  parado, cada requisição espera o timeout de 3 s, então quase nenhuma requisição é feita
  durante a queda e a contagem subestima a indisponibilidade.
- O `setup_data` do k6, que traz o token de login, é removido do `k6.json`.
