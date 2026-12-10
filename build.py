"""Build both ORP calculators and their shared calculation model."""
from pathlib import Path
import json,subprocess,sys,re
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

home=(root/'workspace/index.html').read_text(encoding='utf-8')
for name in ('planner.css','style.css'):
 home=home.replace('<link rel="stylesheet" href="'+name+'">','<style>'+(root/'workspace'/name).read_text(encoding='utf-8')+'</style>')
structure=json.loads((root/'org-structure/model.json').read_text(encoding='utf-8-sig'))['variants'][1]
count=re.search(r'\((\d+(?:[,.]\d+)?)\s+модул',structure['name'])
home_summary={'variant':structure['name'],'modules':float(count.group(1).replace(',','.')) if count else None}
home=home.replace('<script src="app.js"></script>','<script>globalThis.ORP_HOME_STRUCTURE='+json.dumps(home_summary,ensure_ascii=False)+';\n'+(root/'workspace/app.js').read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>')
(root/'dist/index.html').write_text(home,encoding='utf-8')

(root/'dist/roadmaps.html').write_text((root/'roadmap/index.html').read_text(encoding='utf-8').replace('<script src="app.js"></script>', '<script>'+(root/'roadmap/app.js').read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>'),encoding='utf-8')

for filename in ('index.html','invite.html'):
 (root/'dist'/('admin.html' if filename=='index.html' else filename)).write_bytes((root/'admin'/filename).read_bytes())

(root/'dist/profile.html').write_bytes((root/'profile/index.html').read_bytes())

(root/'dist/presentations.html').write_text((root/'presentations/index.html').read_text(encoding='utf-8').replace('<script src="app.js"></script>', '<script>'+(root/'presentations/app.js').read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>'),encoding='utf-8')

(root/'dist/messenger.html').write_text((root/'messenger/index.html').read_text(encoding='utf-8').replace('<link rel="stylesheet" href="style.css">','<style>'+(root/'messenger/style.css').read_text(encoding='utf-8')+'</style>').replace('<script src="app.js"></script>','<script>'+(root/'messenger/app.js').read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>'),encoding='utf-8')

nav=(root/'shared/navigation.js').read_text(encoding='utf-8').replace('</script','<\\/script')
for filename in ('index.html','calculator-plan.html','org-structure.html','roadmaps.html','admin.html','profile.html','presentations.html','messenger.html'):
 target=root/'dist'/filename
 target.write_text(target.read_text(encoding='utf-8').replace('</body>','<script>'+nav+'</script></body>'),encoding='utf-8')
