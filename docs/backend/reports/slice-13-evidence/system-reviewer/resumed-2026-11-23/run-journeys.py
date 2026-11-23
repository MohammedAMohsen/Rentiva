"""Run each CI journey sequentially for an independent system review."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[6]
BACKEND = ROOT / "backend"
OUT = Path(__file__).resolve().parent
PYTHON = BACKEND / ".venv/bin/python"

def manifest():
    paths = [*BACKEND.joinpath("apps").rglob("*.py"), *BACKEND.joinpath("config").rglob("*.py"), *BACKEND.joinpath("scripts").glob("*.py"), *BACKEND.joinpath("locale").rglob("*.po"), *BACKEND.joinpath("locale").rglob("*.mo"), *ROOT.joinpath("postman").glob("*.json"), ROOT/".github/workflows/ci.yml", BACKEND/"requirements.txt"]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}

report = {"reviewer":"/root/slice13_system_review", "source_before": manifest(), "commands": []}
commands = []
for number in range(12, 14):
    label = f"slice{number:02}"
    output = OUT / label / "runtime.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    commands.append((label, [str(PYTHON), f"scripts/verify_slice{number:02}.py", "--functional-only", "--output", str(output)]))
commands.extend([
    ("oracle", [str(PYTHON), "-m", "unittest", "apps.assistant_evaluation.tests"]),
    ("evaluation", [str(PYTHON), "scripts/evaluate_slice12.py", "--local-outcomes", "--require-acceptance", "--no-timings", "--output", str(OUT/"evaluation")]),
])
for label, command in commands:
    started=time.monotonic()
    with (OUT/f"journey-{label}.txt").open("w") as stream:
        result=subprocess.run(command, cwd=BACKEND, env=os.environ.copy(), stdout=stream, stderr=subprocess.STDOUT)
    record={"label":label,"command":command,"exit_code":result.returncode,"elapsed_seconds":round(time.monotonic()-started,3)}
    report["commands"].append(record)
    print(json.dumps(record),flush=True)
    (OUT/"journeys.json").write_text(json.dumps(report, indent=2)+"\n")
report["source_after"]=manifest()
report["source_stable"]=report["source_before"]==report["source_after"]
report["passed"]=report["source_stable"] and all(r["exit_code"]==0 for r in report["commands"])
(OUT/"journeys.json").write_text(json.dumps(report, indent=2)+"\n")
print(json.dumps({"passed":report["passed"],"source_stable":report["source_stable"]}),flush=True)
