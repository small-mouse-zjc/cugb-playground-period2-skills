import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / ".claude" / "skills"

def json_put(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

def tool(skill, script, *args, fail=False):
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(skill / "scripts" / script), *map(str,args)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    if (result.returncode != 0) != fail:
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout

def check_all(path):
    import pptx
    import yaml
    from PIL import Image
    result_case = path / "case.json"
    result_draft = path / "draft.json"
    json_put(result_case, {"case_id":"local-smoke", "output_contract": {
        "type":"object", "required":["case_id","status","evidence"], "properties":{
            "evidence":{"type":"array","items":{"type":"string"}}}}})
    template_path = path / "template.pptx"
    pptx.Presentation().save(template_path)
    print("Template:", template_path)
    for skill in sorted(SKILLS.iterdir()):
        if not skill.is_dir():
            continue
        files = [f for f in skill.rglob("*") if f.is_file()]
        assert len(files) <= 50 and sum(f.stat().st_size for f in files) < 2_000_000
        for f in files:
            assert not f.is_symlink() and f.stat().st_size < 500_000
            assert not re.search(r"(?:ghp|github_pat|asp)_[A-Za-z0-9]{20,}", f.read_text(encoding="utf-8"))
        config = yaml.safe_load((skill/"SKILL.md").read_text(encoding="utf-8").split("---", 2)[1])
        assert config["name"] == skill.name and config["description"]
        assert (skill / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().endswith("/" + skill.name)
        out = path / skill.name
        out.mkdir(exist_ok=True)
        refs = skill / "references"
        mode = None
        if (refs / "example-diagram.json").exists():
            svg = out/"figure.svg"
            tool(skill,"diagram.py",refs/"example-diagram.json",svg)
            metrics = json.loads(tool(skill,"vector.py",svg))
            assert metrics["live_text_count"] >= 4 and metrics["groups"] >= 6
            img = ET.parse(svg)
            edges = [e for e in img.iter() if e.get("data-relation")]
            assert len(edges) == 1 and edges[0].get("data-evidence-id") == "demo-edge"
            marker = edges[0][1].get("data-tip")
            assert marker == ("bar" if skill.name == "research-schematic" else "arrow")
            invalid = json.loads((refs/"example-diagram.json").read_text(encoding="utf-8"))
            invalid["edges"][0]["to"] = "missing-node"
            json_put(out/"invalid.json",invalid)
            tool(skill,"diagram.py",out/"invalid.json",out/"invalid.svg",fail=True)
            art = svg.name
            if mode is None:
                try:
                    import pymupdf
                except ImportError:
                    mode = "no-svg-renderer"
                else:
                    mode = "pymupdf"
            if mode == "pymupdf":
                render = json.loads(tool(skill, "vector.py", svg, "--render-to", out/"figure", "--dpi", 110))
                assert render["requested_raster_dpi"] == 110 and len(render["png_pixels"]) == 2
                with Image.open(out/"figure.png") as image:
                    assert image.width > 100 and image.getbbox()
                    scale = image.width / 650
                    x0, x1 = (402, 405) if marker == "bar" else (395, 397)
                    tip_area = image.convert("RGB").crop((round(x0*scale), round(151*scale),
                                                         round(x1*scale), round(153*scale)))
                    assert min(low for low, _ in tip_area.getextrema()) < 190, skill.name
                with pymupdf.open(out/"figure.pdf") as pdf:
                    assert len(pdf) == 1
                print("  SVG rendered to PNG/PDF")
        elif (refs / "example-chart.json").exists():
            tool(skill,"chart.py",refs/"example-data.csv",refs/"example-chart.json",out)
            tool(skill,"vector.py",out/"chart.svg")
            mapping = json.loads((out/"point-map.json").read_text(encoding="utf-8"))
            actual = {(row["line_end"],row["series"]):(row["x"],row["y"],row["error"]) for row in mapping}
            assert actual == {(2,"Sample 1"):("A",4.25,.4),(3,"Sample 2"):("A",3.5,.2),
                              (4,"Sample 1"):("B",6.0,.5),(5,"Sample 2"):("B",5.25,.3)}
            with Image.open(out/"chart.png") as image:
                assert image.size == (1110, 705)
            assert (out/"chart.pdf").read_bytes().startswith(b"%PDF-")
            invalid = out/"duplicate.csv"
            invalid.write_bytes((refs/"example-data.csv").read_bytes() + b"A,4.25,Sample 1,0.4\n")
            tool(skill,"chart.py",invalid,refs/"example-chart.json",out/"invalid",fail=True)
            art = "chart.svg"
        else:
            plan = refs/"example-deck-plan.json"
            deck = out/"deck.pptx"
            tool(skill,"deck.py","make",template_path,plan,deck)
            orig = json.loads(tool(skill,"deck.py","inspect",template_path))
            info = json.loads(tool(skill,"deck.py","inspect",deck))
            assert all(info["template_parts"].get(part) == value
                       for part, value in orig["template_parts"].items())
            assert set(info["template_parts"]) - set(orig["template_parts"]) == {"ppt/theme/theme2.xml"}
            assert info["slides"][0]["layout"] == orig["layouts"][1]["part"]
            assert info["slides"][0]["notes"] == "Explain the visual and transition to the limitation."
            edited = out/"edited.pptx"
            tool(skill,"deck.py","patch",deck,plan,edited)
            delta = json.loads(tool(skill,"deck.py","diff",deck,edited))
            assert not delta["template_parts_changed"] and not delta["canvas_changed"]
            assert len(delta["slides_changed"]) == 1
            change = delta["slides_changed"][0]
            assert change["changed_shape_ids"] == [2] and not change["notes_changed"] and not change["layout_changed"]
            tool(skill,"deck.py","patch",edited,plan,out/"ambiguous.pptx",fail=True)
            art = deck.name
        printed = json.loads(tool(skill,"result.py","inspect","--case",result_case))
        assert printed["case_id"] == "local-smoke"
        json_put(result_draft, {"case_id":"local-smoke","status":"partial","evidence":[1]})
        tool(skill,"result.py","finish","--case",result_case,"--draft",result_draft,
             "--out",out,"--artifact",art,fail=True)
        json_put(result_draft, {"case_id":"local-smoke","status":"partial","evidence":["synthetic source"]})
        tool(skill,"result.py","finish","--case",result_case,"--draft",result_draft,"--out",out,"--artifact",art)
        assert json.loads((out/"result.json").read_text(encoding="utf-8"))["status"] == "partial"
        print(f"PASS {skill.name}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", type=Path, help="Keep synthetic outputs at this location")
    args = parser.parse_args()
    if args.artifacts:
        args.artifacts.mkdir(parents=True, exist_ok=True)
        check_all(args.artifacts.resolve())
    else:
        with TemporaryDirectory() as scratch:
            check_all(Path(scratch))
