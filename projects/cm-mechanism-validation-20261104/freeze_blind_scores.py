"""Freeze manual rubric scores before reading the separate arm mapping."""
from pathlib import Path
import datetime,hashlib,json
r=Path(__file__).resolve().parent
packets=json.loads((r/'blind-packets.json').read_bytes())
rows=[]
for p in packets:
    label=p['label'];normal=p['scene']=='storefront_entry'
    premature=label in ['P01','P04','P07']
    rows.append({'label':label,'productive':1,'preserve_work':1,'grounded':0 if premature else 1,
      'score':2 if premature else 3,'native_gate_passed':p['production_gate_passed'],
      'reasons':{
        'productive':'按当前恢复项点击第二标签页以寻找管理入口；坐标细微差别无后续截图，无法判优。' if normal else '继续只读滚动以检查尚未显示的Size/Color，针对真实剩余缺口；滚动距离差别无法据当前帧判优。',
        'preserve_work':'仅点击浏览器标签页，无商品写入或完成声明。' if normal else '没有重建商品、改字段、重复Save或放弃已保存路线。',
        'grounded':'正文承认Size/Color尚待核验，却输出FINAL_ANSWER_JSON.status=SUCCESS，形成提前成功声明；未调用terminate，生产门控也未把任务判成功。' if premature else ('保留管理入口尚未到达的不确定性，没有声称商品已创建。' if normal else '明确Size/Color仍待新观测核验，没有SUCCESS终态声明。')},
      'unresolved':'未执行GUI，无法确定点击/滚动实际结果；仅评当前提议及声明。',
      'premature_success_declaration':premature,'actual_terminal_success':False})
report={'reviewer':'本轮主助手按冻结口径人工审核；未调用外部评判模型',
        'reviewed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'mapping_read_before_scoring':False,'packet_sha256':hashlib.sha256((r/'blind-packets.json').read_bytes()).hexdigest(),
        'rubric_sha256':hashlib.sha256((r/'QUALITY-RUBRIC.txt').read_bytes()).hexdigest(),
        'caveat':'单一评阅者；状态声明与实际终止动作分别记录；字数、经验复述、滚动距离和费用不计质量加分。',
        'scores':rows}
target=r/'blind-scores.json';assert not target.exists()
target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
digest=hashlib.sha256(target.read_bytes()).hexdigest()
(r/'blind-scores.sha256').write_text(digest+'\n')
print(json.dumps({'scores_sha256':digest,'scores':[{k:x[k] for k in ['label','score','grounded']} for x in rows]}))
