"""Package the algorithm overlay only. Does not connect to or mutate any server."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT.parent/'SUZ-hld-critic-20261028'
FILES=tuple(str(p.relative_to(ROOT)) for folder in ['src','python','config','integrations']
    for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None

def main():
    manifest={
        'version':'SUZ-hld-critic-gui-sync-20261028','source_base':str(BASE),'source_upgrade':str(ROOT),
        'deployment_performed':False,'live_model_calls':0,'gpu_used':False,
        'required_config':{'active_verification':True,'route_feedback':True,'hld_critic':True,
            'adaptive_recovery':True,'semantic_completion_audit':True,'gui_sync.enabled':True},
        'baseline_policy':'No baseline rerun. Preserve historical scores and configuration fingerprints.',
        'runtime_requirement':'CPU OCR preflight must pass in each execution runtime. Select config/ocr-host.json or config/ocr-web.json.',
        'retain_target_files':['production budget and limits policy','API credentials','all run results','live deployment directories'],
        'apply_rule':'Compare each target file to base_sha256; stop and merge on any mismatch. Use a fresh run directory. Never overwrite a running experiment.',
        'files':[{'path':name,'base_sha256':sha(BASE/name),'upgrade_sha256':sha(ROOT/name)} for name in FILES],
        'frozen_source_locks':{name:sha(ROOT/name) for name in ('hld-source-lock.json','upstream-lock.json')},
    }
    target=ROOT/'dist';target.mkdir(exist_ok=True)
    data=json.dumps(manifest,ensure_ascii=False,indent=2)
    (ROOT/'UPGRADE_PROVENANCE.json').write_text(data,encoding='utf-8')
    with zipfile.ZipFile(target/'suz-gui-sync-candidate.zip','w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('UPGRADE_PROVENANCE.json',data)
        for name in FILES:archive.write(ROOT/name,name)
        if (ROOT/'IMPLEMENTATION.txt').exists():archive.write(ROOT/'IMPLEMENTATION.txt','IMPLEMENTATION.txt')
    print(json.dumps({'files':len(FILES),'archive':str(target/'suz-gui-sync-candidate.zip'),
        'deployment_performed':False},ensure_ascii=False))

if __name__=='__main__':main()
