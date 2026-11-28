#!/usr/bin/env node
// Executor dos testes de desempenho do artigo: cenário A (monolito) × cenário B (microsserviços),
// mesmo hardware, mesmos endpoints, mesma carga e mesmo orçamento de recursos
// (docker-compose.limites.yml: 2 CPUs / 2 GiB no total).
//
//   node testes/desempenho/executar.mjs
//
// Testes (variável TESTES, padrão = todos, nesta ordem):
//   carga          50 VUs constantes por 5 min (listar serviços + criar agendamento)
//   estresse       taxa de chegada crescente em degraus até a ruptura
//   pico           10 VUs -> 200 VUs (salto) -> 10 VUs, mede a recuperação
//   escalabilidade 1, 2 e 3 instâncias (monolito: app inteiro; microsserviços: só agendamento)
//   falhas         derruba o componente de Pagamentos durante a carga
//   inicializacao  tempo de subida completa, build sem cache e reimplantação de uma alteração
// Latência/throughput e uso de recursos (docker stats) são coletados em todos os testes de carga.
//
// Outras variáveis: REPETICOES (3), SAIDA (testes/desempenho/resultados/<data-hora>),
// REPLICAS (1,2,3), PORTA (8080), K6_IMAGEM.

import { spawn } from "node:child_process";
import { mkdir, readFile, writeFile, rm } from "node:fs/promises";
import { existsSync, createWriteStream } from "node:fs";
import os from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const aqui = dirname(fileURLToPath(import.meta.url));
const raiz = resolve(aqui, "../..");
const k6Imagem = process.env.K6_IMAGEM ||
  "grafana/k6@sha256:3d8e5c7f1d53ec59408c2ffbd9943602a0985ffcbd4a2430ec00f3ffca89796e";
const lista = (valor, padrao) => (valor || padrao).split(",").map((s) => s.trim()).filter(Boolean);
const testes = lista(process.env.TESTES, "carga,estresse,pico,escalabilidade,falhas,inicializacao");
const repeticoes = Number(process.env.REPETICOES || 3);
const replicas = lista(process.env.REPLICAS, "1,2,3").map(Number);
const porta = process.env.PORTA || "8080";
process.env.PORTA = porta;
const carimbo = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const saida = resolve(process.env.SAIDA || join(aqui, "resultados", carimbo));

// Cenário A e B. "alvo" é o endereço que o k6 usa dentro da rede do Compose (o k6 roda em
// container na mesma rede, sem passar pelo encaminhamento de portas do Docker Desktop).
const arquiteturas = {
  monolito: {
    pasta: "monolito", projeto: "bench-monolito",
    arquivos: ["docker-compose.yml", "docker-compose.limites.yml", "../testes/desempenho/healthcheck-monolito.yml"],
    rede: "bench-monolito_default", alvo: "http://app:8080",
    componenteFalha: "app", servicoDeploy: "app"
  },
  microsservicos: {
    pasta: "microsservicos", projeto: "bench-microsservicos",
    arquivos: ["docker-compose.yml", "docker-compose.limites.yml", "../testes/desempenho/healthcheck-microsservicos.yml"],
    rede: "bench-microsservicos_interno", alvo: "http://gateway:8080",
    componenteFalha: "pagamentos", servicoDeploy: "agendamento"
  }
};
// Escalabilidade: o monolito precisa de um balanceador para ter réplicas, então usa o controle
// "monolito + gateway" (mesmo Nginx dos microsserviços; app 0,85 CPU + gateway 0,15 CPU = 1 CPU).
const escalaveis = {
  monolito: {
    ...arquiteturas.monolito,
    arquivos: ["docker-compose.yml", "docker-compose.gateway.yml", "docker-compose.limites.yml",
      "docker-compose.gateway-limites.yml", "../testes/desempenho/healthcheck-monolito.yml"],
    alvo: "http://gateway:8080", servicoEscalado: "app", cpuPorReplica: 0.85
  },
  microsservicos: { ...arquiteturas.microsservicos, servicoEscalado: "agendamento", cpuPorReplica: 0.35 }
};

function log(mensagem) {
  console.log(`[${new Date().toISOString().slice(11, 19)}] ${mensagem}`);
}
const esperar = (ms) => new Promise((done) => setTimeout(done, ms));

function executar(comando, args, opcoes = {}) {
  return new Promise((done, fail) => {
    const filho = spawn(comando, args, { stdio: ["ignore", "pipe", "pipe"], ...opcoes });
    let out = "";
    let err = "";
    filho.stdout.on("data", (parte) => { out += parte; });
    filho.stderr.on("data", (parte) => { err += parte; opcoes.aoErro?.(err); });
    filho.on("error", fail);
    filho.on("close", (codigo) => done({ codigo, saida: out, erro: err }));
  });
}

