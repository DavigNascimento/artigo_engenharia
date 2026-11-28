#!/usr/bin/env python3
"""Consolida uma pasta de resultados de testes/desempenho/executar.mjs.

    python testes/desempenho/consolidar.py testes/desempenho/resultados/<data-hora>

Gera, dentro da própria pasta:
  execucoes.csv           uma linha por execução (teste x arquitetura x repetição)
  medias.csv              média, desvio-padrão e n de cada métrica por teste/arquitetura
  estresse_janelas.csv    linha do tempo do estresse (janelas de 10 s, média das repetições)
  pico_janelas.csv        linha do tempo do pico (janelas de 5 s, média das repetições)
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


def janelas_k6(k6):
    """Série temporal por janela: (indice, p95, media, rps, falhas%)."""
    janela_s = k6.get("perfil", {}).get("janelaS", 10)
    serie = {}
    for nome, m in k6.get("metrics", {}).items():
        if not nome.startswith("http_req_duration{fase:medicao,janela:"):
            continue
        j = int(nome.split("janela:")[1].rstrip("}"))
        n = valores(k6, f"http_reqs{{fase:medicao,janela:{j}}}").get("count", 0)
        if not n:
            continue
        v = m["values"]
        serie[j] = {
            "t_s": j * janela_s, "p95_ms": v.get("p(95)"), "media_ms": v.get("avg"), "rps": n / janela_s,
            "falhas_pct": 100 * valores(k6, f"http_req_failed{{fase:medicao,janela:{j}}}").get("rate", 0),
        }
    return serie


execucoes = []
series = defaultdict(lambda: defaultdict(list))  # series[teste][arq] = [ {janela: {...}} por rep ]
extras = defaultdict(dict)  # dados específicos de cada execução (falhas, estresse)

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
    if teste in ("estresse", "pico"):
        serie = janelas_k6(k6)
        series[teste][arq].append(serie)
        extras[(teste, arq, r["repeticao"])]["perfil"] = k6.get("perfil", {})
        extras[(teste, arq, r["repeticao"])]["serie"] = serie
    if teste == "pico":
        for etapa in ("base", "pico", "recuperacao"):
            e = valores(k6, f"http_req_duration{{fase:medicao,etapa:{etapa}}}")
            linha[f"{etapa}_p95_ms"] = e.get("p(95)")
            linha[f"{etapa}_media_ms"] = e.get("avg")
            linha[f"{etapa}_falhas_pct"] = 100 * valores(k6, f"http_req_failed{{fase:medicao,etapa:{etapa}}}").get("rate", 0)
    if teste == "falhas" and (pasta / "k6.csv.gz").exists():
        extras[(teste, arq, r["repeticao"])]["falhas"] = (pasta / "k6.csv.gz", r.get("eventos") or {})
    execucoes.append(linha)


# ------------------------------------------------------------------------------------------
# Métricas derivadas: estresse (ponto de ruptura), pico (recuperação), falhas, escalabilidade
# ------------------------------------------------------------------------------------------
LIMITE_P95_MS = 1000  # ruptura: p95 > 1 s, falhas > 5% ou vazão < 90% da oferecida
for linha in execucoes:
    chave = (linha["teste"], linha["arquitetura"], linha["repeticao"])
    if linha["teste"] == "estresse" and "serie" in extras.get(chave, {}):
        perfil, serie = extras[chave]["perfil"], extras[chave]["serie"]
        estagios, dur = perfil.get("estagiosEstresse") or [], perfil.get("duracaoEstagioS") or 30
        ultimo_ok, ruptura = None, None
        por_estagio = []
        for i, alvo in enumerate(estagios):
            # Só o patamar de cada degrau (descarta a primeira janela, que contém a rampa).
            js = [w for j, w in serie.items() if i * dur + 10 <= w["t_s"] < (i + 1) * dur] or \
                 [w for j, w in serie.items() if i * dur <= w["t_s"] < (i + 1) * dur]
            if not js:
                continue
            p95 = max(w["p95_ms"] or 0 for w in js)
            falhas = statistics.mean(w["falhas_pct"] for w in js)
            rps = statistics.mean(w["rps"] for w in js)
            iter_s = rps / 3  # 3 requisições por iteração bem-sucedida
            ok = p95 <= LIMITE_P95_MS and falhas <= 5 and iter_s >= 0.9 * alvo
            por_estagio.append((alvo, p95, falhas, rps))
            if ok and ruptura is None:
                ultimo_ok = alvo
            elif not ok and ruptura is None:
                ruptura = alvo
        linha["taxa_max_sustentada_it_s"] = ultimo_ok or 0
        linha["taxa_ruptura_it_s"] = ruptura
        linha["vazao_pico_rps"] = max((w["rps"] for w in serie.values()), default=None)
    if linha["teste"] == "pico" and "serie" in extras.get(chave, {}):
        serie = extras[chave]["serie"]
        base = linha.get("base_p95_ms") or 0
        # Recuperação: primeira janela após o fim da descida (t >= 140 s) com p95 <= 1,5 x p95 da
        # base e sem falhas, seguida de outra janela que também atende ao critério.
        candidatos = sorted((w for w in serie.values() if w["t_s"] >= 140), key=lambda w: w["t_s"])
        rec = None
        for a, b in zip(candidatos, candidatos[1:]):
            if all((w["p95_ms"] or 0) <= 1.5 * base and w["falhas_pct"] == 0 for w in (a, b)):
                rec = a["t_s"] - 140
                break
        linha["tempo_recuperacao_s"] = rec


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
    fases = {"antes": (-10**6, 0), "durante": (2, duracao_queda), "depois": (duracao_queda + 30, 10**6)}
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


ordem_teste = ["carga", "estresse", "pico", "escalabilidade", "falhas", "inicializacao"]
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
                       "n": len(vals), "valores": " | ".join(f"{v:.2f}" for v in vals)})
medias.sort(key=lambda m: (ordem_teste.index(m["teste"]) if m["teste"] in ordem_teste else 99, m["configuracao"]))


def media_series(lista_series):
    todas = sorted({j for s in lista_series for j in s})
    saida = []
    for j in todas:
        ws = [s[j] for s in lista_series if j in s]
        saida.append({k: statistics.mean(w[k] or 0 for w in ws) for k in ("t_s", "p95_ms", "media_ms", "rps", "falhas_pct")})
    return saida


tabela_series = {}
for teste in ("estresse", "pico"):
    linhas = []
    for arq in ARQS:
        for w in media_series(series[teste][arq]):
            linhas.append({"arquitetura": arq, **w})
    tabela_series[teste] = linhas
    gravar_csv(f"{teste}_janelas.csv", linhas)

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
    ws.append(["Abas: Medias (média de 3 repetições), Execucoes (cada repetição), séries temporais."])
    abas = [("Medias", medias), ("Execucoes", execucoes), ("Estresse_janelas", tabela_series["estresse"]),
            ("Pico_janelas", tabela_series["pico"]), ("Falhas_linha_tempo", linhas_tempo_falhas)]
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
            return m["media"], m["desvio_padrao"]
    return None, None


def salvar(fig, nome):
    fig.savefig(GRAF / f"{nome}.png")
    fig.savefig(GRAF / f"{nome}.pdf")
    plt.close(fig)


def legenda(ax, **kw):
    ax.legend(loc=kw.pop("loc", "upper left"), fontsize=8, **kw)


def barras_agrupadas(ax, grupos_rotulos, metricas, teste, fmt="{:.0f}", conf=None):
    """Barras A x B para várias métricas, com desvio-padrão e rótulo do valor."""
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


# 1) Carga: latência (média, p95, p99) e vazão
if any(l["teste"] == "carga" for l in execucoes):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.4), gridspec_kw={"width_ratios": [3, 1.3]})
    barras_agrupadas(a1, ["média", "p95", "p99"], ["lat_media_ms", "lat_p95_ms", "lat_p99_ms"], "carga")
    a1.set_ylabel("latência (ms)")
    a1.set_title("Teste de carga: latência (50 VUs, 5 min)")
    legenda(a1)
    barras_agrupadas(a2, ["vazão"], ["vazao_rps"], "carga")
    a2.set_ylabel("requisições/s")
    a2.set_title("Vazão")
    salvar(fig, "01_carga_latencia_vazao")

    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    barras_agrupadas(ax, ["GET /servicos", "POST /agendamentos", "POST .../cancelar"],
                     ["listar_servicos_p95_ms", "criar_agendamento_p95_ms", "cancelar_agendamento_p95_ms"], "carga")
    ax.set_ylabel("p95 (ms)")
    ax.set_title("Teste de carga: p95 por endpoint")
    legenda(ax)
    salvar(fig, "02_carga_p95_por_endpoint")

# 2) Estresse: linha do tempo (p95, vazão e falhas)
if tabela_series.get("estresse"):
    perfil = next((e["perfil"] for (t, _, _), e in extras.items() if t == "estresse" and "perfil" in e), {})
    estagios, dur = perfil.get("estagiosEstresse") or [], perfil.get("duracaoEstagioS") or 30
    fig, eixos = plt.subplots(3, 1, figsize=(8, 7.2), sharex=True)
    for arq in ARQS:
        s = [w for w in tabela_series["estresse"] if w["arquitetura"] == arq]
        t = [w["t_s"] for w in s]
        eixos[0].plot(t, [w["p95_ms"] for w in s], color=COR[arq], label=NOME[arq])
        eixos[1].plot(t, [w["rps"] for w in s], color=COR[arq], label=NOME[arq])
        eixos[2].plot(t, [w["falhas_pct"] for w in s], color=COR[arq], label=NOME[arq])
    oferta_t, oferta = [], []
    for i, alvo in enumerate(estagios):
        oferta_t += [i * dur, (i + 1) * dur]
        oferta += [alvo * 3, alvo * 3]
    eixos[1].plot(oferta_t, oferta, color=TINTA2, linewidth=1, linestyle="--", label="carga oferecida (3 req/iteração)")
    eixos[0].axhline(LIMITE_P95_MS, color=TINTA2, linewidth=1, linestyle=":")
    eixos[0].annotate("limite de ruptura: p95 = 1 s", (0, LIMITE_P95_MS), xytext=(2, 3), textcoords="offset points",
                      fontsize=7, color=TINTA2)
    eixos[0].set_yscale("log")
    eixos[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    eixos[0].set_ylabel("p95 (ms, log)")
    eixos[1].set_ylabel("vazão (req/s)")
    eixos[2].set_ylabel("falhas (%)")
    eixos[2].set_xlabel("tempo desde o início da medição (s)")
    from matplotlib.transforms import blended_transform_factory
    topo = blended_transform_factory(eixos[0].transData, eixos[0].transAxes)
    for i, alvo in enumerate(estagios):
        eixos[0].text(i * dur + dur / 2, 1.01, f"{alvo}", transform=topo, ha="center", va="bottom",
                      fontsize=6.5, color=TINTA2)
        for ax in eixos:
            ax.axvline(i * dur, color=GRADE, linewidth=0.8, zorder=0)
    eixos[0].set_title("Teste de estresse: taxa oferecida (iterações/s) em degraus de 30 s", pad=14)
    eixos[2].set_ylim(bottom=0, top=max(5, max((w["falhas_pct"] for w in tabela_series["estresse"]), default=0) * 1.1))
    legenda(eixos[1])
    salvar(fig, "03_estresse_linha_do_tempo")

    fig, ax = plt.subplots(figsize=(5.5, 3.2))
    barras_agrupadas(ax, ["taxa máx. sustentada\n(iterações/s)", "vazão de pico\n(req/s)"],
                     ["taxa_max_sustentada_it_s", "vazao_pico_rps"], "estresse")
    ax.set_title("Teste de estresse: ponto de ruptura")
    legenda(ax)
    salvar(fig, "04_estresse_ruptura")

# 3) Pico
if tabela_series.get("pico"):
    fig, eixos = plt.subplots(3, 1, figsize=(8, 6.6), sharex=True)
    vus_t = [0, 60, 70, 130, 140, 230]
    vus = [10, 10, 200, 200, 10, 10]
    eixos[0].plot(vus_t, vus, color=TINTA2, linewidth=1.5)
    eixos[0].set_ylabel("VUs")
    eixos[0].set_title("Teste de pico: 10 → 200 → 10 usuários virtuais")
    for arq in ARQS:
        s = [w for w in tabela_series["pico"] if w["arquitetura"] == arq]
        t = [w["t_s"] for w in s]
        eixos[1].plot(t, [w["p95_ms"] for w in s], color=COR[arq], label=NOME[arq])
        eixos[2].plot(t, [w["rps"] for w in s], color=COR[arq], label=NOME[arq])
    for ax in eixos:
        ax.axvspan(60, 140, color=GRADE, alpha=0.45, linewidth=0)
    eixos[1].set_yscale("log")
    eixos[1].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    eixos[1].set_ylabel("p95 (ms, log)")
    eixos[2].set_ylabel("vazão (req/s)")
    eixos[2].set_xlabel("tempo desde o início da medição (s) · faixa cinza = pico")
    legenda(eixos[1])
    salvar(fig, "05_pico_linha_do_tempo")

    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    barras_agrupadas(ax, ["base (10 VUs)", "pico (200 VUs)", "recuperação (10 VUs)"],
                     ["base_p95_ms", "pico_p95_ms", "recuperacao_p95_ms"], "pico")
    ax.set_ylabel("p95 (ms)")
    ax.set_title("Teste de pico: p95 por etapa")
    legenda(ax)
    salvar(fig, "06_pico_p95_por_etapa")

# 4) Escalabilidade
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
        es = [statistics.stdev(pontos[x]) if len(pontos[x]) > 1 else 0 for x in xs]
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

# 5) Recursos: CPU média e memória de pico por teste
testes_rec = [t for t in ordem_teste if t not in ("inicializacao", "escalabilidade") and any(l["teste"] == t for l in execucoes)]
if testes_rec:
    fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(11, 3.3))
    largura = 0.36
    for eixo, metrica, rot in ((a1, "cpu_media_pct", "CPU média somada (% de 1 núcleo)"),
                               (a2, "memoria_pico_mib", "memória de pico somada (MiB)"),
                               (a3, "containers", "containers em execução")):
        for i, arq in enumerate(ARQS):
            ys = [media_de(t, arq, metrica)[0] or 0 for t in testes_rec]
            xs = [j + (i - 0.5) * (largura + 0.03) for j in range(len(testes_rec))]
            bs = eixo.bar(xs, ys, largura, color=COR[arq], label=NOME[arq], edgecolor="white")
            for b, y in zip(bs, ys):
                eixo.annotate(f"{y:.0f}", (b.get_x() + b.get_width() / 2, y), xytext=(0, 2), textcoords="offset points",
                              ha="center", fontsize=6.5, color=TINTA)
        eixo.set_xticks(range(len(testes_rec)), testes_rec)
        eixo.set_title(rot, fontsize=9)
        eixo.grid(axis="x", visible=False)
    fig.suptitle("Uso de recursos durante os testes (docker stats)", x=0.01, ha="left", fontweight="bold", fontsize=10)
    fig.tight_layout()
    fig.legend(handles=a1.get_legend_handles_labels()[0], labels=[NOME[a] for a in ARQS], loc="upper right",
               ncol=2, fontsize=8, frameon=False, bbox_to_anchor=(1.0, 1.02))
    salvar(fig, "08_recursos")

    # CPU por container no teste de carga (microsserviços x monolito)
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    cols_cpu = []
    for arq in ARQS:
        for m in medias:
            if m["teste"] == "carga" and m["arquitetura"] == arq and m["metrica"].startswith("cpu_") and \
                    m["metrica"].endswith("_pct") and m["metrica"] not in ("cpu_media_pct", "cpu_pico_pct"):
                cols_cpu.append((arq, m["metrica"][4:-4].rsplit("-", 1)[0], m["media"]))
    if cols_cpu:
        nomes = [f"{n}" for _, n, _ in cols_cpu]
        bs = ax.bar(range(len(cols_cpu)), [v for _, _, v in cols_cpu], color=[COR[a] for a, _, _ in cols_cpu], edgecolor="white")
        for b, (_, _, v) in zip(bs, cols_cpu):
            ax.annotate(f"{v:.0f}", (b.get_x() + b.get_width() / 2, v), xytext=(0, 2), textcoords="offset points",
                        ha="center", fontsize=7, color=TINTA)
        ax.set_xticks(range(len(cols_cpu)), nomes, rotation=30, ha="right")
        ax.set_ylabel("CPU média (% de 1 núcleo)")
        ax.set_title("Teste de carga: CPU média por container")
        ax.grid(axis="x", visible=False)
        from matplotlib.patches import Patch
        ax.legend(handles=[Patch(color=COR[a], label=NOME[a]) for a in ARQS], loc="upper right", fontsize=8)
        salvar(fig, "09_carga_cpu_por_container")
    else:
        plt.close(fig)

# 6) Tolerância a falhas: taxa de sucesso por endpoint ao longo do tempo (média das repetições)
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

# 7) Inicialização e reimplantação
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
print("arquivos: execucoes.csv, medias.csv, estresse_janelas.csv, pico_janelas.csv, falhas_linha_tempo.csv, resultados.xlsx, graficos/")
