"""Draw the README charts from the recorded benchmark reports. No model calls: `python scripts/make_charts.py`."""
import json, re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"
THEMES = {"light": dict(bg="#fff", ink="#1d1f23", sub="#5f6368", grey="#9aa0a6", flt="#1d1f23"),
          "dark": dict(bg="#222427", ink="#eff0f1", sub="#9c9ea3", grey="#6b6e75", flt="#c9cbcf")}
ACC = "#ff4a1f"
BG = INK = SUB = GREY = FLT = ""


def use(name):
    global BG, INK, SUB, GREY, FLT
    t = THEMES[name]
    BG, INK, SUB, GREY, FLT = t["bg"], t["ink"], t["sub"], t["grey"], t["flt"]


use("light")
FONT = "font-family='Funnel Sans,Segoe UI,Helvetica,Arial,sans-serif'"


def vqs_table(heading):
    """Rows of the markdown table under `heading` in the VersionQA test report, keyed by first column."""
    text = (ROOT / "bench" / "report-vqs-test-1.md").read_text(encoding="utf-8")
    block = text.split(heading, 1)[1].split("\n\n")[1]
    rows = [[c.strip() for c in l.strip("|").split("|")] for l in block.splitlines()]
    return rows[0], {r[0]: r[1:] for r in rows[2:]}


def mh_allgold():
    text = (ROOT / "bench" / "report-mh-eval-2.md").read_text(encoding="utf-8")
    row = lambda arm: [c.strip() for c in re.search(rf"^\| {arm} \|.*$", text, re.M).group(0).strip("|").split("|")]
    return float(row("dense")[4]), float(row("dsge")[4])  # all-gold column


def svg(w, h, body, title):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' role='img' aria-label='{escape(title)}' {FONT}>"
            f"<title>{escape(title)}</title><rect width='{w}' height='{h}' fill='{BG}'/>{body}</svg>")


def text(x, y, s, size=13, fill=None, anchor="start", weight=400):
    fill = fill or INK
    return f"<text x='{x}' y='{y}' font-size='{size}' fill='{fill}' text-anchor='{anchor}' font-weight='{weight}'>{escape(str(s))}</text>"


def bars(x0, y0, w, groups, series, vmax, fmt, bar_h=18, gap=6, label_w=0):
    """Horizontal grouped bars. groups: [(label, [values...])]; series: [(name, colour)]."""
    out, y = [], y0
    for label, vals in groups:
        out.append(text(x0, y + 13, label, 13, INK, weight=600))
        y += 20
        for v, (name, col) in zip(vals, series):
            bw = max(1.5, (w - label_w - 56) * v / vmax)
            out.append(f"<rect x='{x0 + label_w}' y='{y}' width='{bw:.1f}' height='{bar_h}' rx='2' fill='{col}'/>")
            out.append(text(x0 + label_w + bw + 8, y + 13, fmt(v), 12, INK, weight=600))
            y += bar_h + 3
        y += gap + 8
    return "".join(out), y


def legend(x, y, series):
    out = []
    for name, col in series:
        out.append(f"<rect x='{x}' y='{y - 10}' width='12' height='12' rx='2' fill='{col}'/>{text(x + 18, y, name, 12)}")
        x += 18 + 7 * len(name) + 26
    return "".join(out)


def headline():
    res = json.loads((ROOT / "proveit" / "web" / "results.json").read_text(encoding="utf-8"))
    arms = {a["id"]: a for a in res["benchmarks"]["2wiki"]["arms"]}
    _, ty = vqs_table("## Accuracy by question type")
    head, _ = vqs_table("## Accuracy by question type")
    arm_acc = {}
    t = (ROOT / "bench" / "report-vqs-test-1.md").read_text(encoding="utf-8")
    for m in re.finditer(r"^\| (naive|vfilter-diff|graph-dict) \| ([0-9.]+) \|", t, re.M):
        arm_acc[m.group(1)] = float(m.group(2))
    mh_d, mh_g = mh_allgold()
    pct = lambda v: f"{v:.1f}%"
    body = text(24, 34, "Where the graph helps, ties and loses", 20, INK, weight=700)
    body += text(24, 56, "Same text, same reader model and token budget on both sides. Every bar is read from a committed report.", 13, SUB)
    ser1, ser2 = [("Vector RAG", GREY), ("HopGraph", ACC)], [("Vector RAG", GREY), ("Plain metadata filter", FLT), ("HopGraph", ACC)]
    y = 96
    body += text(24, y, "2WikiMultiHopQA: questions with every needed source found (500 dev questions)", 14, INK, weight=700)
    b, y = bars(24, y + 14, 820, [("", [arms["dense"]["allgold"] * 100, arms["dsge"]["allgold"] * 100])], ser1, 100, pct)
    body += b + legend(24, y + 6, ser1)
    y += 46
    body += text(24, y, "VersionQA-Software: answer accuracy (706 held-out test questions)", 14, INK, weight=700)
    b, y = bars(24, y + 14, 820, [("", [arm_acc["naive"] * 100, arm_acc["vfilter-diff"] * 100, arm_acc["graph-dict"] * 100])], ser2, 100, pct)
    body += b + legend(24, y + 6, ser2)
    y += 46
    body += text(24, y, "MultiHop-RAG (news): questions with every needed source found (488 paired)", 14, INK, weight=700)
    b, y = bars(24, y + 14, 820, [("", [mh_d * 100, mh_g * 100])], ser1, 100, pct)
    body += b + legend(24, y + 6, ser1)
    body += text(24, y + 36, "On VersionQA the plain filter ties HopGraph, so the gain is version scope plus change records, not the graph. On news the graph loses.", 12, SUB)
    return svg(880, y + 56, body, "Benchmark results: HopGraph wins on 2Wiki, ties a metadata filter on VersionQA, loses on MultiHop-RAG")


def by_type():
    head, rows = vqs_table("## Accuracy by question type")
    idx = {n: head.index(n) - 1 for n in ("naive", "vfilter", "graph-dict")}
    ser = [("Vector RAG", GREY), ("Plain metadata filter", FLT), ("HopGraph", ACC)]
    groups = [(f"{k}  (n={v[0]})", [float(v[idx["naive"]]) * 100, float(v[idx["vfilter"]]) * 100, float(v[idx["graph-dict"]]) * 100]) for k, v in rows.items()]
    body = text(24, 34, "VersionQA-Software accuracy by question type", 20, INK, weight=700)
    body += text(24, 56, "706 held-out test questions. Type slices are post hoc; read them as where to look, not as proof.", 13, SUB)
    body += legend(24, 84, ser)
    b, y = bars(24, 104, 820, groups, ser, 100, lambda v: f"{v:.0f}%")
    return svg(880, y + 16, body + b, "VersionQA-Software accuracy by question type for vector RAG, a metadata filter and HopGraph")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    web = ROOT / "proveit" / "web"
    for theme, folder, suffix in (("light", OUT, ""), ("dark", web, "-dark")):
        use(theme)
        (folder / f"headline{suffix}.svg").write_text(headline(), encoding="utf-8")
        (folder / f"vqs-by-type{suffix}.svg").write_text(by_type(), encoding="utf-8")
    print("wrote light charts to docs/img and dark charts to proveit/web")