async function compose(arq, ...args) {
  const arquivos = arq.arquivos.flatMap((a) => ["-f", a]);
  const r = await executar("docker", ["compose", "-p", arq.projeto, ...arquivos, ...args], { cwd: join(raiz, arq.pasta) });
  if (r.codigo !== 0) throw new Error(`docker compose ${args.join(" ")} (${arq.projeto}) falhou:\n${r.erro}`);
  return r.saida;
}

async function lerEnv(pasta) {
  const arquivo = join(raiz, pasta, ".env");
  if (!existsSync(arquivo)) throw new Error(`Crie ${arquivo} a partir do .env.example.`);
  return Object.fromEntries((await readFile(arquivo, "utf8")).split(/\r?\n/)
    .filter((l) => l.includes("=") && !l.trim().startsWith("#"))
    .map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
}

function proximaDataAberta() {
  const hoje = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit"
  }).format(new Date());
  const [a, m, d] = hoje.split("-").map(Number);
  const data = new Date(Date.UTC(a, m - 1, d + 2));
  while (data.getUTCDay() === 0 || data.getUTCDay() === 1) data.setUTCDate(data.getUTCDate() + 1);
  return data.toISOString().slice(0, 10);
}

async function status(caminho, opcoes = {}) {
  try {
    const r = await fetch(`http://127.0.0.1:${porta}${caminho}`, { signal: AbortSignal.timeout(1500), ...opcoes });
    await r.arrayBuffer();
    return r.status;
  } catch {
    return 0;
  }
}

async function esperarSaude(timeoutMs = 240_000) {
  const inicio = performance.now();
  while (performance.now() - inicio < timeoutMs) {
    if (await status("/health") === 200) return performance.now() - inicio;
    await esperar(100);
  }
  throw new Error("A aplicação não respondeu 200 em /health a tempo.");
}

async function esperarReplicasSaudaveis(arq, servico, n, timeoutMs = 180_000) {
  const limite = Date.now() + timeoutMs;
  while (Date.now() < limite) {
    const linhas = (await compose(arq, "ps", servico, "--format", "{{.Health}}")).split("\n").filter(Boolean);
    if (linhas.length === n && linhas.every((h) => h === "healthy")) return;
    await esperar(500);
  }
  throw new Error(`${servico} não ficou com ${n} réplicas saudáveis.`);
}

// Amostra CPU e memória de cada container (~a cada 2 s, o tempo do próprio docker stats).
function amostrarStats(arq, arquivo) {
  const destino = createWriteStream(arquivo);
  let ativo = true;
  const ciclo = (async () => {
    const ids = (await compose(arq, "ps", "-q")).split("\n").filter(Boolean);
    while (ativo) {
      const r = await executar("docker", ["stats", "--no-stream", "--format", "{{json .}}", ...ids]);
      const instante = Date.now();
      for (const linha of r.saida.split("\n").filter(Boolean)) {
        try { destino.write(`${JSON.stringify({ instante, ...JSON.parse(linha) })}\n`); } catch { /* linha parcial */ }
      }
      await esperar(500);
    }
  })();
  return async () => { ativo = false; await ciclo; destino.end(); };
}

function rodarK6(arq, pasta, env, { csv = false, aoErro } = {}) {
  const variaveis = { ...env, BASE_URL: arq.alvo, SAIDA_JSON: "/saida/k6.json" };
  const args = ["run", "--rm", "--network", arq.rede,
    "-v", `${aqui}:/scripts:ro`, "-v", `${pasta}:/saida`,
    ...(csv ? ["-e", "K6_CSV_TIME_FORMAT=unix_milli"] : []),
    k6Imagem, "run", "--quiet", "--no-color",
    ...(csv ? ["--out", "csv=/saida/k6.csv.gz"] : []),
    ...Object.entries(variaveis).flatMap(([k, v]) => ["-e", `${k}=${v}`]),
    "/scripts/k6-desempenho.js"];
  return executar("docker", args, { aoErro });
}

async function subir(arq) {
  await compose(arq, "down", "-v", "--remove-orphans");
  const t0 = performance.now();
  await compose(arq, "up", "-d");
  await esperarSaude();
  return performance.now() - t0;
}

async function contarContainers(arq) {
  return (await compose(arq, "ps", "-q")).split("\n").filter(Boolean).length;
}

