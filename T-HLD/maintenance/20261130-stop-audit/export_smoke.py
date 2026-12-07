from pathlib import Path
import contextlib,io,importlib.util,json,tempfile
path=Path(__file__).resolve().parents[2]/'scripts/export_history.py'
spec=importlib.util.spec_from_file_location('exporter',path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
with tempfile.TemporaryDirectory() as temporary:
    root=Path(temporary);(root/'requests.jsonl').touch();(root/'evidence').mkdir()
    folder=root/'sessions/--app--/sample';folder.mkdir(parents=True)
    identity='0123456789abcdef';text='Untruncated code and exception details.'
    (root/'evidence'/f'{identity}.json').write_text(json.dumps({'text':text}))
    for view in [f'@{identity} exit=1 error\nexcerpt',json.dumps({'id':identity,'exitCode':1,'isError':True})]:
        events=[{'id':'sample'},
            {'type':'tool/call','data':{'callId':'call','name':'bash','arguments':{'command':'python eval.py'}}},
            {'type':'tool/result','data':{'message':{'toolCallId':'call','content':[{'type':'text','text':view}]}}}]
        (folder/'session.v4.jsonl').write_text('\n'.join(json.dumps(x) for x in events))
        output=io.StringIO()
        with contextlib.redirect_stdout(output):exec(mod.REMOTE,{'ROOTS':[str(root)]})
        rows=json.loads(output.getvalue());step=rows['trajectories'][0]['steps'][0]
        assert step['text']==text and step['exitCode']==1 and step['isError']
print('2 legacy/compact export tests passed; no network or model calls')
