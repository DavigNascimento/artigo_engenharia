#!/usr/bin/env python3
"""Consolida uma pasta de resultados de testes/desempenho/executar.mjs.

    python testes/desempenho/consolidar.py testes/desempenho/resultados/<data-hora>

Gera, dentro da própria pasta:
  execucoes.csv           uma linha por execução (teste x arquitetura x repetição)
  medias.csv              média, desvio-padrão, IC 95% (t de Student) e n de cada métrica
  falhas_linha_tempo.csv  taxa de sucesso por endpoint, em blocos de 1 s, no teste de falhas
  resultados.xlsx         as tabelas acima, uma por aba
  graficos/*.png|*.pdf    gráficos para a seção de Resultados

Depende de matplotlib e openpyxl (pip install matplotlib openpyxl).
"""

import csv
import gzip
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

PASTA = Path(sys.argv[1] if len(sys.argv) > 1 else "").resolve()
if not (PASTA / "meta.json").exists():
    sys.exit("Uso: python consolidar.py <pasta de resultados com meta.json>")
META = json.loads((PASTA / "meta.json").read_text(encoding="utf-8"))
GRAF = PASTA / "graficos"
GRAF.mkdir(exist_ok=True)

ARQS = ["monolito", "microsservicos"]
NOME = {"monolito": "A · Monolito", "microsservicos": "B · Microsserviços"}
# Paleta categórica validada (slots 1 e 2 da paleta de referência, modo claro).
COR = {"monolito": "#2a78d6", "microsservicos": "#eb6834"}
TINTA, TINTA2, GRADE = "#0b0b0b", "#52514e", "#e4e3df"
ENDPOINTS = ["listar_servicos", "criar_agendamento", "cancelar_agendamento", "consultar_pagamento"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRADE, "axes.labelcolor": TINTA2,
    "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlecolor": TINTA, "axes.titlelocation": "left",
    "xtick.color": TINTA2, "ytick.color": TINTA2, "axes.grid": True, "grid.color": GRADE,
    "grid.linewidth": 0.6, "axes.axisbelow": True, "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 220, "savefig.bbox": "tight",
    "lines.linewidth": 2,
})


# ------------------------------------------------------------------------------------------
# Leitura
# ------------------------------------------------------------------------------------------
def ler_json(caminho):
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def valores(k6, nome):
    return (k6.get("metrics", {}).get(nome) or {}).get("values", {})


def memoria_mib(texto):
    usado = str(texto).split("/")[0].strip()
    for sufixo, fator in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("kB", 1 / 1000 / 1.048576), ("B", 1 / 1048576)):
        if usado.endswith(sufixo):
            return float(usado[: -len(sufixo)]) * fator
    return float(usado or 0)


def ler_stats(arquivo):
    """CPU (100% = 1 núcleo) e memória somadas de todos os containers, por amostra."""
    if not arquivo.exists():
        return {}
    por_instante = defaultdict(lambda: [0.0, 0.0, 0])
    por_container = defaultdict(list)
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(linha)
        except json.JSONDecodeError:
            continue
        cpu = float(str(d.get("CPUPerc", "0")).rstrip("%") or 0)
        mem = memoria_mib(d.get("MemUsage", "0B"))
        t = por_instante[d["instante"]]
        t[0] += cpu
        t[1] += mem
        t[2] += 1
        nome = d.get("Name", "?").replace("bench-monolito-", "").replace("bench-microsservicos-", "")
        por_container[nome].append(cpu)
    amostras = list(por_instante.values())
    if not amostras:
        return {}
    return {
        "cpu_media_pct": statistics.mean(a[0] for a in amostras),
        "cpu_pico_pct": max(a[0] for a in amostras),
        "memoria_media_mib": statistics.mean(a[1] for a in amostras),
        "memoria_pico_mib": max(a[1] for a in amostras),
        "containers_amostrados": max(a[2] for a in amostras),
        "cpu_por_container": {n: statistics.mean(v) for n, v in por_container.items()},
    }


