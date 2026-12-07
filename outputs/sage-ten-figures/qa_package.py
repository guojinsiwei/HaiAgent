from pathlib import Path
import subprocess,sys,json
from PIL import Image,ImageDraw,ImageFont
R=Path(__file__).resolve().parent
qa=R/'qa'; qa.mkdir(exist_ok=True)
skill=Path('C:/Users/54177/.codex/skills/drawio-diagram-builder/scripts')
results=[]
for f in sorted((R/'editable').glob('*.drawio')):
    for script in ['validate_drawio.py','validate_visual_quality.py']:
        proc=subprocess.run([sys.executable,'-X','utf8',str(skill/script),str(f)],capture_output=True,text=True,encoding='utf-8')
        (qa/(f.stem+'-'+script+'.txt')).write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
        results.append({'file':f.name,'check':script,'code':proc.returncode})
(qa/'validation-summary.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',25)
names=['Three-part overview','Forward / backward loops','Role graph + callouts','Converter zoom-in','Execution / evidence / evolution','Four-stage method','Conditional route revision','Candidate workflow checking','Interaction timeline','Representation hierarchy']
files=sorted((R/'previews').glob('*.png'))
if len(files)==10:
    sheet=Image.new('RGB',(1640,5*520+40),'#E7ECF0')
    d=ImageDraw.Draw(sheet)
    for i,f in enumerate(files):
        x=20+(i%2)*810;y=20+(i//2)*520
        im=Image.open(f).convert('RGB');im.thumbnail((790,445),Image.Resampling.LANCZOS)
        sheet.paste(im,(x,y+44));d.text((x+10,y+7),f'{i+1:02d}  {names[i]}',font=font,fill='#233444')
    sheet.save(R/'SAGE-10-designs-contact.png')
print(json.dumps(results,indent=2))
