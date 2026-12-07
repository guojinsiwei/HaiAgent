"""Export experiment records without model calls or a Codex automation."""
import csv,json,pathlib,time,sqlite3
D=pathlib.Path(__file__).resolve().parent
LABEL={'suz':'SUZ','vlaa_gui':'VLAA-GUI on OpenCUA','asm':'ASM reproduction on OpenCUA','agent_s1_fixed':'Agent S fixed-memory on OpenCUA'}
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def export(suffix='latest'):
 status=read(D/'status.json');state=read(D/'queue-state.json');jobs=read(D/'jobs.json')
 if not status or not jobs:return
 costs={};campaign_totals={}
 for method_group,root in [('suz',D.parent/'suz-semantic-3bench-20261027'),('baselines',D.parent/'gui-methods-3x80-20261026')]:
  try:
   db=sqlite3.connect('file:'+str(root/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=10)
   for bucket,count,charge,reserved in db.execute("select bucket,count(*),coalesce(sum(charge),0),sum(case when status='reserved' then 1 else 0 end) from calls group by bucket"):costs[(method_group,bucket)]=(count,charge,reserved)
   campaign_totals[method_group]=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0];db.close()
  except sqlite3.Error:campaign_totals[method_group]=None
 rows=[]
 for i,j in enumerate(jobs):
  result=state.get('done',{}).get(str(i),{});running=any(a['job']==i for a in status.get('active',[]))
  root=D.parent/'suz-semantic-3bench-20261027' if j['method']=='suz' else D.parent/'gui-methods-3x80-20261026/opencua-r1'
  E=root/'environments'/j['benchmark']
  if j['method']!='suz':E=E/j['method']
  output=E/('runs/androidworld' if j['benchmark']=='androidworld' else 'runs')/j['method']/j['task'];warning=read(output/'outcome-classification.json').get('method_protocol_warning',result.get('method_protocol_warning',''))
  group='suz' if j['method']=='suz' else 'baselines';bucket=j['benchmark']+'/'+j['method']+'/'+j['task'];count,charge,reserved=costs.get((group,bucket),(0,0,0))
  rows.append(dict(method=LABEL[j['method']],benchmark=j['benchmark'],task_id=j['task'],status=result.get('status','running' if running else 'pending'),official_score=result.get('value') if result.get('status')=='completed' else '',engineering_error=result.get('value') if result.get('status')=='engineering_failure' else '',method_protocol_warning=warning,all_role_requests_including_retries=count,cumulative_accounted_cny=round(charge,7),unsettled_requests=reserved,source_job=j['source_job']))
 with (D/('tasks-'+suffix+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 now=time.strftime('%Y-%m-%d %H:%M:%S',time.gmtime(status['time']+28800));lines=['Matched light-dependency 50-task cohorts','Checked at '+now+' Asia/Shanghai','All four methods use OpenCUA execution and GLM-5.3-Flash.','Engineering failures and pending runs are separate from normal unsuccessful results.','']
 for method,groups in status['counts'].items():
  lines.append(LABEL[method])
  for b,c in groups.items():lines.append('  '+b+': completed '+str(c['completed'])+'/50, passed '+str(c['passed'])+', engineering '+str(c['engineering'])+', running '+str(c['running'])+', pending '+str(c['pending']))
 lines.extend(['','Cumulative campaign accounting, including auxiliary calls, retries and retained unknown reservations: '+json.dumps(campaign_totals),'Site holds: '+json.dumps(status.get('site_holds',{}))])
 (D/('report-'+suffix+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
 (D/('report-'+suffix+'.json')).write_text(json.dumps(status,ensure_ascii=False,indent=2))
deadline=read(D/'experiment.json')['report_deadline_epoch'];written=False
while True:
 export()
 if time.time()>=deadline and not written:export('1900');written=True
 if read(D/'status.json').get('finished')==600:export('final');break
 if (D/'STOP_REPORT').exists():break
 time.sleep(60)