def resumo_k6(k6):
    perfil = k6.get("perfil", {})
    janela = perfil.get("duracaoMedicaoS") or 1
    d = valores(k6, "http_req_duration{fase:medicao}")
    linha = {
        "requisicoes": valores(k6, "http_reqs{fase:medicao}").get("count", 0),
        "vazao_rps": valores(k6, "http_reqs{fase:medicao}").get("count", 0) / janela,
        "iteracoes": valores(k6, "iterations{scenario:medicao}").get("count", 0),
        "iteracoes_descartadas": valores(k6, "dropped_iterations").get("count", 0),
        "falhas_pct": 100 * valores(k6, "http_req_failed{fase:medicao}").get("rate", 0),
        "lat_media_ms": d.get("avg"), "lat_p50_ms": d.get("med"), "lat_p90_ms": d.get("p(90)"),
        "lat_p95_ms": d.get("p(95)"), "lat_p99_ms": d.get("p(99)"), "lat_max_ms": d.get("max"),
    }
    for ep in ENDPOINTS:
        e = valores(k6, f"http_req_duration{{fase:medicao,endpoint:{ep}}}")
        n = valores(k6, f"http_reqs{{fase:medicao,endpoint:{ep}}}").get("count", 0)
        if not n:
            continue
        linha[f"{ep}_rps"] = n / janela
        linha[f"{ep}_media_ms"] = e.get("avg")
        linha[f"{ep}_p95_ms"] = e.get("p(95)")
        linha[f"{ep}_p99_ms"] = e.get("p(99)")
        linha[f"{ep}_falhas_pct"] = 100 * valores(k6, f"http_req_failed{{fase:medicao,endpoint:{ep}}}").get("rate", 0)
    return linha


execucoes = []
extras = defaultdict(dict)  # dados específicos de cada execução (falhas)

for arquivo in sorted(PASTA.glob("*/*/rep-*/resultado.json")):
    r = ler_json(arquivo)
    pasta = arquivo.parent
    teste, arq = r["teste"], r["arquitetura"]
    linha = {"teste": teste, "arquitetura": arq, "configuracao": r.get("rotulo", arq), "repeticao": r["repeticao"]}
    if r.get("erro"):
        linha["erro"] = r["erro"].splitlines()[0][:200]
    if teste == "inicializacao":
        for chave in ("buildCompletoSemCacheS", "subidaCompletaS", "containers", "buildAlteracaoS",
                      "trocaContainerS", "reimplantacaoTotalS", "servicoReimplantado"):
            linha[chave] = r.get(chave)
        for rota, d in (r.get("disponibilidadeDuranteDeploy") or {}).items():
            linha[f"indisponivel_{rota}_s"] = d["indisponivelMs"] / 1000
        execucoes.append(linha)
        continue
    if not (pasta / "k6.json").exists():
        execucoes.append(linha)
        continue
    k6 = ler_json(pasta / "k6.json")
    linha["tempo_ate_pronto_s"] = (r.get("tempoAteProntoMs") or 0) / 1000
    linha["containers"] = r.get("containers")
    if "replicas" in r:
        linha["replicas"] = r["replicas"]
        linha["cpu_aplicacao_alocada"] = 1.0 + (r["replicas"] - 1) * r["cpuPorReplica"]
    linha.update(resumo_k6(k6))
    if not linha.get("requisicoes") and not linha.get("erro"):
        linha["erro"] = "nenhuma requisição medida"
    stats = ler_stats(pasta / "stats.jsonl")
    linha.update({k: v for k, v in stats.items() if k != "cpu_por_container"})
    for nome, cpu in (stats.get("cpu_por_container") or {}).items():
        linha[f"cpu_{nome}_pct"] = cpu
    if teste == "falhas" and (pasta / "k6.csv.gz").exists():
        extras[(teste, arq, r["repeticao"])]["falhas"] = (pasta / "k6.csv.gz", r.get("eventos") or {})
    execucoes.append(linha)


