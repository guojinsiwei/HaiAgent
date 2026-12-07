"""Compare archived production adapters and candidate on identical frozen text."""
import collections,importlib,hashlib,json,pathlib,sys,tempfile
HERE=pathlib.Path(__file__).resolve().parent
JZ=HERE.parent/'JZ'
sys.path.insert(0,str(JZ))
from additive.protocol import normalize_typed_action,normalize_plan
from additive.actions import normalize_action
from python.gui_normalize import normalize_code


def main():
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        p=pathlib.Path(tmp)/'audit_before';p.mkdir();(p/'__init__.py').write_text('')
        hashes={}
        for name in ('protocol_normalization','gui_normalize','actions'):
            raw=(HERE/('before_'+name+'.py')).read_bytes()
            hashes[name]=hashlib.sha256(raw).hexdigest();(p/(name+'.py')).write_bytes(raw)
        (p/'protocol.py').write_text('from .protocol_normalization import normalize_gui_aliases\n')
        sys.path.insert(0,tmp)
        before=importlib.import_module('audit_before.protocol_normalization')
        oldaction=importlib.import_module('audit_before.actions')
        oldnative=importlib.import_module('audit_before.gui_normalize')
        counts=collections.Counter();results=[]
        def check(case,old):
            try:
                if case['kind']=='typed_action':
                    a=(before.normalize_typed_action if old else normalize_typed_action)(case['raw'])['action']
                    if a.get('type') not in ('gui','wait','done','fail'):
                        raise ValueError('invalid action type')
                    result=(oldaction.normalize_action if old else normalize_action)(a['code']) if a['type']=='gui' else a['type']
                elif case['kind']=='native_code':result=(oldnative.normalize_code if old else normalize_code)(case['raw'])
                else:return None
                return {'accepted':True,'normalized':result}
            except Exception as e:return {'accepted':False,'error':type(e).__name__+': '+str(e)}
        for line in (HERE/'cases.jsonl').read_text(encoding='utf-8').splitlines():
            case=json.loads(line);a,b=check(case,True),check(case,False)
            if a is None:continue
            kind=case['kind'];counts[kind+'_cases']+=1
            counts[kind+'_before_accepted']+=a['accepted'];counts[kind+'_after_accepted']+=b['accepted']
            if a['accepted'] and not b['accepted']:counts[kind+'_acceptance_regressions']+=1
            if not a['accepted'] and b['accepted']:counts[kind+'_newly_accepted']+=1
            results.append({'id':case['id'],'kind':kind,'source':case['source'],'before':a,'after':b})
        report={'counts':counts,'baseline_sha256':hashes,
                'scope':'distinct typed actions and native code snippets; snippet rejection is not an episode failure label; no future observations or GUI replay',
                'api_calls':0,'gui_actions':0}
        (HERE/'replay-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        (HERE/'replay-summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report))
        assert not any(v for k,v in counts.items() if k.endswith('acceptance_regressions'))


if __name__=='__main__':main()
