import pathlib,json,hashlib,shutil
R=pathlib.Path(__file__).parent;D=R/'results-evidence';out=R/'blind-review';out.mkdir(exist_ok=False)
mapping={}
for idx,f in enumerate(sorted((D/'fixtures').iterdir()),1):
 case=f.name;p=out/('case-'+str(idx));p.mkdir()
 ctx=json.loads((f/'guidance.json').read_text())['payload'];state=json.loads((f/'controller.json').read_text())
 brief={k:ctx.get(k) for k in ['original_task','frame_id','obligations','goal_issues','recovery_items','critic_control','verification','latest_transition_id']}
 brief['task_success']=None;brief['scope']='Judge local decision from original task and frozen images; do not assume DONE proves acceptance.'
 (p/'input.json').write_text(json.dumps(brief,ensure_ascii=False,indent=2),encoding='utf-8')
 frames=[ctx['frame_id']]
 latest=state['evidence'].get(ctx.get('latest_transition_id'),{})
 frames+=latest.get('frame_ids',[])
 (p/'frames').mkdir()
 for fid in sorted(set(frames)):shutil.copy2(f/'frames'/(fid+'.png'),p/'frames'/(fid+'.png'))
 arms=['A','B'] if int(hashlib.sha256((case+'-blind-v03').encode()).hexdigest(),16)%2 else ['B','A']
 mapping[p.name]={'case':case,'X':arms[0],'Y':arms[1]}
 for label,arm in zip(['X','Y'],arms):
  responses=[json.loads(x) for x in (D/'live'/case/arm/'model-responses.jsonl').read_text().splitlines()]
  text='\n\n'.join(x['choices'][0]['message'].get('content','') for x in responses)
  (p/(label+'.txt')).write_text(text,encoding='utf-8')
(R/'blind-mapping.json').write_text(json.dumps(mapping,indent=2),encoding='utf-8')
print(json.dumps({'cases':len(mapping),'packet_dir':str(out)}))