# ------------------------------------------------------------------------------------------
# Métricas derivadas: falhas e escalabilidade
# ------------------------------------------------------------------------------------------
def analisar_falhas(arquivo_csv, eventos):
    """Lê o CSV do k6 (uma linha por métrica por requisição) e devolve a série de 1 s."""
    por_segundo = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # t -> ep -> [ok, total]
    primeiros_ok = {}
    with gzip.open(arquivo_csv, "rt", encoding="utf-8") as f:
        leitor = csv.DictReader(f)
        for row in leitor:
            if row["metric_name"] != "http_reqs":
                continue
            extra = dict(p.split("=", 1) for p in (row.get("extra_tags") or "").split("&") if "=" in p)
            ep = extra.get("endpoint") or row.get("endpoint")
            if not ep:
                continue
            ts = int(row["timestamp"])
            ts = ts if ts > 10**12 else ts * 1000
            ok = (row.get("status") or "0").startswith("2")
            seg = (ts - eventos["quedaEpochMs"]) // 1000
            c = por_segundo[seg][ep]
            c[1] += 1
            c[0] += ok
            if ok and ts >= eventos["religarEpochMs"] and ep not in primeiros_ok:
                primeiros_ok[ep] = (ts - eventos["religarEpochMs"]) / 1000
    duracao_queda = (eventos["religarEpochMs"] - eventos["quedaEpochMs"]) / 1000
    # Blocos de 1 s inteiros dentro da queda: o bloco do segundo em que o componente é religado
    # mistura requisições com ele fora e de volta, então fica de fora.
    fases = {"antes": (-10**6, 0), "durante": (2, math.floor(duracao_queda)), "depois": (duracao_queda + 30, 10**6)}
    taxa = {}
    for fase, (ini, fim) in fases.items():
        for ep in ENDPOINTS:
            ok = sum(v[ep][0] for s, v in por_segundo.items() if ini <= s < fim and ep in v)
            tot = sum(v[ep][1] for s, v in por_segundo.items() if ini <= s < fim and ep in v)
            if tot:
                taxa[f"sucesso_{fase}_{ep}_pct"] = 100 * ok / tot
    for ep, t in primeiros_ok.items():
        taxa[f"recuperacao_{ep}_s"] = t
    return taxa, por_segundo, duracao_queda


linhas_tempo_falhas = []
for linha in execucoes:
    chave = (linha["teste"], linha["arquitetura"], linha["repeticao"])
    if linha["teste"] == "falhas" and "falhas" in extras.get(chave, {}):
        arquivo_csv, eventos = extras[chave]["falhas"]
        taxa, por_segundo, duracao_queda = analisar_falhas(arquivo_csv, eventos)
        linha.update(taxa)
        linha["componente_derrubado"] = eventos.get("componente")
        linha["duracao_queda_s"] = duracao_queda
        for s in sorted(por_segundo):
            for ep, (ok, tot) in por_segundo[s].items():
                linhas_tempo_falhas.append({"arquitetura": linha["arquitetura"], "repeticao": linha["repeticao"],
                                            "t_s": s, "endpoint": ep, "sucesso_pct": 100 * ok / tot, "requisicoes": tot})

# Escalabilidade: ganho relativo a 1 instância e ganho por CPU adicionada (média por réplica).
base_escala = defaultdict(list)
for linha in execucoes:
    if linha["teste"] == "escalabilidade" and linha.get("replicas") == 1 and linha.get("vazao_rps"):
        base_escala[linha["arquitetura"]].append(linha["vazao_rps"])
