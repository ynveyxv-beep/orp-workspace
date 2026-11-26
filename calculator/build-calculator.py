"""Build the single-file calculator served by start-calculator.py."""
from pathlib import Path
import base64,re
root=Path(__file__).resolve().parent
src=root/'src'
html=(src/'index.html').read_text(encoding='utf8')
html=html.replace('<link rel="stylesheet" href="plan.css">','<style>'+(src/'plan.css').read_text(encoding='utf8')+'</style>')
names=re.findall(r'<script defer src="([^"]+)"></script>',html)
html=re.sub(r'<script defer src="([^"]+)"></script>','',html)
scripts='\n'.join((src/name).read_text(encoding='utf8') for name in names)
html=html.replace('</body>','<script>'+scripts.replace('</script','<\\/script')+'</script></body>')
for asset in (src/'assets').iterdir():
    mime='image/svg+xml' if asset.suffix=='.svg' else 'image/png'
    html=html.replace('assets/'+asset.name,'data:'+mime+';base64,'+base64.b64encode(asset.read_bytes()).decode())
(root.parent/'dist/calculator-plan.html').write_text(html,encoding='utf8')
print('Built workload.html')
