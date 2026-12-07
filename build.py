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

for filename in ('index.html','invite.html'):
 (root/'dist'/('admin.html' if filename=='index.html' else filename)).write_bytes((root/'admin'/filename).read_bytes())

nav=(root/'shared/access-navigation.js').read_text(encoding='utf-8')
for filename in ('calculator-plan.html','org-structure.html','roadmaps.html'):
 target=root/'dist'/filename
 target.write_text(target.read_text(encoding='utf-8').replace('</body>','<script>'+nav+'</script></body>'),encoding='utf-8')

(root/'dist/profile.html').write_bytes((root/'profile/index.html').read_bytes())