for linha in execucoes:
    if linha["teste"] == "escalabilidade" and linha.get("vazao_rps") and base_escala.get(linha["arquitetura"]):
        b = statistics.mean(base_escala[linha["arquitetura"]])
        linha["ganho_vazao_x"] = linha["vazao_rps"] / b
        extra_cpu = linha["cpu_aplicacao_alocada"] - 1.0
        linha["ganho_rps_por_cpu_adicional"] = (linha["vazao_rps"] - b) / extra_cpu if extra_cpu else None


# ------------------------------------------------------------------------------------------
# Tabelas
# ------------------------------------------------------------------------------------------
def colunas(linhas):
    vistas = []
    for l in linhas:
        for k in l:
            if k not in vistas:
                vistas.append(k)
    return vistas


def gravar_csv(nome, linhas):
    if not linhas:
        return
    with open(PASTA / nome, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=colunas(linhas), delimiter=";")
        w.writeheader()
        for l in linhas:
            w.writerow({k: (f"{v:.3f}".replace(".", ",") if isinstance(v, float) else v) for k, v in l.items()})


ordem_teste = ["escalabilidade", "falhas", "inicializacao"]

# Quantis t de Student (bicaudal, 95%) por graus de liberdade, para o IC das médias.
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def ic95(vals):
    if len(vals) < 2:
        return 0.0
    return T95.get(len(vals) - 1, 1.96) * statistics.stdev(vals) / math.sqrt(len(vals))
execucoes.sort(key=lambda l: (ordem_teste.index(l["teste"]) if l["teste"] in ordem_teste else 99,
                              l["configuracao"], l["repeticao"]))

medias = []
grupos = defaultdict(list)
for l in execucoes:
    if not l.get("erro"):
        grupos[(l["teste"], l["arquitetura"], l["configuracao"])].append(l)
for (teste, arq, conf), ls in grupos.items():
    for metrica in colunas(ls):
        vals = [l[metrica] for l in ls if isinstance(l.get(metrica), (int, float)) and not isinstance(l.get(metrica), bool)]
        if not vals or metrica == "repeticao":
            continue
        medias.append({"teste": teste, "arquitetura": arq, "configuracao": conf, "metrica": metrica,
                       "media": statistics.mean(vals), "desvio_padrao": statistics.stdev(vals) if len(vals) > 1 else 0.0,
                       "ic95": ic95(vals), "n": len(vals), "valores": " | ".join(f"{v:.2f}" for v in vals)})
medias.sort(key=lambda m: (ordem_teste.index(m["teste"]) if m["teste"] in ordem_teste else 99, m["configuracao"]))


gravar_csv("execucoes.csv", execucoes)
gravar_csv("medias.csv", medias)
gravar_csv("falhas_linha_tempo.csv", linhas_tempo_falhas)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("Leia-me")
    ws.append(["Testes de desempenho: cenário A (monolito) x cenário B (microsserviços)"])
    ws.append([f"Início: {META.get('inicio')}  Fim: {META.get('fim')}  Repetições: {META.get('repeticoes')}"])
    ws.append([f"Host: {META['host'].get('cpu')} ({META['host'].get('nucleos')} núcleos), Docker {META.get('docker')}, "
               f"VM com {META['vm'].get('cpus')} CPUs"])
    ws.append([f"Limites: {META.get('limites')}"])
    for teste, desc in META.get("perfis", {}).items():
        ws.append([f"{teste}: {desc}"])
    ws.append([f"Commit: {META.get('commit')} (alterações não commitadas: {META.get('alteracoesNaoCommitadas')})"])
    ws.append([f"Abas: Medias (média ± IC 95% de {META.get('repeticoes')} repetições), Execucoes (cada repetição), "
               "Falhas_linha_tempo."])
    abas = [("Medias", medias), ("Execucoes", execucoes), ("Falhas_linha_tempo", linhas_tempo_falhas)]
    for nome, linhas in abas:
        if not linhas:
            continue
        ws = wb.create_sheet(nome)
        cols = colunas(linhas)
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="E4E3DF")
        for l in linhas:
            ws.append([l.get(c) for c in cols])
        ws.freeze_panes = "A2"
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(10, min(40, len(c) + 2))
    wb.save(PASTA / "resultados.xlsx")
