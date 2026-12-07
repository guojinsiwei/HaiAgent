"""Print the current GPT evaluation matrix. Historical scheduling shards are kept read-only."""
import hashlib
import json
from pathlib import Path
from uuid import UUID

ROOT=Path(__file__).resolve().parent
PROJECTS=ROOT.parent
METHODS=('vlaa-gui','agent-s3','aflow','adas','zh-b')
VERIFIED_MANIFEST_SHA256='052ced5e4360479e50732776b6648a4b394d8c06386e49764b175e90206db7e9'

def current_matrix():
    verified_path=ROOT/'gpt-osworld-verified-20261115/osworld-verified-test.json'
    if hashlib.sha256(verified_path.read_bytes()).hexdigest()!=VERIFIED_MANIFEST_SHA256:
        raise ValueError('OSWorld-Verified source manifest differs from WZ7')
    manifest=json.loads(verified_path.read_bytes())
    if manifest['benchmark']!='osworld_verified' or manifest['split']!='test' or set(manifest['methods'])!=set(METHODS):
        raise ValueError('Expected the frozen WZ7 OSWorld-Verified heldout manifest')
    heldout=[str(UUID(r['uuid'])) for r in manifest['heldout']]
    if len(heldout)!=276 or len(set(heldout))!=276:
        raise ValueError('Expected 276 unique OSWorld-Verified heldout UUIDs')
    web_path=PROJECTS/'webgames53-20261114/base53.json'
    vab_path=PROJECTS/'vab-webarena-lite-config-20261112/test-manifest.json'
    if not web_path.is_file():
        web_path=verified_path.parent/'matrix-inputs/base53.json'
    if not vab_path.is_file():
        vab_path=verified_path.parent/'matrix-inputs/test-manifest.json'
    web=[r['id'] for r in json.loads(web_path.read_bytes())]
    vab=[str(r['task_id']).zfill(3) for r in json.loads(vab_path.read_bytes())]
    tests={'webgames':web,'vab':vab,'osworld_verified':heldout}
    if any(len(v)!=len(set(v)) for v in tests.values()):
        raise ValueError('Duplicate heldout identifiers')
    return {'state':'reference_only','model':'gpt-6.1-sol','fields':['model_family','benchmark','method','test_id'],
            'source_sha256':{b:hashlib.sha256(p.read_bytes()).hexdigest() for b,p in
                             [('webgames',web_path),('vab',vab_path),('osworld_verified',verified_path)]},
            'tasks':[['gpt',bench,method,task] for bench,ids in tests.items()
                     for method in METHODS for task in ids]}

if __name__=='__main__':
    print(json.dumps(current_matrix(),ensure_ascii=False,indent=1))

