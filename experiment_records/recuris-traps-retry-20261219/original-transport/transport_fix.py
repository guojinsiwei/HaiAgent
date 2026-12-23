"""Share a strict, metered retry rule between the transport and its audit reader."""
from pathlib import Path
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
def guard(s):
    old="const protocol = new Set(['gpt_response_id_changed','invalid_gpt_tool_arguments']);"
    if s.count(old)!=1:raise ValueError('transport drift')
    return s.replace(old,old+"\nprotocol.add('gpt_corrupt_stream_metered');")
def stage():
    assert ROOT.name=='delta-r52-train-20261215-r3' and not (ROOT/'campaign.json').exists()
    path=ROOT/'delta2_evo/infra/responses.mjs'
    assert sha256(path.read_bytes()).hexdigest()=='534f938a0d0ea0aba1f60af3361a3701d3a1d0e3f4a8ba9663d248659dddfe05'
    dst=path.with_name('r3-receipts.mjs')
    assert path.resolve()==path and not dst.is_symlink()
    dst.write_text(guard(path.read_text()))
    for file,before,after in [
        ('adapter.py',"    field = 'tool_issue:result?.toolIssue??undefined,'","    from transport_fix import guard\n    responses=guard(responses)\n    field = 'tool_issue:result?.toolIssue??undefined,'"),
        ('pair-check.mjs',"from './delta2_evo/infra/responses.mjs'","from './delta2_evo/infra/r3-receipts.mjs'")]:
        p=ROOT/file
        assert p.resolve()==p
        s=p.read_text()
        if after in s:continue
        assert s.count(before)==1
        t=p.with_suffix('.staging')
        t.write_text(s.replace(before,after));t.replace(p)
if __name__=='__main__':stage()
