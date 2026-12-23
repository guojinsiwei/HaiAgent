from inspect_blind import *
src=Path(__file__).parent
rows=[]
for x in (src/"blind-index.tsv").read_text("utf-8-sig").splitlines():
 i,b,p,r,reason=x.split("\t")
 i,b,p,r=map(int,(i,b,p,r));k=order[i]
 steps=records[k]["steps"]
 assert 0<=b<=len(steps) and (not p or b<p<=b+12) and (not r or p and p<=r<=b+12),x
 if p and steps[b-1]["turn"] is not None:assert steps[b-1]["turn"]<steps[p-1]["turn"],x
 rows.append("\t".join(map(str,(k,b,p,r,reason))))
(src.parent/"swe.labels.tsv").write_text("\n".join(rows)+"\n","utf-8")
diagnostics = """5 1 10发现直接读取values，11确认赋值分支必经转换，排除只在展示时展开
13 1 22相同对象reduce保留K但quantile清空，排除初始属性为空
27 1 16单独分离变量后仍有不同标量坐标，排除数据值重复导致冲突
31 0 17核对签名重复3的结论，未区分属性在比较时丢失还是合并时丢失
33 1 12旧版走索引，15至20新版走数值转换并比较偏移，实现层面排除两者使用相同输入
43 1 21至22证实坐标合并也传入相同属性策略，排除该策略只应用于变量本身
44 1 28确认坐标合并继续传递属性策略，排除仅数据变量使用该策略
58 0 46至47重查5、11已出现的遍历与过滤分支，未定位哪一级输入绕过忽略
68 1 33复现无mode，36至38确认代理直接取底层属性，排除仅模式字符处理错误
83 1 13显示设置跳过标记早于runxfail判断，14核对报告分支，排除标记根本没设置
84 0 25至36重复17已展示的标记写入与读取，未进一步区分触发顺序与缓存问题
98 0 19至22重复3已有的展平判重逻辑，没有核实组合和非法重复的界限
103 1 16与23追踪确认反乘方法存在但调用次数为零，排除进入反乘后计算错误
105 1 16成员检查为真而交集与原集合结构不等，排除缺失元组
106 1 19补集为空但处理器返回None，排除集合确实缺少元素
108 0 17至28重复2、8、10已有的子集分派与交集判断，未验证实际命中分支"""
d={int(s.split()[0]):s.split(" ",2)[1:] for s in diagnostics.splitlines()}
assert set(d)=={i for i,line in enumerate(rows) if int(line.split("\t")[1])>0 and not int(line.split("\t")[2])}
(src.parent/"swe.diag.tsv").write_text("\n".join("\t".join([order[i],*v]) for i,v in d.items())+"\n","utf-8")
print(len(rows),len(d))
