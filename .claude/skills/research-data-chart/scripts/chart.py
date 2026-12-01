"""Draw native SVG/PDF/PNG plus a point ledger from a specified CSV/TSV."""
import argparse
import csv
from collections import defaultdict
import json
from pathlib import Path

def parse_rows(source, spec):
    separator = spec.get("delimiter", "\t" if source.suffix.lower() == ".tsv" else ",")
    fields = {spec["x"], spec["y"]} | {spec[key] for key in ("group", "error") if spec.get(key)}
    with source.open(encoding=spec.get("encoding", "utf-8-sig"), newline="") as handle:
        reader = csv.DictReader(handle, delimiter=separator)
        header = reader.fieldnames or []
        if len(header) != len(set(header)):
            raise ValueError("Duplicate source column names")
        if fields - set(header):
            raise ValueError(f"Missing source columns: {sorted(fields - set(header))}")
        rows = []
        for row in reader:
            if None in row or any(row[field] in (None, "") for field in fields):
                raise ValueError(f"Incomplete or ragged row ending on line {reader.line_num}")
            rows.append((reader.line_num, row))
        if not rows:
            raise ValueError("No observations")
    return rows

def draw(source, spec, out):
    import math
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42})
    if spec.get("font"):
        matplotlib.rcParams["font.family"] = spec["font"]
    kind = spec["kind"]
    if kind not in ("bar", "line", "scatter"):
        raise ValueError("Helper supports bar, line and scatter; use case-specific plotting for other kinds")
    groups = defaultdict(list)
    def checked_float(value):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("Non-finite plotted value")
        return value
    if spec.get("error") and not spec.get("error_label"):
        raise ValueError("Provide source-defined error_label when mapping an error column")
    for line, row in parse_rows(source, spec):
        name = row[spec["group"]] if spec.get("group") else spec.get("series_name", "")
        x = row[spec["x"]] if kind == "bar" or spec.get("x_categorical") else checked_float(row[spec["x"]])
        y = checked_float(row[spec["y"]])
        error = checked_float(row[spec["error"]]) if spec.get("error") else None
        if error is not None and error < 0:
            raise ValueError(f"Negative error magnitude in source record at line {line}")
        groups[name].append((x, y, error, line))
    fig, ax = plt.subplots(figsize=spec.get("size_in", [7.4, 4.7]), layout="constrained")
    markers = ["o", "s", "^", "D", "P", "v", "X", "<", ">"]
    if len(groups) > len(markers):
        raise ValueError("Use panels or another explicit contrast scheme for this many series")
    cats = list(dict.fromkeys(x for series in groups.values() for x, *_ in series))
    if spec.get("x_category_order"):
        order = spec["x_category_order"]
        if len(order) != len(set(order)) or set(order) != set(cats):
            raise ValueError("x_category_order must list each category exactly once")
        cats = order
    cat_pos = {key: i for i, key in enumerate(cats)}
    if kind == "bar" and (spec.get("yscale", "linear") != "linear" or
                          ("ylim" in spec and not spec["ylim"][0] <= 0 <= spec["ylim"][1])):
        raise ValueError("Bar baseline at zero must be included on a linear y axis")
    manifest = []
    y_positive = spec.get("yscale") == "log"
    for index, (name, series) in enumerate(groups.items()):
        if kind == "bar" and len({row[0] for row in series}) != len(series):
            raise ValueError(f"Duplicate bars for series {name!r}; provide explicit aggregates")
        if kind == "line" and not spec.get("preserve_order"):
            series = sorted(series, key=lambda point: cat_pos[point[0]] if spec.get("x_categorical") else point[0])
        x, y, error, line = zip(*series)
        yerr = error if spec.get("error") else None
        if y_positive and any(v - (e or 0) <= 0 for v, e in zip(y, error)):
            raise ValueError("Logarithmic y axis requires positive values and lower error bounds")
        if kind == "bar":
            width = .78 / len(groups)
            positions = [cat_pos[key] + (index - (len(groups)-1)/2) * width for key in x]
            artist = ax.bar(positions, y, width, yerr=yerr, capsize=3, label=name or None,
                            hatch=["", "//", "..", "xx", "oo", "\\\\", "++", "--", "**"][index])
            for j, patch in enumerate(artist):
                patch.set_gid(f"series-{index+1}-point-{j+1}")
        else:
            positions = [cat_pos[key] for key in x] if spec.get("x_categorical") else x
            container = ax.errorbar(positions, y, yerr=yerr, marker=markers[index], capsize=3,
                                    linestyle="-" if kind == "line" else "none", label=name or None)
            container.lines[0].set_gid(f"series-{index+1}")
        manifest.extend({"artist_id": f"series-{index+1}" + (f"-point-{j+1}" if kind == "bar" else ""),
                         "point_in_series": j+1, "series": name, "x": x[j], "y": y[j], "error": error[j],
                         "source_file": spec.get("source_label", source.name), "line_end": line[j],
                         "columns": {k: spec[k] for k in ("x", "y", "group", "error") if spec.get(k)}}
                        for j in range(len(x)))
    if kind == "bar" or spec.get("x_categorical"):
        ax.set_xticks(range(len(cats)), cats, rotation=spec.get("tick_rotation", 0))
    if y_positive:
        ax.set_yscale("log")
    if spec.get("ylim"):
        ax.set_ylim(spec["ylim"])
    if spec.get("xlim"):
        ax.set_xlim(spec["xlim"])
    ax.set(xlabel=spec["xlabel"], ylabel=spec["ylabel"], title=spec.get("title", ""))
    if spec.get("error_label"):
        fig.text(.99, .02, f"Error bars: {spec['error_label']}", ha="right", va="bottom", fontsize=8,
                 bbox={"facecolor": "white", "linewidth": 0})
        fig.set_layout_engine("constrained", rect=(0, .045, 1, .955))
    if any(groups):
        ax.legend(frameon=False)
    ax.spines[["right", "top"]].set_visible(False)
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("svg", "pdf", "png"):
        fig.savefig(out / f"chart.{ext}", dpi=spec.get("dpi", 300))
    plt.close(fig)
    (out / "point-map.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n",
                                       encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    draw(args.source, json.loads(args.spec.read_text(encoding="utf-8-sig")), args.out)

if __name__ == "__main__":
    main()
