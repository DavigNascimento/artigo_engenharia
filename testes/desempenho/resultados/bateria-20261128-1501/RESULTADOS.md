# Resultados dos testes de desempenho: A (monolito) × B (microsserviços)

Bateria executada em 28/11/2026, das 15:01 às 18:07 (horário de Brasília), com
`testes/desempenho/executar.mjs`. Foram 48 execuções, nenhuma inválida.

**Ambiente:** notebook Intel Core 7 150U (12 threads, 16 GB), Windows 11, Docker Desktop 29.5.3
(VM com 12 CPUs e 7,6 GiB), k6 v2.4.0 em container na rede do Compose.
**Orçamento idêntico nas duas arquiteturas:** banco 1 CPU / 1 GiB + camada de aplicação
1 CPU / 1 GiB (`docker-compose.limites.yml`, divisão padrão). Nos microsserviços, a camada de
aplicação é dividida assim: gateway 0,15, agendamento 0,35, catálogo 0,15, clientes 0,15,
autenticação 0,10, pagamentos 0,05 e notificações 0,05.
**Valores:** média ± desvio-padrão de 3 repetições. Os dados brutos estão em `execucoes.csv`
e `medias.csv`, e também em `resultados.xlsx`.

## 1. Teste de carga (50 VUs, 5 min, 1 s de espera)

| Métrica | A · Monolito | B · Microsserviços | B/A |
|---|---|---|---|
| Vazão (req/s) | 143,8 ± 0,9 | 94,7 ± 9,6 | 0,66× |
| Latência média (ms) | 14,4 ± 2,0 | 199,3 ± 57,5 | 13,8× |
| p95 (ms) | 49,9 ± 12,9 | 630,3 ± 147,2 | 12,6× |
| p99 (ms) | 109,1 ± 13,2 | 908,3 ± 180,2 | 8,3× |
| p95 `GET /servicos` (ms) | 11,7 ± 2,2 | 125,7 ± 75,6 | 10,7× |
| p95 `POST /agendamentos` (ms) | 73,2 ± 16,1 | 791,3 ± 167,3 | 10,8× |
| Falhas (%) | 0 | 0,015 | — |
| CPU média somada (% de 1 núcleo) | 60,6 ± 3,2 | 80,9 ± 2,1 | 1,3× |
| Memória de pico somada (MiB) | 126,6 ± 1,7 | 296,9 ± 0,6 | 2,3× |
| Containers | 2 | 8 | 4× |

Com a mesma carga e o mesmo orçamento de CPU, B responde cerca de 13 vezes mais devagar.
Como cada VU espera a resposta antes da próxima iteração, isso também reduz a vazão em 34%.
B usa mais CPU e 2,3 vezes mais memória para fazer menos trabalho. O custo extra vem da
serialização HTTP/JSON entre serviços, de cada salto pelo gateway e de 7 runtimes Node em vez
de 1.

## 2. Teste de estresse (taxa de chegada em degraus de 30 s: 5 → 100 iterações/s)

| Métrica | A · Monolito | B · Microsserviços |
|---|---|---|
| Maior taxa sustentada (it/s)¹ | 93 ± 12 (100, 100, 80) | 20 ± 0 (20, 20, 20) |
| Degrau de ruptura (it/s) | 100 em 1 de 3 repetições; nas outras 2 não rompeu até o limite do teste | 30 nas 3 |
| Vazão de pico (req/s) | 291,6 ± 11,5 | 116,5 ± 9,1 |
| p95 no teste todo (ms) | 282 ± 287 | 2.884 ± 248 |
| Iterações descartadas pelo k6² | 100 ± 144 | 6.154 ± 598 |
| Falhas (%) | 0 | 0,29 ± 0,14 |

¹ Ruptura: p95 > 1 s, falhas > 5% ou vazão < 90% da oferecida no patamar do degrau.
² Iterações que o k6 não conseguiu iniciar porque todos os 150 VUs estavam ocupados esperando
respostas. É um sinal de saturação.

O ponto de ruptura de B (≈ 20–30 it/s ≈ 60–90 req/s) é cerca de 4 a 5 vezes menor que o de A
(≥ 80–100 it/s). Depois da ruptura, a vazão de B fica estável em ~100 req/s e a latência
passa de 2–3 s, mas quase não aparecem erros: o sistema enfileira em vez de falhar (gráfico
`03`).

## 3. Teste de pico (10 → 200 → 10 VUs)

