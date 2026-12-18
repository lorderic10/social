"""Auftragsliste für 'Der geklaute Ring'. Aus dem Repo mit der Social-Umgebung ausführen."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import time

root = Path(__file__).resolve().parent
scenes = json.loads((root / "szenen.json").read_text())
dest = root / "szenen"
dest.mkdir(exist_ok=True)
def social(*args):
    result = subprocess.run([sys.executable, "-m", "social", "content", *args], text=True, stdout=subprocess.PIPE)
    result.check_returncode()
    return json.loads(result.stdout)

def render_args(s):
    args = ["generate", "video", s["prompt"], "--provider", "vidu", "--audio", "--off-peak", "--duration", "6", "--resolution", "540p"]
    for ref in s["refs"]:
        file = root / (ref + ".png")
        args += ["--reference-image", str(file)]
    return args

def save(job, result):
    state = {k:result[k] for k in ("id","remote_id","provider_status","status","credits","error") if k in result}
    temp = job.with_suffix(".tmp")
    if result.get("status") == "ready":
        shutil.copyfile(result["path"],job.with_suffix(".mp4"))
    temp.write_text(json.dumps(state,indent=2))
    temp.replace(job)
    print(job.stem, state, flush=True)

def step(start):
    pending = 0
    for s in scenes:
        job = dest / f"{s['number']:02}.json"
        if job.exists():
            state = json.loads(job.read_text())
            if state['status']=='generating':
                state=social('poll',state["id"])
                save(job,state)
                pending+=int(state.get('status')=='generating')
            if state['status'] not in ('ready','generating'):
                print('Auftrag prüfen',job.name,state.get('status'))
        elif start and pending<5:
            with job.open('x') as out:
                json.dump({"status":"submitting"},out)
            result=social(*render_args(s))
            save(job,result)
            pending+=1
        else: pending+=1
    return pending

if __name__=="__main__":
    mode=sys.argv[1] if len(sys.argv)>1 else 'check'
    if mode=='check':
        for s in scenes:
            v=social(*render_args(s),'--dry-run')['video_options']
            print(s['number'],v['reference_count'],v['estimated_credits'])
    elif mode=='start':
        for _ in range(24):
            if not step(True): break
            time.sleep(20)
    elif mode=='poll':
        step(False)
