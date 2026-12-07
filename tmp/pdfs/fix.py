from pathlib import Path
p=Path('tmp/pdfs/optimize.py')
s=p.read_text(encoding='utf-8-sig')
s=s.replace('题号        作答        核对','题号     作答')
s=s.replace("txt(x+10,y+18,f'{n:02d}        ______      ______',10)","p.insert_text((x+10,y+18),f'{n:02d}',fontsize=10,color=(.12,.16,.2))\n            p.draw_line((x+65,y+21),(x+155,y+21),color=(.65,.68,.7),width=.5)")
p.write_text(s,encoding='utf-8')