// ---------------------------------------------------------------------------------------
// Um teste k6 completo (carga, estresse, pico, escalabilidade, falhas) numa arquitetura
// ---------------------------------------------------------------------------------------
async function rodada({ teste, nomeArq, arq, rep, envBase, extraEnv = {}, rotulo, antesK6, durante }) {
  const pasta = join(saida, teste, rotulo || nomeArq, `rep-${rep}`);
  await mkdir(pasta, { recursive: true });
  log(`${teste} · ${rotulo || nomeArq} · rep ${rep}`);
  const resultado = { teste, arquitetura: nomeArq, rotulo: rotulo || nomeArq, repeticao: rep, inicio: new Date().toISOString() };
  try {
    resultado.tempoAteProntoMs = await subir(arq);
    if (antesK6) Object.assign(resultado, await antesK6());
    resultado.containers = await contarContainers(arq);
    const parar = amostrarStats(arq, join(pasta, "stats.jsonl"));
    resultado.k6InicioEpochMs = Date.now();
    // O k6 escreve SETUP_CONCLUIDO no stderr ao fim do setup; eventos do teste contam a partir daí.
    let setupPronto;
    const setupConcluido = new Promise((done) => { setupPronto = done; });
    const k6 = rodarK6(arq, pasta, { ...envBase, TESTE: teste, ...extraEnv }, {
      csv: teste === "falhas",
      aoErro: (texto) => { if (texto.includes("SETUP_CONCLUIDO")) setupPronto(Date.now()); }
    });
    k6.then(() => setupPronto(null));
    if (durante) {
      resultado.medicaoInicioEpochMs = await setupConcluido;
      if (!resultado.medicaoInicioEpochMs) throw new Error("o k6 terminou antes de concluir o setup");
      resultado.eventos = await durante();
    }
    const r = await k6;
    await parar();
    resultado.k6Codigo = r.codigo;
    process.stdout.write(`   ${r.saida.trim()}\n`);
    if (!existsSync(join(pasta, "k6.json"))) throw new Error(`k6 não gravou k6.json: ${r.erro.slice(-800)}`);
    // 0 = ok; 99 = algum limite informativo violado (a rodada vale). Outros códigos = rodada inválida.
    if (r.codigo !== 0 && r.codigo !== 99) resultado.erro = `k6 saiu com código ${r.codigo}: ${r.erro.slice(-1500)}`;
  } catch (erro) {
    resultado.erro = String(erro.message).slice(-2000);
    log(`   rodada falhou: ${resultado.erro.split("\n")[0]}`);
  } finally {
    resultado.fim = new Date().toISOString();
    await writeFile(join(pasta, "resultado.json"), JSON.stringify(resultado, null, 2));
    await compose(arq, "down", "-v", "--remove-orphans").catch(() => {});
  }
}

// Alterna a ordem A/B entre repetições para não favorecer quem roda primeiro.
const ordem = (rep) => (rep % 2 === 1 ? ["monolito", "microsservicos"] : ["microsservicos", "monolito"]);

async function testeK6(teste, envBase) {
  for (let rep = 1; rep <= repeticoes; rep += 1) {
    for (const nomeArq of ordem(rep)) {
      await rodada({ teste, nomeArq, arq: arquiteturas[nomeArq], rep, envBase: envBase[nomeArq] });
    }
  }
}

async function testeEscalabilidade(envBase) {
  for (let rep = 1; rep <= repeticoes; rep += 1) {
    for (const nomeArq of ordem(rep)) {
      const arq = escalaveis[nomeArq];
      for (const n of replicas) {
        await rodada({
          teste: "escalabilidade", nomeArq, arq, rep, envBase: envBase[nomeArq], rotulo: `${nomeArq}-x${n}`,
          antesK6: async () => {
            // Sobe 1 réplica (migração sem concorrência) e depois escala para n.
            if (n > 1) {
              await compose(arq, "up", "-d", "--no-recreate", "--scale", `${arq.servicoEscalado}=${n}`);
              await esperarReplicasSaudaveis(arq, arq.servicoEscalado, n);
              await esperar(6000); // resolver do Nginx (valid=5s) passa a enxergar as réplicas novas
            }
            return { replicas: n, servicoEscalado: arq.servicoEscalado, cpuPorReplica: arq.cpuPorReplica };
          }
        });
      }
    }
  }
}

