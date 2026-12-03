"""Create editable source charts with explicit column roles and per-mark provenance."""
import argparse
from collections import defaultdict
import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import tempfile
import warnings
from xml.etree import ElementTree as ET

COLORS = ("#185b83", "#ad4d2a", "#26795e", "#705493", "#856525", "#597384", "#8e3d63", "#626a35")
MARKERS = ("o", "s", "^", "D", "P", "v", "X", "h")
HATCHES = ("", "//", "..", "xx", "oo", "\\\\", "++", "--")
MISSING = {"", "na", "n/a", "null", "nan", "—", "-", "缺失"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def num(raw):
    text = str(raw).strip().replace("−", "-")
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text):
        raise ValueError(f"Invalid number {raw!r}")
    try:
        number = float(Decimal(text.replace(",", "")))
    except (InvalidOperation, OverflowError):
        raise ValueError(f"Invalid number {raw!r}") from None
    if not math.isfinite(number):
        raise ValueError(f"Nonfinite number {raw!r}")
    return number


def table(source, config):
    """Yield source row references and cells. Workbook coordinates are absolute."""
    ext = source.suffix.lower()
    count = int(config.get("header_row", 1))
    if count < 1:
        raise ValueError("header_row must be a positive source row number")
    if ext in (".csv", ".tsv", ".txt"):
        separator = config.get("delimiter", "\t" if ext == ".tsv" else ",")
        with source.open(encoding=config.get("encoding", "utf-8-sig"), newline="") as handle:
            reader = csv.reader(handle, delimiter=separator, strict=True)
            for index in range(count):
                header = next(reader, None)
                if header is None:
                    raise ValueError("No table header at requested row")
            start = reader.line_num + 1
            rows = []
            for cells in reader:
                if any(cells):
                    rows.append((f"line {start}" + (f"–{reader.line_num}" if reader.line_num != start else ""), cells))
                start = reader.line_num + 1
        return header, rows, None
    if ext == ".xlsx":
        import openpyxl
        workbook = openpyxl.load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            sheet = config.get("sheet")
            if not sheet and len(workbook.sheetnames) != 1:
                raise ValueError("Specify exact sheet when workbook has multiple sheets")
            ws = workbook[sheet] if sheet else workbook.active
            iterator = ws.iter_rows(min_row=count, values_only=True)
            header = next(iterator, None)
            if header is None:
                raise ValueError("Blank workbook header")
            end = max((i+1 for i, cell in enumerate(header) if cell is not None), default=0)
            rows = [(r, list(cells[:end])) for r, cells in enumerate(iterator, count+1)
                    if any(cell is not None for cell in cells[:end])]
            return list(header[:end]), rows, ws.title
        finally:
            workbook.close()
    raise ValueError("Use UTF-8 CSV/TSV or an explicitly selected XLSX sheet")


def locators(columns, row, sheet):
    if not sheet:
        return {col: f"{row}, column {i+1} ({col})" for col, i in columns.items()}
    from openpyxl.utils.cell import get_column_letter
    return {col: f"{sheet}!{get_column_letter(i+1)}{row}" for col, i in columns.items()}


