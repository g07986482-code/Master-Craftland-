(() => {
  const search = (inputId, tableId) => {
    const input = document.getElementById(inputId), table = document.getElementById(tableId);
    if (!input || !table) return;
    input.addEventListener('input', () => {
      const q = input.value.toLowerCase();
      table.querySelectorAll('tbody tr').forEach(row => row.style.display = row.innerText.toLowerCase().includes(q) ? '' : 'none');
    });
  };
  search('account-search', 'accounts-table'); search('user-search', 'users-table');

  // Temporary-key remaining-time indicator in the sticky top bar.
  const expiryChip = document.querySelector('.expiry-chip[data-expiry-epoch]');
  if (expiryChip) {
    const target = Number(expiryChip.dataset.expiryEpoch || 0);
    const node = document.getElementById('key-countdown');
    const tick = () => {
      const left = Math.max(0, Math.floor((target - Date.now()) / 1000));
      const d = Math.floor(left / 86400), h = Math.floor((left % 86400) / 3600), m = Math.floor((left % 3600) / 60), sec = left % 60;
      if (node) node.textContent = d ? `${d}d ${h}h ${m}m` : `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}`;
      expiryChip.classList.toggle('expiring', left < 3600);
    };
    tick(); window.setInterval(tick, 1000);
  }

  const liveUrl = window.CRAFTLAND_LIVE_URL;
  if (liveUrl) {
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    let lastSnapshot = '';
    const refresh = async () => {
      try {
        const r = await fetch(liveUrl, {headers:{'Accept':'application/json'}, credentials:'same-origin', cache:'no-store'});
        if (!r.ok) return;
        const d = await r.json(), run = d.run || {};
        const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val ?? '0'; };
        set('stat-total', d.accounts?.total || 0); set('stat-online', d.accounts?.online || 0);
        set('stat-joined', run.joined || 0); set('stat-points', run.points || 0);
        set('live-run', run.id ? '#'+run.id : '—'); set('live-status', (run.status || 'WAITING').toUpperCase());
        set('live-likes', run.likes_sent || 0); set('session-state', d.running ? 'RUNNING' : 'IDLE');
        const logs = document.getElementById('live-logs');
        const snapshot = JSON.stringify(d.logs || []);
        if (logs && d.logs && snapshot !== lastSnapshot) {
          logs.innerHTML = d.logs.length ? d.logs.map(x => `<div class="log-line"><time>${esc((x.created_at||'').slice(11,19))}</time><b class="level ${esc((x.level||'info').toLowerCase())}">${esc((x.level||'INFO').toUpperCase())}</b><span>${esc(x.message)}</span></div>`).join('') : '<div class="empty-state">No activity yet. Session logs will appear here.</div>';
          lastSnapshot = snapshot;
        }
        const indicator = document.getElementById('dashboard-live-state');
        if (indicator) indicator.textContent = 'UPDATED ' + new Date().toLocaleTimeString();
      } catch (_) {
        const indicator = document.getElementById('dashboard-live-state');
        if (indicator) indicator.textContent = 'RECONNECTING…';
      }
    };
    refresh(); window.setInterval(refresh, 1800);
  }
})();

(() => {
  const url = window.CRAFTLAND_TERMINAL_URL;
  if (!url) return;
  const output = document.getElementById('terminal-output');
  const pause = document.getElementById('terminal-pause');
  const clear = document.getElementById('terminal-clear');
  const search = document.getElementById('terminal-search');
  const exportBtn = document.getElementById('terminal-export');
  let cursor = 0, paused = false, timer = null, selectedFilter = 'all';
  const history = [];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const set = (id, value) => { const el=document.getElementById(id); if(el) el.textContent=value ?? '0'; };
  const matches = item => {
    const level=String(item.level||'info').toLowerCase(), q=(search?.value||'').toLowerCase();
    const category = selectedFilter==='all' || (selectedFilter==='success' && ['success','ok'].includes(level)) || level===selectedFilter;
    return category && (!q || `${item.message||''} ${item.level||''} ${item.created_at||''}`.toLowerCase().includes(q));
  };
  const render = () => {
    if (!output) return;
    const rows=history.filter(matches).slice(-500);
    output.innerHTML=rows.length ? '' : '<div class="terminal-welcome"><b>NO MATCHING LOGS</b><span>Try another filter or search term.</span></div>';
    rows.forEach(item=>{
      const row=document.createElement('div'); row.className='terminal-line';
      const level=String(item.level||'info').toLowerCase();
      row.innerHTML=`<time>${esc((item.created_at||'').slice(11,19))}</time><b class="level ${esc(level)}">${esc(level.toUpperCase())}</b><span>${esc(item.message)}</span>`;
      output.appendChild(row);
    });
    output.scrollTop=output.scrollHeight;
  };
  const refresh=async()=>{
    if(paused) return;
    try {
      const response=await fetch(`${url}?after=${cursor}`,{headers:{Accept:'application/json'},credentials:'same-origin',cache:'no-store'});
      if(!response.ok) throw new Error(`HTTP ${response.status}`);
      const data=await response.json(); set('terminal-connection','CONNECTED');
      (data.logs||[]).forEach(item=>{history.push(item);cursor=Math.max(cursor,Number(item.id)||0)});
      if(history.length>2000) history.splice(0,history.length-2000);
      if((data.logs||[]).length) render();
      const run=data.run||{};
      set('term-run',run.id?`#${run.id}`:'—');set('term-status',(run.status||'WAITING').toUpperCase());
      set('term-likes',run.likes_sent||0);set('term-joined',`${run.joined||0}/${run.total_bots||0}`);set('term-points',run.points||0);
      set('terminal-clock',new Date().toLocaleTimeString());
    } catch(e) {set('terminal-connection','RECONNECTING');}
  };
  document.querySelectorAll('[data-log-filter]').forEach(btn=>btn.addEventListener('click',()=>{
    selectedFilter=btn.dataset.logFilter;
    document.querySelectorAll('[data-log-filter]').forEach(x=>x.classList.toggle('active',x===btn));render();
  }));
  search?.addEventListener('input',render);
  pause?.addEventListener('click',()=>{paused=!paused;pause.textContent=paused?'RESUME':'PAUSE';if(!paused)refresh()});
  clear?.addEventListener('click',()=>{history.length=0;output.innerHTML='<div class="terminal-welcome"><b>VIEW CLEARED</b><span>Only this screen was cleared. Server history remains saved.</span></div>';});
  exportBtn?.addEventListener('click',()=>{
    const rows=[['time','level','message'],...history.map(x=>[x.created_at||'',x.level||'',x.message||''])];
    const csv=rows.map(r=>r.map(v=>'"'+String(v).replace(/"/g,'""')+'"').join(',')).join('\r\n');
    const blob=new Blob([csv],{type:'text/csv;charset=utf-8'}), link=document.createElement('a');
    link.href=URL.createObjectURL(blob);link.download='master-official-live-logs.csv';link.click();URL.revokeObjectURL(link.href);
  });
  refresh(); timer=window.setInterval(refresh,1500);
  window.addEventListener('beforeunload',()=>window.clearInterval(timer));
})();
