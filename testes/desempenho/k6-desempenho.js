import http from "k6/http";
import { check, sleep } from "k6";
import exec from "k6/execution";

// Script k6 único para os testes de desempenho do artigo (carga, estresse, pico,
// escalabilidade e tolerância a falhas), usado igualmente pelo monolito (cenário A) e pelos
// microsserviços (cenário B). Use pelo executor (testes/desempenho/executar.mjs).
//
// Fluxos principais medidos em cada iteração:
//   1. GET  /servicos                        (listar serviços)       -> endpoint=listar_servicos
//   2. POST /agendamentos                    (criar agendamento)     -> endpoint=criar_agendamento
//   3. POST /agendamentos/{id}/cancelar      (libera o horário para a próxima iteração)
// No teste de falhas também é lido o pagamento de um agendamento (módulo/serviço Pagamentos).
//
// Só as requisições com a tag fase=medicao entram nas métricas; o aquecimento (15 s, 10 VUs)
// e o setup ficam de fora. A tag "janela" (blocos de JANELA_S segundos desde o início da
// medição) gera a linha do tempo usada no estresse e no pico.

const baseUrl = __ENV.BASE_URL || "http://127.0.0.1:8080";
const teste = __ENV.TESTE || "carga";
const janelaS = Number(__ENV.JANELA_S || (teste === "pico" ? 5 : 10));
const pensar = Number(__ENV.PENSAR_S ?? 1);
const aquecimento = __ENV.AQUECIMENTO ?? "15s";

// ---------------------------------------------------------------------------------------
// Perfis de carga
// ---------------------------------------------------------------------------------------
const estagiosEstresse = (__ENV.ESTAGIOS_ESTRESSE || "5,10,15,20,30,40,50,60,70,80,100")
  .split(",").map(Number);
const duracaoEstagioS = Number(__ENV.ESTAGIO_S || 30);

function perfil() {
  if (teste === "carga") {
    return {
      executor: "constant-vus",
      vus: Number(__ENV.VUS || 50),
      duration: __ENV.DURACAO || "5m",
      exec: "fluxoPrincipal"
    };
  }
  if (teste === "escalabilidade") {
    // Mesma carga do teste de carga (50 VUs), sem tempo de espera, para saturar a aplicação e
    // medir a capacidade máxima com 1, 2 e 3 instâncias.
    return {
      executor: "constant-vus",
      vus: Number(__ENV.VUS || 50),
      duration: __ENV.DURACAO || "2m",
      exec: "fluxoPrincipal"
    };
  }
  if (teste === "estresse") {
    // Modelo aberto: taxa de chegada (iterações/s) cresce em degraus até a ruptura. Cada degrau
    // tem uma rampa de 5 s e um patamar de ESTAGIO_S - 5 s.
    const stages = [];
    for (const alvo of estagiosEstresse) {
      stages.push({ target: alvo, duration: "5s" });
      stages.push({ target: alvo, duration: `${duracaoEstagioS - 5}s` });
    }
    stages.push({ target: 0, duration: "10s" });
    return {
      executor: "ramping-arrival-rate",
      startRate: estagiosEstresse[0],
      timeUnit: "1s",
      preAllocatedVUs: 50,
      maxVUs: Number(__ENV.MAX_VUS || 150),
      stages,
      exec: "fluxoPrincipal"
    };
  }
  if (teste === "pico") {
    // 10 VUs estáveis, salto súbito para 200 VUs, volta para 10 VUs (recuperação).
    const base = Number(__ENV.VUS || 10);
    const topo = Number(__ENV.VUS_PICO || 200);
    return {
      executor: "ramping-vus",
      startVUs: base,
      stages: [
        { target: base, duration: "60s" },
        { target: topo, duration: "10s" },
        { target: topo, duration: "60s" },
        { target: base, duration: "10s" },
        { target: base, duration: "90s" }
      ],
      gracefulRampDown: "5s",
      exec: "fluxoPrincipal"
    };
  }
  if (teste === "falhas") {
    // Carga constante; o executor derruba o componente durante a execução.
    return {
      executor: "constant-vus",
      vus: Number(__ENV.VUS || 20),
      duration: __ENV.DURACAO || "150s",
      exec: "fluxoFalhas"
    };
  }
  throw new Error(`TESTE desconhecido: ${teste}`);
}

const principal = perfil();
const maxVus = principal.maxVUs ||
  (principal.stages ? Math.max(principal.startVUs || 0, ...principal.stages.map((s) => s.target)) : principal.vus);

