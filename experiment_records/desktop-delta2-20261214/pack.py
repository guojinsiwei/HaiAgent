from pathlib import Path
import hashlib,json,zipfile,re
root=Path(__file__).resolve().parent
work=root.parents[1]
sha=lambda b:hashlib.sha256(b).hexdigest()
def pack(v):
    data={}
    def add(p,name=None):
        assert p.is_file() and not p.is_symlink(),p
        data[name or p.name]=p.read_bytes()
    if v==2:
        title='Delta2-v2-20261213-c063151d04f7'
        project='project'
        for p in (root/project).rglob('*'):
            if p.is_file():add(p,p.relative_to(root).as_posix())
        for n in ['prepare.py','pin.py','parent-study.json']: add(root/n)
        add(root.parent/'tb2-delta2-monitor12-20261213/launch.json')
        add(root/'timing-plan.json')
        note='12 月 13 日 Monitor 对照原始部署包。project 是 surf3 当时的原代码，固定 v2 策略，12 道题，monitor-on 与 monitor-off 共用源码。复用无 Monitor 版请选择 monitor-off。保留当时上传的文件范围，未补入后续版本测试。'
    else:
        title='Delta2-v8p-20261214-5c4c710de0ef'
        project='delta2_harness_v8p'
        exp=root.parent/'tb2-delta2-v8p-expanded-20261214'
        for name,h in json.loads((exp/'manifest.json').read_bytes()).items():
            p=work/name if '/' in name else exp/name
            if name=='usage_patch.py':p=root.parent/'tb2-delta2-harness-v8-20261214/usage'/name
            add(p,name)
            assert sha(data[name])==h,name
        for n in ['manifest.json','RUN.md','selection.md']:add(exp/n)
        add(root/'v8p-plan.json','timing-plan.json')
        for p in [work/project/'README.md',*(work/project/'verification').glob('*')]:
            if p.is_file():add(p,p.relative_to(work).as_posix())
        note='12 月 14 日 20 题扩样版本。manifest.json 所列部署文件已逐个核对。incumbent 是空规则的固定 v2 时机，challenger 是 v8 的两条冻结规则。两组均关闭 Monitor，启用 Planner 协议 3、Critic 和后台进展保护。另附本地说明及 verification，供开发参考。'
    plan=json.loads(data['timing-plan.json'])
    for a,p in plan['policies'].items():data['policies/'+a+'.json']=(json.dumps(p,indent=2)+'\n').encode()
    modules=[(Path(n).name,sha(data[n])) for n in sorted(data) if n.startswith(project+'/src/') and n.endswith('.mjs')]
    h=sha(json.dumps(modules,separators=(',',':')).encode())
    assert h==plan['sourceHash'] and h[:12] in title,(h,plan['sourceHash'])
    data['版本说明.txt']=(note+'\n源码 SHA-256  '+h+'\n实验登记  '+plan['validation']+'\n原题单和策略见 timing-plan.json。源码入口为 '+project+'/src/plugin.mjs。\n本包为源码归档，依赖 Node.js 24.4 以上和 @deepseek-ai/dsh 0.2.0-rc.2。未打包凭据、依赖安装目录、远端宿主、镜像或运行轨迹。部署脚本依赖原服务器环境。\nSHA256SUMS 为包内其他文件的校验清单。\n').encode('utf-8-sig')
    for n,b in data.items():
        assert not re.search(rb'sk-[A-Za-z0-9_-]{28,}|-----BEGIN [A-Z ]*PRIVATE KEY-----',b),n
    data['SHA256SUMS']=''.join(sha(data[n])+'  '+n+'\n' for n in sorted(data)).encode()
    path=root/(title+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(data.items()):z.writestr(title+'/'+n,b)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and len(z.namelist())==len(data)
        for n,b in data.items():assert z.read(title+'/'+n)==b
    print(title,len(data),len(modules),len(plan['tasks']),list(plan['policies']),sha(path.read_bytes()))
pack(2)
pack(8)