async function testeFalhas(envBase) {
  const atrasoQuedaMs = Number(process.env.FALHA_APOS_MS || 60_000);
  const duracaoQuedaMs = Number(process.env.FALHA_DURACAO_MS || 50_000);
  for (let rep = 1; rep <= repeticoes; rep += 1) {
    for (const nomeArq of ordem(rep)) {
      const arq = arquiteturas[nomeArq];
      await rodada({
        teste: "falhas", nomeArq, arq, rep, envBase: envBase[nomeArq],
        extraEnv: { AQUECIMENTO: "0", DURACAO: "180s", VUS: "20" },
        durante: async () => {
          await esperar(atrasoQuedaMs);
          const quedaEpochMs = Date.now();
          await compose(arq, "stop", arq.componenteFalha);
          const quedaConcluidaEpochMs = Date.now();
          await esperar(duracaoQuedaMs);
          const religarEpochMs = Date.now();
          await compose(arq, "start", arq.componenteFalha);
          const religadoEpochMs = Date.now();
          return { componente: arq.componenteFalha, quedaEpochMs, quedaConcluidaEpochMs, religarEpochMs, religadoEpochMs };
        }
      });
    }
  }
}

// ---------------------------------------------------------------------------------------
// Inicialização e reimplantação
// ---------------------------------------------------------------------------------------
// Sonda a disponibilidade de rotas a cada 100 ms durante a reimplantação.
function sondar(token) {
  const rotas = { listar_servicos: "/servicos", listar_agendamentos: "/agendamentos" };
  const amostras = [];
  let ativo = true;
  const ciclo = (async () => {
    while (ativo) {
      const instante = Date.now();
      const resultados = await Promise.all(Object.entries(rotas).map(async ([nome, caminho]) =>
        [nome, await status(caminho, { headers: { Authorization: `Bearer ${token}` } })]));
      amostras.push({ instante, ...Object.fromEntries(resultados) });
      await esperar(100);
    }
  })();
  return async () => {
    ativo = false;
    await ciclo;
    const resumo = {};
    for (const nome of Object.keys(rotas)) {
      let indisponivelMs = 0;
      for (let i = 1; i < amostras.length; i += 1) {
        if (amostras[i - 1][nome] !== 200) indisponivelMs += amostras[i].instante - amostras[i - 1].instante;
      }
      resumo[nome] = {
        amostras: amostras.length,
        falhas: amostras.filter((a) => a[nome] !== 200).length,
        indisponivelMs
      };
    }
    return resumo;
  };
}

async function testeInicializacao(envBase) {
  const marcadores = [];
  try {
    for (let rep = 1; rep <= repeticoes; rep += 1) {
      for (const nomeArq of ordem(rep)) {
        const arq = arquiteturas[nomeArq];
        const pasta = join(saida, "inicializacao", nomeArq, `rep-${rep}`);
        await mkdir(pasta, { recursive: true });
        log(`inicializacao · ${nomeArq} · rep ${rep}`);
        const r = { teste: "inicializacao", arquitetura: nomeArq, repeticao: rep };
        try {
          // 1) Build completo sem cache (todas as imagens da arquitetura).
          await compose(arq, "down", "-v", "--remove-orphans");
          let t = performance.now();
          await compose(arq, "build", "--no-cache");
          r.buildCompletoSemCacheS = (performance.now() - t) / 1000;

          // 2) Subida completa a frio (banco vazio): up -d até /health = 200.
          r.subidaCompletaS = (await subir(arq)) / 1000;
          r.containers = await contarContainers(arq);

          // 3) Reimplantação de uma alteração no módulo Agendamento: muda um arquivo do módulo,
          //    reconstrói e recria só o que depende dele (monolito: app inteiro; microsserviços:
          //    só o serviço agendamento), medindo a indisponibilidade percebida pelo cliente.
          const marcador = join(raiz, arq.pasta, "src", "agendamento", "_marcador_deploy.js");
          marcadores.push(marcador);
          await writeFile(marcador, `// alteração simulada para o teste de reimplantação: ${Date.now()}\n`);
          const login = await fetch(`http://127.0.0.1:${porta}/auth/barbearia`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ login: envBase[nomeArq].BARBERIA_LOGIN, senha: envBase[nomeArq].BARBERIA_PASSWORD })
          }).then((x) => x.json());
          const pararSonda = sondar(login.token);
          await esperar(2000);
          t = performance.now();
          await compose(arq, "build", arq.servicoDeploy);
          r.buildAlteracaoS = (performance.now() - t) / 1000;
          const t2 = performance.now();
          await compose(arq, "up", "-d", "--no-deps", arq.servicoDeploy);
          await esperar(300);
          await esperarSaude();
          r.trocaContainerS = (performance.now() - t2) / 1000;
          r.reimplantacaoTotalS = (performance.now() - t) / 1000;
          r.servicoReimplantado = arq.servicoDeploy;
          await esperar(3000);
          r.disponibilidadeDuranteDeploy = await pararSonda();
        } catch (erro) {
          r.erro = String(erro.message).slice(-2000);
          log(`   falhou: ${r.erro.split("\n")[0]}`);
        } finally {
          await writeFile(join(pasta, "resultado.json"), JSON.stringify(r, null, 2));
          await compose(arq, "down", "-v", "--remove-orphans").catch(() => {});
        }
        log(`   subida ${r.subidaCompletaS?.toFixed(1)} s · reimplantação ${r.reimplantacaoTotalS?.toFixed(1)} s`);
      }
    }
  } finally {
    // Remove a alteração simulada e reconstrói as imagens como estão no repositório.
    for (const m of new Set(marcadores)) await rm(m, { force: true });
    for (const arq of Object.values(arquiteturas)) await compose(arq, "build").catch(() => {});
  }
}

