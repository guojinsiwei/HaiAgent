"""Offline CPU OCR + synchronization preflight. No model/network/GUI-action calls."""
import argparse,hashlib,io,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw,ImageFont
from python.ui_interruptions import ScreenOCR
from python.gui_sync import ObservationGate

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--ocr-config',required=True);parser.add_argument('--output',required=True);args=parser.parse_args()
    config=json.loads(Path(args.ocr_config).read_text());ocr=ScreenOCR(config)
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True)
    font=ImageFont.truetype('DejaVuSans.ttf',28)
    cases=[('permission_request',['This website wants to access your camera','Allow     Block']),
           ('unsaved_confirmation',['Save changes?','Save     Discard     Cancel']),
           ('update_notice',['Software update available','Install     Later']),
           ('advertisement',['Advertisement','Close']),('loading',['Loading...']),('none',['Document ready'])]
    results=[]
    for kind,lines in cases:
        image=Image.new('RGB',(1000,650),'#dddddd');draw=ImageDraw.Draw(image)
        draw.rectangle((120,130,900,460),fill='white',outline='black',width=2)
        for index,text in enumerate(lines):draw.text((150,180+index*95),text,font=font,fill='black')
        stream=io.BytesIO();image.save(stream,format='PNG');raw=stream.getvalue()
        (output/(kind+'.png')).write_bytes(raw)
        start=time.monotonic();value=ocr.inspect(raw)
        ok=value['status']=='ok' and (value['loading_hint'] if kind=='loading' else
            not value['interruptions'] if kind=='none' else any(i['kind']==kind for i in value['interruptions']))
        results.append({'case':kind,'passed':ok,'seconds':time.monotonic()-start,'result':value})
    report={'passed':all(r['passed'] for r in results),'model_calls':0,'gpu_used':False,'cases':results}
    (output/'ocr-preflight.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'passed':report['passed'],'cases':[(r['case'],r['passed'],round(r['seconds'],3)) for r in results]}))
    if not report['passed']:raise SystemExit(1)

if __name__=='__main__':main()
