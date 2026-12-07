"""Compare literal-action compatibility on audited replies; never execute actions."""
import argparse
from collections import Counter
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys
import warnings

from PIL import Image
from sage3.actions import parse_sequence


def replay(corpora,before_path,destination):
    spec=importlib.util.spec_from_file_location('sage_audit_before_actions',before_path)
    before=importlib.util.module_from_spec(spec);sys.modules[spec.name]=before;spec.loader.exec_module(before)
    stream=BytesIO();Image.new('RGB',(1920,1080),'white').save(stream,format='PNG');png=stream.getvalue()
    corpus={}
    for path in corpora:
        for row in json.loads(path.read_text(encoding='utf-8')):
            key=sha256(row['text'].encode()).hexdigest()
            if key not in corpus:corpus[key]=row
    records=[];errors={'before':Counter(),'after':Counter()};fixed=[];rejected=[]
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',SyntaxWarning)
        for key,row in corpus.items():
            record=dict(sha256=key,sources=row['sources'],kind=row['kind'])
            for label,parser in (('before',before.parse_sequence),('after',parse_sequence)):
                try:record[label]=dict(accepted=True,actions=[dict(kind=a.kind,args=a.args) for a in parser(row['text'],png)])
                except Exception as exc:
                    record[label]=dict(accepted=False,error=str(exc));errors[label][str(exc)]+=1
            if not record['before']['accepted'] and record['after']['accepted']:fixed.append(dict(row,expected=record['after']['actions']))
            if record['before']['accepted'] and not record['after']['accepted']:rejected.append(dict(row,reason=record['after']['error']))
            records.append(record)
    summary=dict(unique_corpus=len(records),before_accepted=sum(r['before']['accepted'] for r in records),
        after_accepted=sum(r['after']['accepted'] for r in records),newly_supported=len(fixed),
        newly_rejected=len(rejected),errors={k:dict(v) for k,v in errors.items()},
        before_source_sha256=sha256(Path(before_path).read_bytes()).hexdigest(),
        after_source_sha256=sha256((Path(__file__).parents[1]/'src/sage3/actions.py').read_bytes()).hexdigest(),
        model_calls=0,gui_actions=0,scope='Syntactic compatibility on original replies and literal commands. Synthetic 1920x1080 image validates bounds only; not task solving.')
    destination.mkdir(parents=True,exist_ok=True)
    for name,value in [('protocol-replay.json',dict(summary=summary,records=records)),
                       ('new-supported-cases.json',fixed),('newly-rejected-cases.json',rejected)]:
        (destination/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--corpus',type=Path,nargs='+',required=True)
    parser.add_argument('--before',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();replay(args.corpus,args.before,args.out)
