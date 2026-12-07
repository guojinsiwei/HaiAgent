import build
build.FONTS['Segoe Script']=('segoesc.ttf','segoescb.ttf')
build.VARIANTS=[
(1,'Segoe Print + Arial','blue-teal','Segoe Print','Arial','thin'),
(2,'Comic Sans MS + Arial','blue-teal','Comic Sans MS','Arial','thin'),
(3,'Segoe Script + Arial','blue-teal','Segoe Script','Arial','thin'),
(4,'Segoe Print + Cambria','blue-teal','Segoe Print','Cambria','thin'),
(5,'Candara + Candara','blue-teal','Candara','Candara','thin'),
(6,'Georgia + Cambria','blue-teal','Georgia','Cambria','thin')]
build.build()
from pathlib import Path
p=Path(__file__).resolve().parent
(p/'editable/SAGE-12-styles.drawio').replace(p/'editable/SAGE-04-six-fonts.drawio')