def audit_sources(source, spec):
    kind = spec["kind"]
    if kind not in ("bar", "line", "scatter", "heatmap", "box"):
        raise ValueError("Use bar, line, scatter, heatmap, or box")
    categorical = bool(spec.get("x_categorical", kind in ("bar", "box", "heatmap")))
    if kind in ("bar", "box", "heatmap") and not categorical:
        raise ValueError(f"{kind} requires categorical x")
    xkey = spec["x"]
    series = spec.get("series") or [{"y": spec["y"], "name": spec.get("series_name"),
                                     "error": spec.get("error"), "unit": spec.get("yunit", "")}]
    if kind in ("heatmap", "box") and (len(series) != 1 or spec.get("group")):
        raise ValueError(f"{kind} expects one measured field and no extra grouping field")
    if any(bool(s.get("error_low")) != bool(s.get("error_high")) or
           (s.get("error") and s.get("error_low")) for s in series):
        raise ValueError("Use one symmetric column or both lower/upper error magnitudes")
    error_keys = {s[key] for s in series for key in ("error", "error_low", "error_high") if s.get(key)}
    if error_keys and (not spec.get("error_label") or kind in ("heatmap", "box")):
        raise ValueError("Error mapping requires a source-defined error_label and a supported chart type")
    required = {xkey} | {s["y"] for s in series} | error_keys
    if spec.get("group"):
        required.add(spec["group"])
    if kind == "heatmap":
        required.add(spec["heatmap_row"])
    header, rows, sheet = table(source, spec)
    named = [str(cell).strip() if cell is not None else "" for cell in header]
    if len(named) != len(set(named)) or any(not field for field in named):
        raise ValueError("Missing or duplicate column names")
    if required - set(named):
        raise ValueError(f"Missing columns: {sorted(required-set(named))}")
    idx = {field: named.index(field) for field in named if field in required}
    selected, omitted, seen = [], [], set()
    for row, cells in rows:
        if len(cells) != len(named):
            raise ValueError(f"Ragged source row: {row}")
        locations = locators(idx, row, sheet)
        vals = {key: cells[ci] for key, ci in idx.items()}
        if isinstance(vals[xkey], (date, datetime)):
            vals[xkey] = vals[xkey].isoformat()
        if vals[xkey] is None or not str(vals[xkey]).strip():
            raise ValueError(f"Missing x coordinate: {locations[xkey]}")
        x = str(vals[xkey]).strip() if categorical else num(vals[xkey])
        entry_group = str(vals[spec["group"]]).strip() if spec.get("group") else ""
        if spec.get("group") and (vals[spec["group"]] is None or not entry_group):
            raise ValueError(f"Missing group: {locations[spec['group']]}")
        for sindex, s in enumerate(series):
            ykey = s["y"]
            raw = vals[ykey]
            name = s.get("name") or ykey
            label = f"{entry_group} · {name}" if entry_group and len(series)>1 else (entry_group or name)
            point = {"series": label, "series_index": sindex, "group": entry_group, "x": x,
                     "x_raw": vals[xkey], "y_raw": raw, "source_x": locations[xkey], "source_y": locations[ykey],
                     "source_group": locations.get(spec.get("group")), "unit": s.get("unit", spec.get("yunit", ""))}
            if kind == "heatmap":
                rowkey = spec["heatmap_row"]
                if vals[rowkey] is None or not str(vals[rowkey]).strip():
                    raise ValueError(f"Missing heatmap row: {locations[rowkey]}")
                point.update(heatmap_row=str(vals[rowkey]).strip(), source_heatmap_row=locations[rowkey])
            if kind in ("bar", "heatmap"):
                signature = (label, point.get("heatmap_row"), x)
                if signature in seen:
                    raise ValueError(f"Duplicate cell/bar {signature!r}; require an explicit source aggregate")
                seen.add(signature)
            if raw is None or str(raw).strip().lower() in MISSING:
                omitted.append({"source_y": locations[ykey], "series": label, "x": x, "reason": "missing source observation"})
                point["y"] = None
            else:
                point["y"] = num(raw)
            configured = [s[key] for key in ("error_low", "error_high") if s.get(key)]
            if s.get("error"):
                configured = [s["error"], s["error"]]
            errors = [vals[key] for key in configured]
            point["error"] = None
            if configured:
                point["error_sources"] = [locations[key] for key in configured]
                point["error_raw"] = errors
                if not any(x is None or str(x).strip().lower() in MISSING for x in errors):
                    pair = [num(val) for val in errors]
                    if min(pair) < 0:
                        raise ValueError(f"Negative error magnitude: {point['error_sources']}")
                    point["error"] = pair
                elif point["y"] is not None:
                    omitted.append({"source_y": locations[ykey], "series": label, "x": x,
                                    "reason": "missing error magnitude", "error_sources": point["error_sources"]})
            selected.append(point)
    if not any(p["y"] is not None for p in selected):
        raise ValueError("No numeric observations for selected columns")
    name_keys = defaultdict(set)
    for p in selected:
        name_keys[p["series"]].add((p["series_index"], p["group"]))
    if any(len(keys)>1 for keys in name_keys.values()):
        raise ValueError("Displayed series names collide")
    units = {p["unit"] for p in selected}
    if len(units) > 1:
        raise ValueError("Values on one axis must share a unit. Use explicitly labeled panels for differing units.")
    for i,p in enumerate(selected,1):
        p["point_id"] = f"observation-{i:05d}"
    return selected, omitted, categorical


