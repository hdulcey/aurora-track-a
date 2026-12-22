"""Gráfica del antes y el después a partir de resultados/conversaciones.csv."""
import csv

import matplotlib.pyplot as plt

VAR = [("Base sin caché", "Base"), ("Prefix caching", "Caché"), ("Caché + AWQ", "Caché + AWQ"),
       ("Final con gateway, K=3", "Caché + AWQ\n+ gateway (K=3)")]


def antes_despues(csv_in="resultados/conversaciones.csv", salida="resultados/antes_despues.png"):
    d = {(r["nombre"], int(r["conversaciones"])): r for r in csv.DictReader(open(csv_in, encoding="utf-8"))}
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.0))
    for a, col, lim, t in ((ax[0], "ttft_t4_p95_ms", 500, "TTFT p95 (ms)"), (ax[1], "itl_p95_ms", 50, "ITL p95 (ms)")):
        mx = max(float(d[v, 60][col]) for v, _ in VAR)
        a.axvline(lim, color="#444", ls="--", lw=1); a.text(lim, -.62, f" objetivo {lim}", fontsize=8.5, color="#444", va="center")
        for j, (c, color) in enumerate(((40, "#2a6fbb"), (60, "#e08a2e"))):
            for i, (v, _) in enumerate(VAR):
                x, y = float(d[v, c][col]), i + (j - .5) * .36
                a.barh(y, x, .34, color=color, label=f"{c} conversaciones" if i == 0 else None)
                a.text(x + mx * .012, y, f"{x:,.0f}", va="center", fontsize=9, bbox=dict(fc="white", ec="none", pad=.6))
        a.set_yticks(range(4), [e for _, e in VAR]); a.set_ylim(3.5, -.85); a.set_xlim(0, mx * 1.12)
        a.set_title(t, loc="left", fontsize=11, fontweight="bold"); a.spines[["top", "right"]].set_visible(False)
    ax[1].set_yticklabels([]); ax[1].legend(frameon=False, loc="lower right", fontsize=9)
    fig.tight_layout(); fig.savefig(salida, dpi=170)


if __name__ == "__main__":
    antes_despues()
