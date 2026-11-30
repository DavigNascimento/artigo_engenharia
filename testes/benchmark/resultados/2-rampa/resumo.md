# Resumo do benchmark

Commit: `a9e81708e4fd3b8252f801cc3945b777f79ae294` (com alterações não commitadas) · Docker 29.10.0 · AMD Ryzen 5 5500 (12 núcleos) · 5 repetições · aquecimento 15s · data dos agendamentos 2026-12-01

Valores: média ± IC 95% (t de Student) entre repetições.

## Cenário: ramp

| Métrica | monolito | microsservicos | monolito-gateway |
|---|---|---|---|
| Vazão (req/s) | 699 ± 48.87 (n=5) | 186 ± 10.84 (n=5) | 702 ± 4.59 (n=5) |
| Falhas (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| p50 (ms) | 226 ± 8.11 (n=5) | 1469 ± 91.79 (n=5) | 238 ± 5.73 (n=5) |
| p95 (ms) | 425 ± 49.62 (n=5) | 2199 ± 348 (n=5) | 426 ± 11.71 (n=5) |
| p99 (ms) | 820 ± 981 (n=5) | 2533 ± 355 (n=5) | 484 ± 5.92 (n=5) |
| p95 POST /agendamentos (ms) | 477 ± 123 (n=5) | 2220 ± 341 (n=5) | 459 ± 8.60 (n=5) |
| p95 GET /agendamentos (ms) | - | - | - |
| p95 GET /disponibilidade (ms) | - | - | - |
| Tempo até /health 200 (s) | 3.20 ± 0.02 (n=5) | 15.01 ± 0.15 (n=5) | 4.90 ± 0.04 (n=5) |
| CPU média somada (%) | 113 ± 7.45 (n=5) | 43.01 ± 0.22 (n=5) | 119 ± 2.40 (n=5) |
| Memória pico somada (MiB) | 151 ± 5.42 (n=5) | 373 ± 17.50 (n=5) | 172 ± 9.06 (n=5) |