except ImportError:
    print("openpyxl ausente: resultados.xlsx não gerado.")


# ------------------------------------------------------------------------------------------
# Gráficos
# ------------------------------------------------------------------------------------------
def media_de(teste, arq, metrica, conf=None):
    for m in medias:
        if m["teste"] == teste and m["arquitetura"] == arq and m["metrica"] == metrica and (conf is None or m["configuracao"] == conf):
            return m["media"], m["ic95"]
    return None, None


def salvar(fig, nome):
    fig.savefig(GRAF / f"{nome}.png")
    fig.savefig(GRAF / f"{nome}.pdf")
    plt.close(fig)


def legenda(ax, **kw):
    ax.legend(loc=kw.pop("loc", "upper left"), fontsize=8, **kw)


def barras_agrupadas(ax, grupos_rotulos, metricas, teste, fmt="{:.0f}", conf=None):
    """Barras A x B para várias métricas, com IC 95% e rótulo do valor."""
    n = len(metricas)
    largura = 0.36
    for i, arq in enumerate(ARQS):
        xs, ys, es = [], [], []
        for j, met in enumerate(metricas):
            m, dp = media_de(teste, arq, met, conf)
            xs.append(j + (i - 0.5) * (largura + 0.03))
            ys.append(m or 0)
            es.append(dp or 0)
        barras = ax.bar(xs, ys, largura, yerr=es, color=COR[arq], label=NOME[arq],
                        error_kw={"elinewidth": 1, "ecolor": TINTA2, "capsize": 2}, edgecolor="white", linewidth=1)
        for b, y in zip(barras, ys):
            ax.annotate(fmt.format(y), (b.get_x() + b.get_width() / 2, y), xytext=(0, 3),
                        textcoords="offset points", ha="center", fontsize=7, color=TINTA)
    ax.set_xticks(range(n), grupos_rotulos)
    ax.grid(axis="x", visible=False)


# 1) Escalabilidade
esc = [l for l in execucoes if l["teste"] == "escalabilidade" and l.get("vazao_rps")]
if esc:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.4))
    for arq in ARQS:
        pontos = defaultdict(list)
        lat = defaultdict(list)
        for l in esc:
            if l["arquitetura"] == arq:
                pontos[l["replicas"]].append(l["vazao_rps"])
                lat[l["replicas"]].append(l["lat_p95_ms"])
        xs = sorted(pontos)
        ys = [statistics.mean(pontos[x]) for x in xs]
        es = [ic95(pontos[x]) for x in xs]
        a1.errorbar(xs, ys, yerr=es, color=COR[arq], marker="o", markersize=6, capsize=3, label=NOME[arq],
                    markeredgecolor="white", markeredgewidth=1.5)
        for x, y in zip(xs, ys):
            a1.annotate(f"{y:.0f}", (x, y), xytext=(6, -2), textcoords="offset points", fontsize=7, color=TINTA)
        a2.plot(xs, [statistics.mean(lat[x]) for x in xs], color=COR[arq], marker="o", markersize=6,
                label=NOME[arq], markeredgecolor="white", markeredgewidth=1.5)
    for ax in (a1, a2):
        ax.set_xticks(sorted({l["replicas"] for l in esc}))
        ax.set_xlabel("instâncias (A: app inteiro · B: só agendamento)")
    a1.set_ylabel("vazão (req/s)")
    a1.set_title("Escalabilidade: vazão")
    a1.set_ylim(bottom=0)
    a2.set_ylabel("p95 (ms)")
    a2.set_title("Escalabilidade: latência p95")
    a2.set_ylim(bottom=0)
    legenda(a1)
    salvar(fig, "07_escalabilidade")

