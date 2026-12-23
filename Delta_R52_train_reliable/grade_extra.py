"""Restrict compatibility changes to frozen, reproduced failures in grader containers."""
import json, hashlib,re
from pathlib import Path
from delta2_evo.datasets import grading as base
from grade_fix import OPTS
CASES={
'facebookresearch__hydra-2332':('942e56ee35b237f7b31f774b875dfbc6342ec4445facae7de74d7c44af1b2c72','83e7cbe7d730758b3b11f8952976e2fb144ba723c1cae1103052287ff9ad49b5',1110),
'facebookresearch__hydra-1601':('dec851f68ce6374e51c257c5a8db83c28c4013eae26de3b94904cb5835262cae','8d1d22b1e556765666c12ba62b8f6aee07588f7d529da53d18da7280bde9bf05',498),
'facebookresearch__hydra-921':('9ea9f8c58565d9830c0690faee42d782d9d702faf91b825aa6245d26933e8f93','f5ab3b3738a7c86fe157a91fd94f8a7a23778e91e1e7c6c57dd75c564cb2790f',402),
'facebookresearch__hydra-1616':('33d6b0b4015eeb30b7e98385de7a45b8005cc7065ff6b115c034071a728f02f4','3a35e4f0436e533c4a1bb385424e4ce212de62d964a06bd761b1074fa71f105b',122),
'python__mypy-13489':('5612b56b11f5733faad016a40ffec73eede76f6f89e6ca0480f2d267b351816b','3f588a6e2f91e3a0d518f202430925117dc52879f8fd4dc0a9a2068b49d41e4e',1)}
def install():
    original=base.grade
    if getattr(original,'extra',False):return
    def grade(grading,spec,pred,client,root,**kwargs):
        task=spec.instance_id
        extra = task.startswith('facebookresearch__hydra-') and task not in CASES and task!='facebookresearch__hydra-1265'
        if (not extra and task not in CASES) or kwargs.get('diagnostic') or kwargs.get('disable_snail'):
            return original(grading,spec,pred,client,root,**kwargs)
        if extra:
            ready=json.loads(Path(__file__).with_name('gym_ready.json').read_bytes())
            row,=[r for r in ready if r['id']=='swegym:'+task]
            image=row['image_id'].removeprefix('sha256:')
            script=hashlib.sha256(spec.eval_script.encode()).hexdigest()
            count=None
        else:
            image,script,count=CASES[task]
        hydra=task.startswith('facebookresearch')
        class Client(base.GraderClient):
            def create(self,**kw):
                if self.created or self.client.images.get(kw['image']).id!='sha256:'+image:
                    raise RuntimeError('grader image changed')
                env=dict(kw.get('environment') or {})
                if hydra:env['PYTEST_ADDOPTS']=(env.get('PYTEST_ADDOPTS','')+' '+OPTS).strip()
                else:
                    mod=Path(__file__).resolve().with_name('trace_compat.py')
                    kw['volumes']={**(kw.get('volumes') or {}),str(mod):dict(bind='/opt/tracefix/trace_compat.py',mode='ro')}
                    env.update(PYTEST_PLUGINS='trace_compat',PYTHONPATH='/opt/tracefix')
                return super().create(**dict(kw,environment=env))
        scoped=Client(client)
        path=Path(root)/'grader.json'
        if path.exists():raise ValueError('duplicate grading attempt')
        proof=dict(verified=False,task=task,script=script,image=image,fix='disable_pytest_snail' if hydra else 'legacy_traceback_display')
        try:
            result=original(grading,spec,pred,scoped,root,**kwargs)
            meta=json.loads(path.read_bytes())
            folder=Path(grading.RUN_EVALUATION_LOG_DIR)/meta['run']/pred['model_name_or_path']/task
            if not meta['verified'] or meta['diagnostic'] or not scoped.created or scoped.created!=meta['container'] or hashlib.sha256((folder/'eval.sh').read_bytes()).hexdigest()!=script:
                raise RuntimeError('unexpected grading protocol')
            text=(folder/'test_output.txt').read_text(errors='replace')
            ids=re.findall(r'(?m)^(?:PASSED|FAILED) (\S+::\S+)',text)
            required=set(spec.FAIL_TO_PASS)|set(spec.PASS_TO_PASS)
            proof.update(executed=len(ids),required=len(required),missing=len(required-set(ids)))
            if extra:
                collected=re.findall(r'(?m)^collected (\d+) items?\b',text)
                if len(collected)!=1 or not required:raise RuntimeError('unverified Hydra collection')
                skipped=sum(int(n) for n in re.findall(r'(?m)^SKIPPED \[(\d+)\]',text))
                count=int(collected[0])-skipped
                proof.update(collected=int(collected[0]),skipped=skipped)
            if len(ids)!=count or not required.issubset(ids) or re.search(r'(?m)^plugins:.*\bsnail-[0-9]|pytest_snail/plugin\.py|^INTERNALERROR>',text):
                raise RuntimeError('unverified test coverage '+str(proof))
            proof['verified']=True
            return result
        finally:
            if path.is_file():
                meta=json.loads(path.read_bytes())
                if meta.get('verified') and not proof['verified']:meta.update(verified=False,issues=['grading_coverage'])
                meta.update(repair=proof,disable_snail=hydra)
                path.write_text(json.dumps(meta))
    grade.extra=True
    base.grade=grade
