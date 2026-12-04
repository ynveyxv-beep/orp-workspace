"""Build both ORP calculators and their shared calculation model."""
from pathlib import Path
import json,subprocess,sys
root=Path(__file__).resolve().parent
raw=(root/'calculator/src/plan-template.js').read_text(encoding='utf8').split('=',1)[1].lstrip()
book,_=json.JSONDecoder().raw_decode(raw)
(root/'calculator/base-model.json').write_text(json.dumps(book,ensure_ascii=False),encoding='utf8')
engine=(root/'calculator/src/plan-engine.js').read_text(encoding='utf8')
body=(root/'shared/workload-model-body.js').read_text(encoding='utf-8-sig')
(root/'shared/workload-model.js').write_text('globalThis.OrpLoadModel=(function(){\n'+engine+'\n'+body+'\n})();\nif(typeof module!=="undefined")module.exports=globalThis.OrpLoadModel;\n',encoding='utf8')
for script in ['calculator/build-calculator.py','org-structure/build-org.py']:
 subprocess.run([sys.executable,str(root/script)],cwd=root,check=True)
print('Built new workload calculator and org structure with shared data')

(root/'dist/roadmaps.html').write_bytes((root/'roadmap/index.html').read_bytes())