| Métrica | A · Monolito | B · Microsserviços |
|---|---|---|
| p95 na base, 10 VUs (ms) | 38,3 ± 11,8 | 113,2 ± 21,8 |
| p95 durante o pico, 200 VUs (ms) | 591 ± 50 | 4.198 ± 530 |
| Falhas durante o pico (%) | 0 | 2,7 ± 1,0 |
| p95 na recuperação, 10 VUs (ms) | 30,0 ± 8,7 | 81,1 ± 14,7 |
| Tempo de recuperação³ | imediato (< 5 s) | imediato (< 5 s) |
| Vazão média no teste (req/s) | 121,2 ± 2,1 | 47,1 ± 1,9 |

³ Primeira janela de 5 s, após a volta a 10 VUs, com p95 ≤ 1,5 × p95 da base e sem falhas.

As duas arquiteturas se recuperam assim que a carga cai e não deixam efeito residual. Durante
o pico, porém, B fica com p95 de ~4 s e 2,7% de falhas, que são timeouts de 2 s entre serviços
(503). A continua sem falhas e com p95 abaixo de 0,6 s.

## 4. Latência e vazão

Ver as tabelas acima. Para cada execução, `execucoes.csv` traz média, p50, p90, p95, p99 e
máximo, no total e por endpoint.

## 5. Escalabilidade (50 VUs sem espera, 2 min)

| Instâncias | A: vazão (req/s) | A: p95 (ms) | B: vazão (req/s) | B: p95 (ms) |
|---|---|---|---|---|
| 1 | 269,6 ± 3,1 | 358 ± 10 | 82,7 ± 3,0 | 1.322 ± 59 |
| 2 | 220,0 ± 4,4 (0,82×) | 510 ± 2 | 100,7 ± 14,9 (1,22×) | 1.238 ± 212 |
| 3 | 209,3 ± 8,8 (0,78×) | 559 ± 40 | 92,2 ± 0,3 (1,11×) | 1.059 ± 25 |
| CPU adicionada por instância | +0,85 (app inteiro) | | +0,35 (só agendamento) | |
| Ganho por CPU adicionada (req/s por CPU) | −58 (x2), −36 (x3) | | +52 (x2), +14 (x3) | |

- **A** não ganha vazão com réplicas, e chega a perder (−18% a −22%). A camada de aplicação
  não era o gargalo: com 1 réplica, o app usa 51% de 1 núcleo (60% da sua cota de 0,85),
  enquanto o banco opera a ~85% de 1 CPU, com picos de 100%. Com 2 e 3 réplicas, o banco segue
  em ~86% e a CPU do app se divide entre as réplicas (37% + 33%; 28% × 3). Réplicas extras só
  aumentam a concorrência no banco (mais pools de conexões) e no gateway.
- **B** ganha até 22% com 2 réplicas do `agendamento`, que era o gargalo: com 1 réplica ele
  usava 27% de 1 núcleo, ou 78% da cota de 0,35, já perto do teto pelo efeito do CFS. O p95
  cai de 1,32 s para 1,06 s. O ganho para logo depois, porque o limite passa para o `catalogo`,
  que chega a 12% de 1 núcleo (80% da cota de 0,15) e é chamado em todas as listagens e
  criações. O banco (~30%) e o gateway (~4,5%) não são o gargalo em B. Escalar só o serviço
  quente é a vantagem característica de B, mas o ganho depende de onde está o gargalo.
  CPU por container: aba Execucoes, colunas `cpu_<container>_pct`.
- Com 2 réplicas, B teve 5,3% de falhas em 1 das 3 repetições (o mesmo apareceu no piloto). Por
  isso o desvio-padrão é alto.

## 6. Uso de recursos (`docker stats`)

| | A · Monolito | B · Microsserviços |
|---|---|---|
| Containers | 2 (app + banco) | 8 (gateway + 6 serviços + banco) |
| Memória de pico, carga (MiB) | 127 | 297 (2,3×) |
| Memória ociosa por processo Node | ~1 processo | 6 processos Node + Nginx |
| CPU média, carga (% de 1 núcleo) | 61 | 81 |

Gráficos `08` (CPU, memória e containers por teste) e `09` (CPU por container no teste de
carga).

## 7. Tolerância a falhas (20 VUs, 180 s; componente parado por ~50 s)

Na derrubada, A perde o container `app` (que contém o módulo de Pagamentos) e B perde o
container `pagamentos`. A taxa de sucesso abaixo vem de blocos de 1 s.

| Rota | A: antes | A: **durante** | A: depois | B: antes | B: **durante** | B: depois |
|---|---|---|---|---|---|---|
| `GET /servicos` | 100% | **0%** | 100% | 100% | **100%** | 100% |
| `POST /agendamentos` | 100% | **0%** | 100% | 100% | **99,8%** | 100% |
| `GET .../pagamento` | 100% | **0%** | 100% | 100% | **0%** | 100% |