def render(source, spec, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.colors import is_color_like
    from matplotlib.ft2font import FT2Font
    import numpy as np
    from vector import inspect_svg

    kind = spec["kind"]
    points, omissions, categorical = audit_sources(source, spec)
    family = spec.get("font")
    all_labels = " ".join([str(spec.get(key, "")) for key in ("title", "xlabel", "ylabel", "error_label")]
                          + [p["series"]+" "+str(p["x"])+" "+str(p.get("heatmap_row","")) for p in points])
    if family is None:
        families = {f.name for f in font_manager.fontManager.ttflist}
        choices = ("Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei")
        family = next((f for f in choices if f in families), "DejaVu Sans") if any(ord(c)>12287 for c in all_labels) else "DejaVu Sans"
    font_file = font_manager.findfont(family, fallback_to_default=False)
    coverage = FT2Font(font_file).get_charmap()
    absent = sorted({char for char in all_labels if ord(char)>127 and ord(char) not in coverage})
    if absent and not spec.get("allow_missing_glyphs"):
        raise ValueError(f"Font {family!r} lacks {''.join(absent)!r}; choose an installed font with those glyphs")
    dpi = int(spec.get("dpi", 300))
    if not 36 <= dpi <= 1200:
        raise ValueError("dpi must be in 36..1200")
    size = spec.get("size_in", [7.3, 4.6])
    if len(size) != 2 or min(size) <= 0 or max(size)*dpi > 15000:
        raise ValueError("Export dimensions are invalid or too large")
    log = spec.get("yscale") == "log"
    if spec.get("yscale", "linear") not in ("linear", "log") or (log and kind in ("bar", "heatmap", "box")):
        raise ValueError("Use linear y for bars, heatmap and box charts")
    if log and any(p["y"] is not None and p["y"]-(p["error"] or [0])[0]<=0 for p in points):
        raise ValueError("Log y requires positive values and lower error endpoints")
    ylim = spec.get("ylim")
    if ylim and (ylim[0] >= ylim[1] or (kind == "bar" and not ylim[0]<=0<=ylim[1])):
        raise ValueError("Invalid y-range or missing zero baseline")
    if ylim and any(p["y"] is not None and (p["y"]-(p["error"] or [0,0])[0]<ylim[0] or
                                           p["y"]+(p["error"] or [0,0])[1]>ylim[1]) for p in points):
        raise ValueError("Y limits would hide a point or its uncertainty")
    xlim = spec.get("xlim")
    if xlim and not categorical and (xlim[0]>=xlim[1] or any(not xlim[0]<=p["x"]<=xlim[1] for p in points)):
        raise ValueError("X limits would hide a plotted observation")
    groups = defaultdict(list)
    for point in points:
        groups[point["series"]].append(point)
    if spec.get("series_order"):
        order = spec["series_order"]
        if len(order)!=len(groups) or set(order)!=set(groups):
            raise ValueError("series_order must name each series exactly once")
        groups = {name: groups[name] for name in order}
    if len(groups) > len(COLORS):
        raise ValueError("Split this many series into explicitly requested panels")
    cats = list(dict.fromkeys(p["x"] for p in points)) if categorical else []
    if spec.get("x_category_order"):
        desired = spec["x_category_order"]
        if not categorical or len(desired)!=len(cats) or set(desired)!=set(cats):
            raise ValueError("x_category_order must list each category exactly once")
        cats = desired
    x_index = {item:i for i,item in enumerate(cats)}
    hashes = hashlib.sha256(source.read_bytes()).hexdigest()
    chosen_color = spec.get("series_colors", {})
    if set(chosen_color)-set(groups) or any(not is_color_like(color) for color in chosen_color.values()):
        raise ValueError("series_colors must map existing series to valid colors")
    metadata = {"Creator": "research-data-chart", "Date": None}
    footer = spec.get("error_label", "")
    options = {"font.family": family, "font.size": float(spec.get("font_size", 10)),
               "svg.fonttype": "none", "svg.hashsalt": "source-chart", "pdf.fonttype": 42}
    completeness, styles = {}, []
    with matplotlib.rc_context(options):
        fig, ax = plt.subplots(figsize=size, layout="constrained")
        try:
            if footer:
                fig.text(.975, .018, f"Error bars: {footer}", ha="right", va="bottom", fontsize=8)
                fig.set_layout_engine("constrained", rect=(0, .046, 1, .95))
            if kind == "heatmap":
                row_levels = list(dict.fromkeys(p["heatmap_row"] for p in points))
                row_index = {item:i for i,item in enumerate(row_levels)}
                matrix = np.full((len(row_levels), len(cats)), np.nan)
                for p in points:
                    if p["y"] is not None:
                        matrix[row_index[p["heatmap_row"]], x_index[p["x"]]] = p["y"]
                from matplotlib.colors import Normalize
                norm = Normalize(vmin=np.nanmin(matrix), vmax=np.nanmax(matrix))
                cmap = plt.get_cmap(spec.get("cmap", "viridis"))
                from matplotlib.cm import ScalarMappable
                from matplotlib.patches import Rectangle
                for p in points:
                    if p["y"] is None:
                        continue
                    x,y = x_index[p["x"]], row_index[p["heatmap_row"]]
                    rect = Rectangle((x-.5,y-.5),1,1,facecolor=cmap(norm(p["y"])),edgecolor="white",linewidth=.4)
                    ax.add_patch(rect)
                    rect.set_gid(p["point_id"])
                    p["artist_id"] = p["point_id"]
                ax.set_ylim(len(row_levels)-.5,-.5)
                ax.set_xlim(-.5,len(cats)-.5)
                ax.set_yticks(range(len(row_levels)), row_levels)
                fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), ax=ax, label=spec.get("value_label", spec["ylabel"]))
            elif kind == "box":
                for position, name in enumerate(cats):
                    selected = [p for p in points if p["x"]==name and p["y"] is not None]
                    if not selected:
                        continue
                    values = [p["y"] for p in selected]
                    if len(values) < 2:
                        raise ValueError(f"Box group {name!r} has fewer than two observations")
                    artists = ax.boxplot([values], positions=[position], widths=.5, patch_artist=True, manage_ticks=False,
                                          boxprops={"facecolor":COLORS[0],"alpha":.45},
                                          medianprops={"color":"#202c38","linewidth":1.5})
                    artist_id = f"box-{position+1}"
                    artists["boxes"][0].set_gid(artist_id)
                    quartiles = np.percentile(values, [25,50,75])
                    completeness[artist_id] = {"observations":len(values),"Q1_median_Q3":quartiles.tolist(),
                                               "whisker_rule":"1.5 IQR; plotted fliers retained"}
                    for p in selected:
                        p["artist_id"] = artist_id
            else:
                for i,(label, series) in enumerate(groups.items()):
                    color = chosen_color.get(label,COLORS[i])
                    styles.append({"series":label,"color":color,"marker":MARKERS[i],"hatch":HATCHES[i]})
                    coordinate = lambda p: x_index[p["x"]] if categorical else p["x"]
                    if kind == "line":
                        if not spec.get("preserve_order"):
                            series.sort(key=coordinate)
                        if len({p["x"] for p in series}) != len(series) and not spec.get("preserve_order"):
                            raise ValueError(f"Line series {label!r} has repeated x; specify requested connection order")
                        line, = ax.plot([coordinate(p) for p in series], [float("nan") if p["y"] is None else p["y"] for p in series],
                                        color=color,linewidth=1.6,dashes=(() if i%2==0 else (4,2)),zorder=2)
                        line.set_gid(f"series-path-{i+1}")
                    plot = [p for p in series if p["y"] is not None]
                    for j,p in enumerate(plot):
                        x,y = coordinate(p),p["y"]
                        legend = label if j==0 else None
                        if kind=="bar":
                            unit_width=.8/len(groups)
                            x += (i-(len(groups)-1)/2)*unit_width
                            artist=ax.bar([x],[y],unit_width,color=color,label=legend,hatch=HATCHES[i],
                                          edgecolor="#344353",linewidth=.4)[0]
                            if spec.get("bar_labels"):
                                suffix=p["unit"]
                                amount=str(p["y_raw"])+(suffix if suffix in ("%","‰") else (" "+suffix if suffix else ""))
                                error_top=(p["error"] or [0,0])[1]
                                ax.annotate(amount, (x,y+error_top), xytext=(0,4),textcoords="offset points", ha="center",fontsize=8)
                        else:
                            artist, = ax.plot([x],[y],linestyle="none",marker=MARKERS[i],color=color,label=legend,markersize=5,zorder=4)
                        artist.set_gid(p["point_id"])
                        p["artist_id"] = p["point_id"]
                        if p["error"] is not None:
                            container=ax.errorbar([x],[y],yerr=[[p["error"][0]],[p["error"][1]]],fmt="none",ecolor="#26394a",capsize=3,zorder=3)
                            for part,named in zip(container.lines[1]+container.lines[2], ("lower-cap","upper-cap","whisker")):
                                part.set_gid(p["point_id"]+"-error-"+named)
                if kind=="bar" and spec.get("bar_labels") and ylim is None:
                    ax.margins(y=.15)
                if len(groups)>1 or spec.get("show_legend"):
                    ax.legend(frameon=False,labelspacing=.5)
            if categorical:
                ax.set_xticks(range(len(cats)),cats,rotation=spec.get("tick_rotation",0))
            if xlim:
                ax.set_xlim(xlim)
            if ylim:
                ax.set_ylim(ylim)
            if log:
                ax.set_yscale("log")
            ax.set(xlabel=spec["xlabel"],ylabel=spec["ylabel"],title=spec.get("title",""))
            ax.spines[["top","right"]].set_visible(False)
            if kind not in ("heatmap",):
                ax.grid(axis="y",color="#dfe6ed",linewidth=.65)
                ax.set_axisbelow(True)
            out.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=out) as tempdir:
                stage=Path(tempdir)
                with warnings.catch_warnings(record=True) as render_warnings:
                    warnings.simplefilter("always")
                    for ext in ("svg","pdf","png"):
                        fmt_meta=metadata if ext=="svg" else ({"Creator":"research-data-chart","CreationDate":None} if ext=="pdf" else {"Software":"research-data-chart"})
                        fig.savefig(stage / f"chart.{ext}",dpi=dpi,metadata=fmt_meta,transparent=bool(spec.get("transparent")))
                report = inspect_svg(stage / "chart.svg")
                report.update({"dpi":dpi,"physical_size_in":size,"font":family,"missing_glyphs":absent,
                               "axes":{"x":[float(a) for a in ax.get_xlim()],"y":[float(a) for a in ax.get_ylim()]},
                               "render_warnings":sorted({str(w.message) for w in render_warnings}),
                               "source_sha256":hashes,"summary_boxes":completeness,"series_styles":styles,
                               "omissions":omissions,"plotted_observations":sum("artist_id" in p for p in points)})
                tree = ET.parse(stage / "chart.svg")
                ids = {e.get("id") for e in tree.iter()}
                if any(p["artist_id"] not in ids for p in points if "artist_id" in p):
                    raise ValueError("SVG is missing a mapped artist")
                write(stage / "point-map.json", {"source_file": spec.get("source_label",source.name),
                                                "source_sha256":hashes,"points":points})
                write(stage / "export-check.json",report)
                write(stage / "chart-spec.json",spec)
                for f in stage.iterdir():
                    shutil.move(f,out/f.name)
        finally:
            plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("spec",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--edit-svg",action="store_true",help="Apply a guarded visual edit to an existing editable source")
    parser.add_argument("--dpi",type=int,default=300,help="Raster export dpi for --edit-svg")
    args=parser.parse_args()
    spec=load(args.spec)
    if not args.edit_svg:
        render(args.source,spec,args.out)
        return
    from svg_edit import apply
    from vector import render as export
    path=args.out / "chart.svg"
    report=apply(args.source,spec,path)
    report.update(export(path,path.with_suffix(""),args.dpi))
    write(args.out / "edit-check.json",report)


if __name__=="__main__":
    main()
