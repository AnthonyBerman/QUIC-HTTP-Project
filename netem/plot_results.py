"""Draw the slide charts from netem/results.csv into netem/charts/.

    pip install -r requirements.txt
    python netem/plot_results.py
"""

import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
COLORS = {"HTTP/2": "#257de0", "HTTP/3": "#f47230"}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

# (file, test, metric, x column, x label, title, subtitle)
CHARTS = [
    ("handshake.png", "handshake", "handshake", "rtt_ms", "Round-trip time of the link (ms)",
     "HTTP/3 connects in one round trip, HTTP/2 in two",
     "Time to finish the handshake on a new connection, no packet loss"),
    ("small_requests.png", "small_during_big", "small_request", "loss_percent", "Packet loss (%)",
     "Small requests stay fast on HTTP/3 during a large download",
     "Time for a 1 KB request while a 100 MB download runs on the same connection, 50 ms round trip"),
    ("three_files.png", "three_files", "file_1000000", "loss_percent", "Packet loss (%)",
     "Three files on one connection: total time",
     "1 KB + 100 KB + 1 MB downloaded at the same time, new connection, 50 ms round trip"),
]


def load():
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    with open(HERE / "results.csv", newline="") as file:
        for row in csv.DictReader(file):
            for column in ("rtt_ms", "loss_percent"):
                data[(row["test"], row["metric"], column)][row["protocol"]][float(row[column])].append(
                    float(row["milliseconds"]))
    return data


def draw(data, filename, test, metric, column, x_label, title, subtitle):
    figure, axis = plt.subplots(figsize=(8, 4.5), dpi=200)
    ends = []
    for protocol, by_x in data[(test, metric, column)].items():
        xs = sorted(by_x)
        ys = [statistics.median(by_x[x]) for x in xs]
        axis.plot(xs, ys, color=COLORS[protocol], linewidth=2, marker="o", markersize=8,
                  markeredgecolor="white", markeredgewidth=2, solid_capstyle="round",
                  label=protocol, clip_on=False, zorder=3)
        ends.append((xs[-1], ys[-1], protocol))

    top = max(y for _, y, _ in ends)
    for x, y, protocol in ends:  # value label at the end of each line, in text color
        axis.annotate(f"{protocol}  {y:,.0f} ms", (x, y), xytext=(10, 0), textcoords="offset points",
                      va="center", color=TEXT, fontsize=10)

    xs = sorted(next(iter(data[(test, metric, column)].values())))
    axis.set_xticks(xs, [f"{x:g}" for x in xs])
    axis.set_xlim(min(xs), max(xs))
    axis.set_ylim(0, top * 1.1)
    axis.yaxis.set_major_formatter(lambda value, _: f"{value:,.0f}")
    axis.set_xlabel(x_label, color=MUTED, fontsize=10)
    axis.set_ylabel("Median time (ms)", color=MUTED, fontsize=10)
    axis.grid(axis="y", color=GRID, linewidth=1)
    axis.set_axisbelow(True)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(GRID)
    axis.tick_params(colors=MUTED, length=0, labelsize=10)

    figure.suptitle(title, x=0.07, y=0.97, ha="left", fontsize=14, fontweight="bold", color=TEXT)
    figure.text(0.07, 0.875, subtitle, ha="left", fontsize=10, color=MUTED)
    axis.legend(loc="upper left", frameon=False, fontsize=10, labelcolor=TEXT, ncols=2,
                bbox_to_anchor=(0, 1.08), borderaxespad=0, handlelength=1.6)
    figure.subplots_adjust(left=0.1, right=0.8, top=0.76, bottom=0.14)
    (HERE / "charts").mkdir(exist_ok=True)
    figure.savefig(HERE / "charts" / filename, facecolor="white")
    plt.close(figure)


if __name__ == "__main__":
    results = load()
    for chart in CHARTS:
        draw(results, *chart)
        print("wrote", HERE / "charts" / chart[0])