// ---------------------------------------------------------------------------------------
async function main() {
  if (await status("/") !== 0) throw new Error(`A porta ${porta} já está em uso.`);
  await mkdir(saida, { recursive: true });
  const data = process.env.DATA || proximaDataAberta();
  const envBase = {};
  for (const [nome, arq] of Object.entries(arquiteturas)) {
    const e = await lerEnv(arq.pasta);
    envBase[nome] = { BARBERIA_LOGIN: e.BARBERIA_LOGIN || "admin", BARBERIA_PASSWORD: e.BARBERIA_PASSWORD, DATA: data };
    // Ajustes opcionais do perfil (usados em execuções-piloto), repassados ao k6.
    for (const chave of ["DURACAO", "VUS", "VUS_PICO", "MAX_VUS", "ESTAGIOS_ESTRESSE", "ESTAGIO_S", "AQUECIMENTO", "PENSAR_S"]) {
      if (process.env[chave]) envBase[nome][chave] = process.env[chave];
    }
  }
  if (envBase.monolito.BARBERIA_PASSWORD !== envBase.microsservicos.BARBERIA_PASSWORD) {
    throw new Error("Use a mesma BARBERIA_PASSWORD nos dois .env.");
  }
  const versao = async (c, a) => (await executar(c, a).catch(() => ({ saida: "" }))).saida.trim();
  const info = JSON.parse(await versao("docker", ["info", "--format", "{{json .}}"]) || "{}");
  const meta = {
    inicio: new Date().toISOString(), testes, repeticoes, replicas, data,
    docker: info.ServerVersion, vm: { cpus: info.NCPU, memoriaBytes: info.MemTotal, so: info.OperatingSystem },
    k6: k6Imagem, node: process.version,
    host: { plataforma: `${os.type()} ${os.release()}`, cpu: os.cpus()[0]?.model, nucleos: os.cpus().length, memoria: os.totalmem() },
    limites: "docker-compose.limites.yml (padrões): banco 1 CPU/1 GiB; camada de aplicação 1 CPU/1 GiB",
    perfis: {
      carga: "50 VUs constantes, 5 min, 1 s de espera entre iterações (aquecimento 15 s descartado)",
      estresse: "ramping-arrival-rate, degraus de 30 s: 5,10,15,20,30,40,50,60,70,80,100 iterações/s (3 req/iteração; até 150 VUs)",
      pico: "ramping-vus 10 (60 s) -> 200 (salto em 10 s, 60 s) -> 10 (10 s) -> 10 (90 s), 1 s de espera",
      escalabilidade: "50 VUs sem espera, 2 min, réplicas 1/2/3 (monolito+gateway: app 0,85 CPU por réplica; microsserviços: agendamento 0,35 CPU por réplica)",
      falhas: "20 VUs, 180 s; componente parado em ~60 s e religado ~50 s depois (monolito: app; microsserviços: pagamentos)",
      inicializacao: "build sem cache; up -d até /health 200; reimplantação de alteração no módulo agendamento"
    }
  };
  await writeFile(join(saida, "meta.json"), JSON.stringify(meta, null, 2));
  log(`resultados em ${saida}`);

  for (const teste of testes) {
    if (teste === "escalabilidade") await testeEscalabilidade(envBase);
    else if (teste === "falhas") await testeFalhas(envBase);
    else if (teste === "inicializacao") await testeInicializacao(envBase);
    else await testeK6(teste, envBase);
  }
  meta.fim = new Date().toISOString();
  await writeFile(join(saida, "meta.json"), JSON.stringify(meta, null, 2));
  log("concluído");
}

main().catch((erro) => {
  console.error(erro);
  process.exitCode = 1;
});
