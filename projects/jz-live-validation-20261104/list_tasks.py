from pathlib import Path
import json
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/OSWorld/evaluation_examples/examples/os')
print(json.dumps([{'id':p.stem,'instruction':json.loads(p.read_bytes())['instruction']} for p in sorted(B.glob('*.json'))],ensure_ascii=False))
