// Navigation reflects server permissions. Authorization itself remains on the server.
(function(){
 if(location.protocol==='file:')return;
 const sections={'/':'home','/admin/':'admin','/calculator-plan/':'calculatorPlan','/org-structure/':'orgStructure','/roadmaps/':'roadmaps','/calculator/':'calculator','/orbit/':'orbit','/ocr/':'ocr','/transcription/':'transcription'};
 fetch('/workspace-api/state',{credentials:'same-origin',cache:'no-store'}).then(r=>r.ok?r.json():null).then(state=>{
  if(!state)return;
  const target=document.querySelector('nav.app-nav, .org-app-rail nav, #navigation');
  if(target&&!target.querySelector('[data-profile-link]')){const a=document.createElement('a');a.href='/profile/';a.textContent='Личный кабинет';a.dataset.profileLink='';target.append(a)}
  const holder=document.querySelector('#account, .top .profile');
  if(holder&&state.profile){const a=document.createElement('a');a.href='/profile/';a.setAttribute('aria-label','Личный кабинет');a.style.cssText='display:flex;align-items:center;gap:9px;color:inherit;text-decoration:none';if(state.profile.avatar){const image=document.createElement('img');image.src=state.profile.avatar;image.alt='';image.style.cssText='width:34px;height:34px;object-fit:cover;border-radius:50%';a.append(image)}a.append(document.createTextNode(state.profile.display_label));const saved=holder.querySelector('#saved-status');holder.replaceChildren(...(saved?[saved,a]:[a]))}

  for(const a of document.querySelectorAll('nav a')){
   const url=new URL(a.href,location.href);if(url.origin!==location.origin)continue;
   const key=url.pathname==='/'&&url.searchParams.get('section')==='planner'?'planner':sections[url.pathname];
   if(key&&key!=='home')a.hidden=key==='admin'?!state.access.admin:!state.sections.includes(key);
  }
  if(!state.sections.includes('calculator'))for(const b of document.querySelectorAll('[data-screen="superset"],[data-screen="dashboards"]'))b.hidden=true;
 }).catch(()=>{});
})();