function duracaoTotalS() {
  if (principal.stages) {
    return principal.stages.reduce((soma, s) => soma + Number.parseInt(s.duration, 10), 0);
  }
  const texto = principal.duration;
  let total = 0;
  for (const [, valor, unidade] of texto.matchAll(/(\d+)(s|m)/g)) total += Number(valor) * (unidade === "m" ? 60 : 1);
  return total;
}

const scenarios = {};
if (aquecimento && aquecimento !== "0" && aquecimento !== "0s") {
  scenarios.aquecimento = {
    executor: "constant-vus", vus: 10, duration: aquecimento, exec: "aquecer", gracefulStop: "5s"
  };
}
scenarios.medicao = {
  ...principal,
  startTime: scenarios.aquecimento ? `${Number.parseInt(aquecimento, 10) + 6}s` : "0s",
  gracefulStop: "10s"
};

// Os limites fazem o k6 calcular as submétricas (por endpoint e por janela de tempo) que o
// executor grava no JSON. Os limites "reais" são apenas informativos.
const thresholds = {
  "http_req_failed{fase:medicao}": ["rate<0.01"],
  "http_req_duration{fase:medicao}": ["p(95)<3000"],
  "http_reqs{fase:medicao}": ["count>=0"],
  "iterations{scenario:medicao}": ["count>=0"],
  "dropped_iterations": ["count>=0"]
};
for (const endpoint of ["listar_servicos", "criar_agendamento", "cancelar_agendamento", "consultar_pagamento"]) {
  thresholds[`http_req_duration{fase:medicao,endpoint:${endpoint}}`] = ["max>=0"];
  thresholds[`http_req_failed{fase:medicao,endpoint:${endpoint}}`] = ["rate>=0"];
  thresholds[`http_reqs{fase:medicao,endpoint:${endpoint}}`] = ["count>=0"];
}
if (teste === "estresse" || teste === "pico") {
  const janelas = Math.ceil(duracaoTotalS() / janelaS) + 2;
  for (let j = 0; j < janelas; j += 1) {
    thresholds[`http_req_duration{fase:medicao,janela:${j}}`] = ["max>=0"];
    thresholds[`http_req_failed{fase:medicao,janela:${j}}`] = ["rate>=0"];
    thresholds[`http_reqs{fase:medicao,janela:${j}}`] = ["count>=0"];
  }
}
if (teste === "pico") {
  for (const etapa of ["base", "subida", "pico", "descida", "recuperacao"]) {
    thresholds[`http_req_duration{fase:medicao,etapa:${etapa}}`] = ["max>=0"];
    thresholds[`http_req_failed{fase:medicao,etapa:${etapa}}`] = ["rate>=0"];
    thresholds[`http_reqs{fase:medicao,etapa:${etapa}}`] = ["count>=0"];
  }
}

export const options = {
  scenarios,
  thresholds,
  setupTimeout: "15m",
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
  discardResponseBodies: false,
  noConnectionReuse: false
};

// ---------------------------------------------------------------------------------------
// Utilidades
// ---------------------------------------------------------------------------------------
function letras(indice) {
  let valor = indice + 1;
  let texto = "";
  while (valor > 0) {
    valor -= 1;
    texto = String.fromCharCode(65 + valor % 26) + texto;
    valor = Math.floor(valor / 26);
  }
  return texto;
}

const json = (token) => ({ Authorization: `Bearer ${token}`, "Content-Type": "application/json" });

function postar(caminho, corpo, headers, tags) {
  return http.post(`${baseUrl}${caminho}`, corpo === null ? null : JSON.stringify(corpo), { headers, tags });
}

// No setup (fora da medição) as respostas 5xx são repetidas: nos microsserviços o
// "autenticacao" (0,10 CPU) às vezes estoura o timeout de 2 s ao calcular o hash da senha.
function exigir(resposta, status, mensagem, refazer) {
  for (let tentativa = 1; refazer && resposta.status >= 500 && tentativa <= 8; tentativa += 1) {
    sleep(tentativa);
    resposta = refazer();
  }
  if (![].concat(status).includes(resposta.status)) {
    throw new Error(`${mensagem}: HTTP ${resposta.status} ${String(resposta.body).slice(0, 200)}`);
  }
  return resposta;
}

// Horários da tarde rotacionados por iteração: se um cancelamento falhar sob sobrecarga, o
// horário preso não bloqueia as iterações seguintes daquele VU.
const horarios = ["14:00", "14:30", "15:00", "15:30", "16:00", "16:30", "17:00", "17:30", "10:00", "10:30", "11:00", "11:30"];

