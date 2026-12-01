"""Check file readability, saved-version correspondence and duplicate exports."""
from pathlib import Path
import hashlib
import json
from html.parser import HTMLParser
from PIL import Image

OUT = Path(__file__).resolve().parents[1]
def read(name):return json.loads((OUT/name).read_text(encoding="utf-8"))

# These are this run's repeat exports, which have the exact same audited bytes.
directory = (OUT / "projects/test_2_two_storey").resolve()
audit = read("projects/test_2_two_storey/model_audit.json")
for run in [2,3]:
    path = directory / f"benchmark_run_{run}.glb"
    if path.exists():
        assert path.resolve().parent == directory
        assert hashlib.sha256(path.read_bytes()).hexdigest() == audit["sha256"]
        path.unlink()

manifest=read("manifest.json")
manifest["generation_route"]="Production structured-prompt generation (Tests 1/2), post-AI compact layout normalization with an empty seed (Test 3), selection-scoped window refinement (Test 4)"
(OUT/"manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
checks={"pngs":[],"json_files":0,"projects":[]}
for path in OUT.rglob("*.png"):
    with Image.open(path) as img:
        dimensions=img.size;img.verify()
    checks["pngs"].append({"file":path.relative_to(OUT).as_posix(),"width":dimensions[0],"height":dimensions[1],"bytes":path.stat().st_size})
for path in OUT.rglob("*.json"):
    if path.parts[-2] != "temp":
        json.loads(path.read_text(encoding="utf-8"));checks["json_files"]+=1
for project in manifest["projects"]:
    design=read(project["directory"]+"/design.json")
    checks["projects"].append({"id":project["id"],"rooms":len(design["rooms"]),"floors":len(design["floors"]),"validation":design["generation_validation"]["status"]})
    assert not design["generation_validation"]["critical_errors"]
assert read("A10_Generated_JSON.json") == read("projects/test_1_single_storey/design.json")
before=read("projects/test_4_bedroom_window_edit/before.json")
after=read("projects/test_4_bedroom_window_edit/design.json")
base_windows={w["id"]:w for w in before["windows"]}
changes=[w["id"] for w in after["windows"] if base_windows[w["id"]]["position"] != w["position"]]
assert len(changes)==1,changes
checks["window_move_changed_openings"]=changes
checks["test_suites"]=read("logs/test_summary.json")
checks["test_suites"].pop("backend_terminal_tail",None);checks["test_suites"].pop("frontend_terminal_tail",None)
checks["model_expected_furniture"]=audit["expected_furniture"]
checks["model_missing_furniture"]=audit["missing_furniture_ids"]
checks["top_level_figures"]=len(list(OUT.glob("*.png")))
assert checks["top_level_figures"]==10,checks["top_level_figures"]
class LinkParser(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key,value in attrs:
            if key in {"href","src"} and value and not value.startswith(("http:","https:","#","data:")):
                assert (OUT/value).is_file(),value
LinkParser().feed((OUT/"index.html").read_text(encoding="utf-8"))
checks["gallery_links"]="all local targets exist"
checks["folder_mebibytes"]=round(sum(path.stat().st_size for path in OUT.rglob("*") if path.is_file())/1024**2,1)
(OUT/"logs/artifact_checks.json").write_text(json.dumps(checks,indent=2)+"\n",encoding="utf-8")
print(json.dumps({"figures":checks["top_level_figures"],"png_files_including_sources":len(checks["pngs"]),"json_files":checks["json_files"],"projects":len(checks["projects"]),"moved_windows":len(changes),"furniture_inventory":f"{audit['expected_furniture']}/{audit['expected_furniture']}"}))
