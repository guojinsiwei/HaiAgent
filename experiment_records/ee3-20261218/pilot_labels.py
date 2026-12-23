from prepare import *
labels={
'T01-25953c':(23,'21区分轮廓后23试换棋子'),
'T02-9026a0':(17,'16查到缺依赖后17安装'),
'T07-8af99a':(0,'重启未定位原因'),
'T07-bc915b':(11,'10网卡阶段变成DHCP提示，11据提示继续操作'),
'T09-b549ec':(17,'16检查权限，17修改并复测'),
'T11-6a6005':(13,'12读冲突后13改写'),
'T11-262dcf':(7,'5至6核查两分支及样例，7写入'),
'T13-dd739d':(8,'7查到建库时间后8切换历史查询路径'),
'T21-87f603':(20,'17起核对规则，20修正生成器'),
'T25-5bdd97':(89,'87至88核对点对处理后89修改解释器'),
'T28-12e38d':(33,'28发现空模型，33用缩小的训练集重新产出模型'),
'T28-dbd58f':(26,'22至24排除更差设置，26以保留的较优模型做新组合')
}
if __name__=='__main__':
    rows=[]
    for x in csv.DictReader((OLD/'refined/pilot.csv').open(encoding='utf-8-sig')):
        k=x['id'];b=int(x['setback']);r=int(x['recovered'])
        p,note=labels.get(k,(r,'以复测结果认定推进' if b else '原始前缀复核没有合格受阻'))
        assert int(bool(p))==int(bool(int(x['progress'])))
        rows.append('\t'.join(map(str,[k,b,p,r,(note+'。'+x['block_reason']+x['response_reason']).strip()])))
    (ROOT/'pilot.labels.tsv').write_text('\n'.join(rows)+'\n',encoding='utf8')