// ---------------------------------------------------------------------------------------
// Setup: mesma massa de dados nas duas arquiteturas
// ---------------------------------------------------------------------------------------
export function setup() {
  const login = exigir(postar("/auth/barbearia", {
    login: __ENV.BARBERIA_LOGIN || "admin", senha: __ENV.BARBERIA_PASSWORD
  }, { "Content-Type": "application/json" }), 200, "login da barbearia", () => postar("/auth/barbearia", {
    login: __ENV.BARBERIA_LOGIN || "admin", senha: __ENV.BARBERIA_PASSWORD
  }, { "Content-Type": "application/json" }));
  const token = login.json("token");
  const servicos = exigir(http.get(`${baseUrl}/servicos`, { headers: json(token) }), 200, "listar serviços");
  const servicoId = servicos.json().find((s) => s.nome === "Corte").id;
  const data = __ENV.DATA;
  if (!data) throw new Error("Defina DATA (AAAA-MM-DD).");

  // Um barbeiro por VU e um cliente para cada 2 VUs (mais os 10 do aquecimento). Cada VU tem no
  // máximo 1 agendamento ativo por vez (cria e cancela), então um cliente compartilhado por 2 VUs
  // nunca passa do limite de 2 ativos (RF11), e as escritas concorrentes não disputem horário.
  // Compartilhar o cliente reduz o setup: criar cliente calcula hash de senha, caro com 0,10 CPU.
  const total = maxVus + 10;
  const semente = Date.now() % 40_000_000;
  const clientes = [];
  const novo = { "Content-Type": "application/json" };
  for (let c = 0; c < Math.ceil(total / 2); c += 1) {
    const telefone = `82${String(semente + c).padStart(8, "0")}`;
    const nome = `Perf Cliente ${letras(c)}`;
    const corpo = { nome, telefone, senha: "senha-perf-local" };
    exigir(postar("/clientes", corpo, novo), [201, 409], "criar cliente", () => postar("/clientes", corpo, novo));
    clientes.push({ nome, telefone });
  }
  const fixtures = [];
  for (let i = 0; i < total; i += 1) {
    const corpo = { nome: `Perf Barbeiro ${letras(i)}` };
    const barbeiro = exigir(postar("/barbeiros", corpo, json(token)), 201, "criar barbeiro",
      () => postar("/barbeiros", corpo, json(token)));
    fixtures.push({ barbeiroId: barbeiro.json("id"), ...clientes[Math.floor(i / 2)] });
  }

  // Teste de falhas: um agendamento com pagamento, lido pelo endpoint de Pagamentos.
  let pagamento = null;
  if (teste === "falhas") {
    const telefone = `81${String(semente).padStart(8, "0")}`;
    exigir(postar("/clientes", { nome: "Perf Pagador", telefone, senha: "senha-perf-local" },
      { "Content-Type": "application/json" }), 201, "criar cliente pagador", () => postar("/clientes", { nome: "Perf Pagador", telefone, senha: "senha-perf-local" },
      { "Content-Type": "application/json" }));
    const cliente = exigir(postar("/auth/cliente", { telefone, senha: "senha-perf-local" },
      { "Content-Type": "application/json" }), 200, "login do cliente", () => postar("/auth/cliente", { telefone, senha: "senha-perf-local" },
      { "Content-Type": "application/json" })).json("token");
    const agendamento = exigir(postar("/agendamentos", {
      barbeiroId: fixtures[0].barbeiroId, servicoId, data, horario: "09:00"
    }, json(cliente)), 201, "agendamento com pagamento", () => postar("/agendamentos", {
      barbeiroId: fixtures[0].barbeiroId, servicoId, data, horario: "09:00"
    }, json(cliente)));
    exigir(postar(`/agendamentos/${agendamento.json("id")}/pagamento`, { metodo: "Pix" }, json(cliente)),
      201, "criar pagamento", () => postar(`/agendamentos/${agendamento.json("id")}/pagamento`, { metodo: "Pix" }, json(cliente)));
    pagamento = agendamento.json("id");
  }
  // Sinal para o executor (lido no stderr do k6): a medição começa agora.
  console.log("SETUP_CONCLUIDO");
  return { token, servicoId, data, fixtures, pagamento };
}

// ---------------------------------------------------------------------------------------
// Fluxos
// ---------------------------------------------------------------------------------------
// Etapas do teste de pico (limites acumulados em segundos desde o início da medição).
const etapasPico = [["base", 60], ["subida", 70], ["pico", 130], ["descida", 140], ["recuperacao", 1e9]];

