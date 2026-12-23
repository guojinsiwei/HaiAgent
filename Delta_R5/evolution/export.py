"""Run with the repository fork verifier on surf3. Never export prompt or terminal text."""
import io
from contextlib import redirect_stdout


def project(row):
    def h(obj):
        return digest(json.dumps(obj, sort_keys=True).encode())[:24]
    return dict(tool=row.get('tool'), executed=row.get('executed'), complete=row.get('complete'),
                nativeToolError=bool(row.get('nativeToolError')), jobStage=row.get('jobStage'),
                exitCode=row.get('exitCode'), checkStatus=row.get('checkStatus'),
                changed=bool(row.get('before') != row.get('after')),
                known=all(str(row.get(k)).startswith('sha256:') for k in ('before','after')),
                key=h(row['key']) if row.get('key') else None,
                scope=h([row.get('before'),row.get('after')]),
                result=h([row.get('stdout'), row.get('stderr'), row.get('exitCode')]),
                failure=bool(row.get('failureObserved')))


def compact(x):
    return dict(count=x['actionsSinceReview'], window=x['window'], pending=x['unresolvedAction'],
                rows=[project(r) for r in x['rows']])


def emit():
    encoded=io.StringIO()
    with redirect_stdout(encoded):
        main()
    out=[]
    for item in json.loads(encoded.getvalue()):
        if 'arms' not in item:
            out.append(item)
            continue
        for k,v in item['arms'].items():
            v['prefixes']=[compact(x['input']) for x in v['prefixes']]
            v['input']=compact(v['input'])
            v['outcome'].pop('trial')
        item.pop('root')
        out.append(item)
    print(json.dumps(out,separators=(',',':')))


if __name__=='__main__':
    emit()
