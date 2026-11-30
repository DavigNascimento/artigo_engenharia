# Resumo do benchmark

Commit: `a9e81708e4fd3b8252f801cc3945b777f79ae294` (com alterações não commitadas) · Docker 29.10.0 · AMD Ryzen 5 5500 (12 núcleos) · 5 repetições · aquecimento 15s · data dos agendamentos 2026-12-01

Valores: média ± IC 95% (t de Student) entre repetições.

## Cenário: read

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 40.04 ± 0.05 (n=5) | 40.05 ± 0.04 (n=5) | 40.05 ± 0.04 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 1.33 ± 0.05 (n=5) | 2.84 ± 0.44 (n=5) | 1.50 ± 0.07 (n=5) |
| p95 (ms) | 1.91 ± 0.01 (n=5) | 55.89 ± 26.36 (n=5) | 2.10 ± 0.04 (n=5) |
| p99 (ms) | 2.11 ± 0.05 (n=5) | 95.95 ± 54.26 (n=5) | 3.01 ± 1.06 (n=5) |
| p95 POST /agendamentos (ms) | - | - | - |
| p95 GET /agendamentos (ms) | 2.00 ± 0.03 (n=5) | 68.92 ± 18.16 (n=5) | 2.20 ± 0.03 (n=5) |
| p95 GET /disponibilidade (ms) | 1.12 ± 0.03 (n=5) | 27.75 ± 48.11 (n=5) | 1.20 ± 0.03 (n=5) |
| Tempo até /health 200 (s) | 3.20 ± 0.02 (n=5) | 14.81 ± 0.62 (n=5) | 4.92 ± 0.03 (n=5) |
| CPU média somada (%) | 11.25 ± 1.29 (n=5) | 27.30 ± 4.36 (n=5) | 10.54 ± 2.79 (n=5) |
| Memória pico somada (MiB) | 83.18 ± 9.83 (n=5) | 271 ± 8.98 (n=5) | 94.86 ± 6.67 (n=5) |

## Cenário: write

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 839 ± 143 (n=5) | 179 ± 16.43 (n=5) | 918 ± 8.79 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 3.48 ± 0.15 (n=5) | 7.73 ± 0.84 (n=5) | 3.53 ± 0.02 (n=5) |
| p95 (ms) | 32.65 ± 1.39 (n=5) | 93.31 ± 0.69 (n=5) | 31.04 ± 0.29 (n=5) |
| p99 (ms) | 39.97 ± 0.85 (n=5) | 102 ± 2.71 (n=5) | 38.78 ± 0.38 (n=5) |
| p95 POST /agendamentos (ms) | 35.47 ± 0.47 (n=5) | 94.38 ± 1.31 (n=5) | 34.10 ± 0.30 (n=5) |
| p95 GET /agendamentos (ms) | - | - | - |
| p95 GET /disponibilidade (ms) | - | - | - |
| Tempo até /health 200 (s) | 3.19 ± 0.00 (n=5) | 15.37 ± 1.03 (n=5) | 4.90 ± 0.05 (n=5) |
| CPU média somada (%) | 127 ± 17.25 (n=5) | 62.24 ± 3.62 (n=5) | 142 ± 5.44 (n=5) |
| Memória pico somada (MiB) | 132 ± 6.55 (n=5) | 317 ± 18.26 (n=5) | 142 ± 2.69 (n=5) |

## Cenário: mixed

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 312 ± 2.60 (n=5) | 119 ± 5.10 (n=5) | 292 ± 5.10 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 24.17 ± 0.35 (n=5) | 90.66 ± 2.15 (n=5) | 28.68 ± 0.69 (n=5) |
| p95 (ms) | 79.29 ± 0.68 (n=5) | 196 ± 2.71 (n=5) | 83.35 ± 3.28 (n=5) |
| p99 (ms) | 101 ± 2.01 (n=5) | 290 ± 10.07 (n=5) | 105 ± 3.15 (n=5) |
| p95 POST /agendamentos (ms) | 13.25 ± 0.29 (n=5) | 279 ± 52.65 (n=5) | 84.82 ± 8.48 (n=5) |
| p95 GET /agendamentos (ms) | 91.98 ± 1.46 (n=5) | 194 ± 4.93 (n=5) | 95.40 ± 2.72 (n=5) |
| p95 GET /disponibilidade (ms) | 44.94 ± 2.55 (n=5) | 104 ± 2.76 (n=5) | 51.27 ± 2.86 (n=5) |
| Tempo até /health 200 (s) | 3.20 ± 0.02 (n=5) | 15.52 ± 1.69 (n=5) | 5.90 ± 2.79 (n=5) |
| CPU média somada (%) | 159 ± 3.68 (n=5) | 58.10 ± 2.84 (n=5) | 141 ± 3.24 (n=5) |
| Memória pico somada (MiB) | 161 ± 9.71 (n=5) | 332 ± 8.72 (n=5) | 159 ± 5.05 (n=5) |
