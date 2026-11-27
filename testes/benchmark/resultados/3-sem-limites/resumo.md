# Resumo do benchmark

Commit: `a9e81708e4fd3b8252f801cc3945b777f79ae294` (com alterações não commitadas) · Docker 29.10.0 · AMD Ryzen 5 5500 (12 núcleos) · 5 repetições · aquecimento 15s · data dos agendamentos 2026-12-01

Valores: média ± IC 95% (t de Student) entre repetições.

## Cenário: read

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 40.04 ± 0.05 (n=5) | 40.04 ± 0.05 (n=5) | 40.04 ± 0.05 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 1.36 ± 0.04 (n=5) | 2.51 ± 0.04 (n=5) | 1.51 ± 0.17 (n=5) |
| p95 (ms) | 1.88 ± 0.06 (n=5) | 3.33 ± 0.06 (n=5) | 3.30 ± 3.35 (n=5) |
| p99 (ms) | 2.14 ± 0.10 (n=5) | 4.03 ± 0.25 (n=5) | 4.13 ± 5.04 (n=5) |
| p95 POST /agendamentos (ms) | - | - | - |
| p95 GET /agendamentos (ms) | 1.98 ± 0.07 (n=5) | 3.46 ± 0.11 (n=5) | 3.65 ± 4.04 (n=5) |
| p95 GET /disponibilidade (ms) | 1.13 ± 0.02 (n=5) | 1.80 ± 0.20 (n=5) | 2.31 ± 3.07 (n=5) |
| Tempo até /health 200 (s) | 3.21 ± 0.02 (n=5) | 6.41 ± 0.07 (n=5) | 4.69 ± 0.05 (n=5) |
| CPU média somada (%) | 13.79 ± 3.82 (n=5) | 30.23 ± 3.06 (n=5) | 12.64 ± 3.61 (n=5) |
| Memória pico somada (MiB) | 88.22 ± 9.34 (n=5) | 310 ± 6.40 (n=5) | 89.09 ± 1.80 (n=5) |

## Cenário: write

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 1362 ± 113 (n=5) | 757 ± 140 (n=5) | 1283 ± 195 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 3.41 ± 0.05 (n=5) | 5.89 ± 0.24 (n=5) | 3.53 ± 0.12 (n=5) |
| p95 (ms) | 4.93 ± 0.16 (n=5) | 10.63 ± 3.79 (n=5) | 5.05 ± 0.28 (n=5) |
| p99 (ms) | 11.18 ± 12.45 (n=5) | 17.35 ± 11.34 (n=5) | 11.56 ± 12.52 (n=5) |
| p95 POST /agendamentos (ms) | 5.23 ± 0.23 (n=5) | 12.25 ± 3.86 (n=5) | 5.46 ± 0.64 (n=5) |
| p95 GET /agendamentos (ms) | - | - | - |
| p95 GET /disponibilidade (ms) | - | - | - |
| Tempo até /health 200 (s) | 3.20 ± 0.01 (n=5) | 6.41 ± 0.10 (n=5) | 5.41 ± 1.28 (n=5) |
| CPU média somada (%) | 196 ± 12.16 (n=5) | 214 ± 32.62 (n=5) | 196 ± 27.00 (n=5) |
| Memória pico somada (MiB) | 163 ± 12.19 (n=5) | 374 ± 10.85 (n=5) | 170 ± 1.20 (n=5) |

## Cenário: mixed

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 333 ± 4.11 (n=5) | 318 ± 6.92 (n=5) | 333 ± 2.58 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 23.52 ± 0.59 (n=5) | 26.59 ± 0.97 (n=5) | 23.05 ± 0.49 (n=5) |
| p95 (ms) | 69.51 ± 1.02 (n=5) | 68.59 ± 1.43 (n=5) | 70.82 ± 0.57 (n=5) |
| p99 (ms) | 79.90 ± 2.42 (n=5) | 80.05 ± 2.43 (n=5) | 81.45 ± 1.21 (n=5) |
| p95 POST /agendamentos (ms) | 11.90 ± 0.82 (n=5) | 33.62 ± 14.09 (n=5) | 12.08 ± 0.48 (n=5) |
| p95 GET /agendamentos (ms) | 76.37 ± 1.83 (n=5) | 75.54 ± 1.85 (n=5) | 77.71 ± 1.00 (n=5) |
| p95 GET /disponibilidade (ms) | 34.99 ± 0.84 (n=5) | 39.15 ± 0.81 (n=5) | 34.17 ± 0.91 (n=5) |
| Tempo até /health 200 (s) | 3.19 ± 0.01 (n=5) | 6.38 ± 0.02 (n=5) | 4.68 ± 0.02 (n=5) |
| CPU média somada (%) | 170 ± 3.52 (n=5) | 197 ± 5.80 (n=5) | 180 ± 2.33 (n=5) |
| Memória pico somada (MiB) | 184 ± 8.08 (n=5) | 418 ± 6.79 (n=5) | 202 ± 10.73 (n=5) |
