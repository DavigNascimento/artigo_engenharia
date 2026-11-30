# Resultados usados no artigo

Bateria de 29/11/2026 (17:53 às 19:52, horário de Brasília), na mesma máquina do
`testes/benchmark/` (AMD Ryzen 5 5500, 16 GB, Arch Linux, Docker 29.10), com `PORTA=8090`,
5 repetições e o commit `8c19fa5`. Gerada com:

```sh
PORTA=8090 node testes/desempenho/executar.mjs
python testes/desempenho/consolidar.py testes/desempenho/resultados/bateria
```

| Pasta | Conteúdo |
|---|---|
| `bateria/` | Escalabilidade (1, 2 e 3 instâncias), tolerância a falhas e inicialização/deploy, com `meta.json`, `execucao.log`, `medias.csv` (média, desvio-padrão e IC 95%), `execucoes.csv`, `falhas_linha_tempo.csv`, `resultados.xlsx`, `graficos/` e os dados brutos por teste, configuração e repetição |
| `refazer-monolito-x2/` | Execução refeita (ver abaixo). Só a do monolito foi aproveitada; a dos microsserviços, que o executor roda junto, ficou de fora |
| `falhas-descartadas/` | A execução original que foi substituída |

## Execução refeita

- **`bateria/escalabilidade/monolito-x2/rep-1`**: a original teve 37,65% de falhas, porque
  quase metade das listagens e criações de agendamento falhou. As outras 29 execuções da
  escalabilidade tiveram 0% de falhas. Os containers já tinham sido removidos, então a causa
  não foi identificada. Como as falhas rápidas também contam como requisições, a vazão
  dessa execução ficou inflada (1.488 req/s). Ela foi refeita isoladamente
  (`TESTES=escalabilidade REPETICOES=1 REPLICAS=2`), com 0% de falhas, e copiada para o
  lugar. A original está em `falhas-descartadas/`. O mesmo critério do benchmark foi usado:
  uma execução com mais de 1% de falhas fora de um teste de falha é inválida.
- O `meta.json` de `refazer-monolito-x2/` marca `alteracoesNaoCommitadas: true` só porque a
  pasta `bateria/` ainda não estava versionada; os scripts eram os do commit `8c19fa5`. O
  executor passou a ignorar a pasta de resultados nessa verificação.

## Leitura dos números

- **Escalabilidade:** o monolito usa o controle "monolito + gateway" (réplicas atrás do mesmo
  Nginx). O banco de dados ficou acima de 90% do seu núcleo em todas as configurações do
  monolito, e as réplicas não aumentaram a vazão. Nos microsserviços, o `agendamento` estava a
  89% da sua cota com 1 instância. Com 2 instâncias, o `catalogo` chegou a 88% da cota e passou
  a ser o limite. CPU por container: colunas `cpu_<container>_pct` de `execucoes.csv`.
- **Falhas:** use as colunas `sucesso_durante_*` (blocos de 1 s inteiros dentro da queda), não
  a taxa de falhas por contagem.
- **Deploy:** a sonda consulta `GET /servicos` e `GET /agendamentos` a cada 100 ms, com prazo
  de 1,5 s por requisição. Nos microsserviços, nenhuma consulta falhou durante a troca do
  `agendamento`; a sonda não registra quanto essas consultas demoraram.
- **Subida:** os tempos de subida desta suíte usam o healthcheck por `wget` e não são
  comparáveis aos do `testes/benchmark/`. O artigo usa os do benchmark.
