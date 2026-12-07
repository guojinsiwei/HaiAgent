"""Finite zero-model diagnostics in the retained failed preflight container."""
import json,pathlib,subprocess,time,shutil
R=pathlib.Path(__file__).resolve().parent
out=R/'environments/androidworld/preflight/androidworld/suz/androidworld-SimpleSmsReplyMostRecent'
name='suz-semantic-android-6d5015145f7746'
history=R/'deployment-history'/('sms-diagnostic-'+str(time.time_ns()))
history.mkdir()
shutil.copytree(out,history/'prior-output')
info=json.loads(subprocess.check_output(['docker','inspect',name],timeout=30))[0]
assert info['State']['Status']=='exited'
assert '--preflight' in info['Config']['Cmd']
assert not info['HostConfig'].get('DeviceRequests')
assert not any(m['Destination']=='/secret/api-key' for m in info['Mounts'])
(history/'container-before.json').write_text(json.dumps(info))
if (out/'runtime').exists():(out/'runtime').rename(history/'runtime-original')
subprocess.run(['docker','start',name],check=True,timeout=90,capture_output=True)
commands=[['getprop','gsm.sim.state'],['getprop','gsm.network.type'],
 ['settings','get','global','airplane_mode_on'],['settings','get','secure','sms_default_application'],
 ['cmd','role','get-role-holders','android.app.role.SMS'],
 ['content','query','--uri','content://sms/inbox'],
 ['dumpsys','telephony.registry']]
deadline=time.monotonic()+600
while time.monotonic()<deadline:
 try:
  state=json.loads(subprocess.check_output(['docker','inspect',name],timeout=25))[0]['State']
  if not state['Running']:break
  for i,args in enumerate(commands):
   p=subprocess.run(['docker','exec',name,'adb','-s','emulator-5554','shell',*args],capture_output=True,text=True,timeout=25)
   (history/('diagnostic-'+str(i)+'.txt')).write_text(p.stdout[-20000:]+'\n'+p.stderr[-1000:])
  p=subprocess.run(['docker','exec',name,'adb','-s','emulator-5554','logcat','-d','-t','1200'],capture_output=True,text=True,timeout=25)
  lines=[x for x in p.stdout.splitlines() if any(w in x.lower() for w in ['sms','radio','rilj','telephony'])]
  (history/'radio-log.txt').write_text('\n'.join(lines)[-40000:])
 except Exception as e:(history/'diagnostic-error.txt').write_text(repr(e))
 time.sleep(15)
(R/'sms-diagnostic.json').write_text(json.dumps(dict(history=str(history),model_calls=0,time=time.time())))
print(history,flush=True)
