(function(global){
 'use strict';
 const endpoint='/workspace-api/load-calculation';
 async function request(url,body){const response=await fetch(url,{credentials:'same-origin',cache:'no-store',...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});const data=await response.json();if(!response.ok){const error=new Error(data.error||'Не удалось получить расчёт');error.status=response.status;throw error}return data;}
 global.OrpWorkloadState={read:after=>request(endpoint+(after==null?'':'?after='+encodeURIComponent(after))),write:(revision,state)=>request(endpoint,{revision,state}),clone:value=>JSON.parse(JSON.stringify(value))};
})(globalThis);