| Tempo até a 1ª resposta OK após religar | A · Monolito | B · Microsserviços |
|---|---|---|
| `GET /servicos` | 1,9 ± 0,2 s | (não caiu) |
| `POST /agendamentos` | 2,1 ± 0,3 s | (não caiu) |
| `GET .../pagamento` | 2,3 ± 0,4 s | 12,7 ± 2,3 s |

**Isolamento de falha:** em B, só a funcionalidade de pagamento fica indisponível, e o resto
da aplicação continua respondendo normalmente. Em A, a aplicação inteira para. Em
contrapartida, A volta mais rápido (~2 s). Em B, o pagamento leva ~13 s para voltar, porque o
container tem só 0,05 CPU para reiniciar o Node e o Nginx precisa resolver o novo endereço
(`resolver valid=5s`).

Atenção: a taxa de falhas por contagem (A ≈ 2%, B ≈ 8%) engana. Com o app de A parado, cada
requisição espera o timeout de 3 s, então quase nenhuma requisição é feita durante a queda. Use
a disponibilidade por tempo (gráficos `10` e `11`).

## 8. Inicialização e deploy

| Métrica | A · Monolito | B · Microsserviços |
|---|---|---|
| Build completo sem cache (s) | 4,8 ± 1,1 | 10,4 ± 0,7 |
| Subida a frio, `up -d` até `/health` = 200 (s) | 4,0 ± 0,1 | 18,1 ± 0,8 |
| Reimplantação de alteração no Agendamento (s) | 3,5 ± 0,1 | 4,2 ± 0,4 |
| — build da imagem alterada (s) | 1,9 | 1,8 |
| — troca do container até saudável (s) | 1,6 | 2,3 |
| Indisponibilidade de `GET /servicos` durante o deploy (s) | 1,3 ± 0,1 | **0** |
| Indisponibilidade de `GET /agendamentos` durante o deploy (s) | 1,3 ± 0,1 | 0,9 ± 0,7 |

B sobe cerca de 4,5 vezes mais devagar, por causa da cadeia de healthchecks: banco → 6 serviços
→ gateway. Na reimplantação, porém, só o serviço alterado fica fora do ar, e o catálogo de
serviços continua disponível. Em A, toda a aplicação fica fora por ~1,3 s.

## Ameaças à validade (citar no artigo)

1. **Divisão de CPU entre serviços.** As cotas pequenas de B (0,05–0,35 CPU) sofrem com o
   escalonador CFS em períodos de 100 ms. Isso explica parte da latência alta de B, como já
   registrado em `METODOLOGIA.md`. Outra divisão de cotas mudaria os números de B.
2. **Healthcheck.** Para as cotas de 0,05 CPU ficarem saudáveis, os testes trocaram o
   healthcheck `node -e fetch(...)` por `wget`, nas duas arquiteturas (ver
   `testes/desempenho/README.md`).
3. **Variação entre repetições.** A rep 3 da carga em B (p95 797 ms contra ~550 ms) e a rep 1 do
   estresse em A (p95 607 ms contra 61–178 ms) destoam das demais. Isso é compatível com
   interferência no host (Docker Desktop no Windows, sem isolamento de CPU). Por isso usamos
   média ± desvio de 3 repetições.
4. **k6 e containers no mesmo host.** O k6 não tinha limite de CPU, mas a VM tem 12 CPUs e as
   aplicações usam no máximo ~2.
5. **Escalabilidade limitada por banco e gateway com cotas fixas.** O teste mede o ganho de
   escalar só a camada indicada, não o sistema inteiro.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `resultados.xlsx` | Planilha com as abas Leia-me, Medias, Execucoes, Estresse_janelas, Pico_janelas e Falhas_linha_tempo |
| `medias.csv` | Média, desvio-padrão, n e valores de cada métrica por teste e arquitetura |
| `execucoes.csv` | Uma linha por execução (48), com todas as métricas |
| `estresse_janelas.csv`, `pico_janelas.csv` | Séries temporais (média das 3 repetições) |
| `falhas_linha_tempo.csv` | Sucesso por endpoint, em blocos de 1 s, no teste de falhas |
| `graficos/NN_*.png` / `.pdf` | 12 gráficos; o PDF é vetorial, para o LaTeX |
| `<teste>/<config>/rep-N/` | Brutos: `k6.json`, `stats.jsonl`, `resultado.json` e `k6.csv.gz` (falhas) |
| `meta.json`, `execucao.log` | Parâmetros, ambiente e log da execução |
