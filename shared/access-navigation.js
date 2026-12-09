// Compatibility loader for existing ORP integrations.
(function(){if(location.protocol==='file:'||globalThis.OrpNavigation)return;const script=document.createElement('script');script.src='/workspace-api/navigation.js';script.defer=true;document.head.append(script)})();