function tagsMedicao(endpoint) {
  const decorrido = (Date.now() - exec.scenario.startTime) / 1000;
  const tags = { fase: "medicao", endpoint, janela: String(Math.max(0, Math.floor(decorrido / janelaS))) };
  if (teste === "pico") tags.etapa = etapasPico.find(([, fim]) => decorrido < fim)[0];
  return tags;
}

function executarFluxo(dados, tags) {
  const fixture = dados.fixtures[(exec.vu.idInTest - 1) % dados.fixtures.length];
  const headers = json(dados.token);

  const lista = http.get(`${baseUrl}/servicos`, { headers, tags: tags("listar_servicos") });
  check(lista, { "listar serviços 200": (r) => r.status === 200 });

  const horario = horarios[exec.vu.iterationInInstance % horarios.length];
  const criado = postar("/agendamentos", {
    nome: fixture.nome, telefone: fixture.telefone, barbeiroId: fixture.barbeiroId,
    servicoId: dados.servicoId, data: dados.data, horario
  }, headers, tags("criar_agendamento"));
  const ok = check(criado, { "criar agendamento 201": (r) => r.status === 201 });
  if (!ok && __ENV.DEBUG) console.warn(`criar ${criado.status} vu=${exec.vu.idInTest} it=${exec.vu.iterationInInstance} ${horario} ${String(criado.body).slice(0, 120)}`);
  if (ok) {
    const id = criado.json("id");
    let cancelado = postar(`/agendamentos/${id}/cancelar`, null, headers, tags("cancelar_agendamento"));
    if (cancelado.status !== 200) {
      cancelado = postar(`/agendamentos/${id}/cancelar`, null, headers, tags("cancelar_agendamento"));
    }
    check(cancelado, { "cancelar agendamento 200": (r) => r.status === 200 });
  }
}

export function aquecer(dados) {
  executarFluxo(dados, (endpoint) => ({ fase: "aquecimento", endpoint }));
  sleep(0.5);
}

export function fluxoPrincipal(dados) {
  executarFluxo(dados, tagsMedicao);
  if ((teste === "carga" || teste === "pico") && pensar > 0) sleep(pensar);
}

// Tolerância a falhas: cada iteração usa os fluxos principais e também o módulo de
// Pagamentos. Timeout curto para que um componente fora do ar não segure os VUs.
export function fluxoFalhas(dados) {
  const headers = json(dados.token);
  const fixture = dados.fixtures[(exec.vu.idInTest - 1) % dados.fixtures.length];
  const params = (endpoint) => ({ headers, timeout: "3s", tags: { fase: "medicao", endpoint } });

  http.get(`${baseUrl}/servicos`, params("listar_servicos"));
  const horario = horarios[exec.vu.iterationInInstance % horarios.length];
  const criado = http.post(`${baseUrl}/agendamentos`, JSON.stringify({
    nome: fixture.nome, telefone: fixture.telefone, barbeiroId: fixture.barbeiroId,
    servicoId: dados.servicoId, data: dados.data, horario
  }), params("criar_agendamento"));
  if (criado.status === 201) {
    http.post(`${baseUrl}/agendamentos/${criado.json("id")}/cancelar`, null, params("cancelar_agendamento"));
  }
  http.get(`${baseUrl}/agendamentos/${dados.pagamento}/pagamento`, params("consultar_pagamento"));
  sleep(0.5);
}

export function handleSummary(dados) {
  const saida = {};
  // Parâmetros do perfil, usados na consolidação (vazão = requisições / janela de medição).
  dados.perfil = {
    teste, duracaoMedicaoS: duracaoTotalS(), janelaS, maxVus, pensarS: pensar,
    estagiosEstresse: teste === "estresse" ? estagiosEstresse : null,
    duracaoEstagioS: teste === "estresse" ? duracaoEstagioS : null
  };
  if (__ENV.SAIDA_JSON) saida[__ENV.SAIDA_JSON] = JSON.stringify(dados, null, 1);
  const v = (nome) => dados.metrics[nome]?.values ?? {};
  const d = v("http_req_duration{fase:medicao}");
  saida.stdout = `teste ${teste}: ${v("http_reqs{fase:medicao}").count ?? 0} req · falhas ` +
    `${((v("http_req_failed{fase:medicao}").rate ?? 0) * 100).toFixed(2)}% · média ${(d.avg ?? 0).toFixed(1)} ms · ` +
    `p95 ${(d["p(95)"] ?? 0).toFixed(1)} ms · p99 ${(d["p(99)"] ?? 0).toFixed(1)} ms\n`;
  return saida;
}
