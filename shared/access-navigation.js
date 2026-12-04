// Navigation reflects server permissions. Authorization itself remains on the server.
(function(){
 if(location.protocol==='file:')return;
 const sections={'/':'home','/admin/':'admin','/calculator-plan/':'calculatorPlan','/org-structure/':'orgStructure','/roadmaps/':'roadmaps','/calculator/':'calculator','/orbit/':'orbit','/ocr/':'ocr','/transcription/':'transcription'};
 fetch('/workspace-api/state',{credentials:'same-origin',cache:'no-store'}).then(r=>r.ok?r.json():null).then(state=>{
  if(!state)return;
  for(const a of document.querySelectorAll('nav a')){
   const url=new URL(a.href,location.href);if(url.origin!==location.origin)continue;
   const key=url.pathname==='/'&&url.searchParams.get('section')==='planner'?'planner':sections[url.pathname];
   if(key&&key!=='home')a.hidden=key==='admin'?!state.access.admin:!state.sections.includes(key);
  }
  if(!state.sections.includes('calculator'))for(const b of document.querySelectorAll('[data-screen="superset"],[data-screen="dashboards"]'))b.hidden=true;
 }).catch(()=>{});
})();