# 2) Tolerância a falhas: taxa de sucesso por endpoint ao longo do tempo (média das repetições)
if linhas_tempo_falhas:
    rot_ep = {"listar_servicos": "GET /servicos", "criar_agendamento": "POST /agendamentos",
              "cancelar_agendamento": "POST .../cancelar", "consultar_pagamento": "GET .../pagamento"}
    fig, eixos = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
    cores_ep = {"listar_servicos": "#2a78d6", "criar_agendamento": "#1baf7a", "consultar_pagamento": "#e34948"}
    estilo = {"listar_servicos": "-", "criar_agendamento": "--", "consultar_pagamento": ":"}
    for ax, arq in zip(eixos, ARQS):
        dq = statistics.mean([l["duracao_queda_s"] for l in execucoes if l["teste"] == "falhas" and l["arquitetura"] == arq
                              and l.get("duracao_queda_s")] or [50])
        for ep in ("listar_servicos", "criar_agendamento", "consultar_pagamento"):
            por_t = defaultdict(list)
            for l in linhas_tempo_falhas:
                if l["arquitetura"] == arq and l["endpoint"] == ep:
                    por_t[l["t_s"]].append(l["sucesso_pct"])
            ts = sorted(t for t in por_t if -50 <= t <= dq + 60)
            # média móvel de 3 s para legibilidade
            ys = [statistics.mean(por_t[t]) for t in ts]
            ax.plot(ts, ys, color=cores_ep[ep], linestyle=estilo[ep], label=rot_ep[ep], linewidth=1.8)
        ax.axvspan(0, dq, color=GRADE, alpha=0.5, linewidth=0)
        comp = next((l["componente_derrubado"] for l in execucoes if l["teste"] == "falhas" and l["arquitetura"] == arq
                     and l.get("componente_derrubado")), "?")
        ax.set_title(f"{NOME[arq]}: container '{comp}' parado")
        ax.set_xlabel("tempo relativo à queda (s) · faixa cinza = componente fora do ar")
        ax.set_ylim(-5, 105)
    eixos[0].set_ylabel("requisições com sucesso (%)")
    legenda(eixos[1], loc="lower right")
    salvar(fig, "10_falhas_linha_do_tempo")

    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    barras_agrupadas(ax, ["GET /servicos", "POST /agendamentos", "GET .../pagamento"],
                     ["sucesso_durante_listar_servicos_pct", "sucesso_durante_criar_agendamento_pct",
                      "sucesso_durante_consultar_pagamento_pct"], "falhas")
    ax.set_ylabel("sucesso durante a falha (%)")
    ax.set_ylim(0, 115)
    ax.set_title("Tolerância a falhas: disponibilidade com o componente fora do ar")
    legenda(ax, loc="upper right")
    salvar(fig, "11_falhas_disponibilidade")

# 3) Inicialização e reimplantação
if any(l["teste"] == "inicializacao" and not l.get("erro") for l in execucoes):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.4), gridspec_kw={"width_ratios": [3, 2]})
    barras_agrupadas(a1, ["build completo\nsem cache", "subida completa\n(up → /health)", "reimplantação\n(build + troca)"],
                     ["buildCompletoSemCacheS", "subidaCompletaS", "reimplantacaoTotalS"], "inicializacao", fmt="{:.1f}")
    a1.set_ylabel("segundos")
    a1.set_title("Tempo de inicialização e de deploy")
    legenda(a1)
    barras_agrupadas(a2, ["GET /servicos", "GET /agendamentos"],
                     ["indisponivel_listar_servicos_s", "indisponivel_listar_agendamentos_s"], "inicializacao", fmt="{:.1f}")
    a2.set_ylabel("segundos indisponível")
    a2.set_title("Indisponibilidade durante a reimplantação")
    salvar(fig, "12_inicializacao_deploy")

print(f"{len(execucoes)} execuções consolidadas em {PASTA}")
print("arquivos: execucoes.csv, medias.csv, falhas_linha_tempo.csv, resultados.xlsx, graficos/")
