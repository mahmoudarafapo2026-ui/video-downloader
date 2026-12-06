const $ = s => document.querySelector(s);
const u = $('#u'), go = $('#go'), msg = $('#msg'), res = $('#res');
let current = null, deferred = null;

function say(text, kind){
  msg.className = 'msg on ' + (kind || 'err');
  msg.textContent = text;
}
function clearMsg(){ msg.className = 'msg'; msg.textContent = ''; }
function fmtDur(s){
  s = Math.round(s || 0); if (!s) return '';
  return Math.floor(s/60) + ':' + String(s%60).padStart(2,'0');
}

$('#paste').addEventListener('click', async () => {
  try {
    const t = await navigator.clipboard.readText();
    if (t) { u.value = t.trim(); clearMsg(); analyze(); }
  } catch(e) { u.focus(); }
});

$('#f').addEventListener('submit', e => { e.preventDefault(); analyze(); });

async function analyze(){
  const url = u.value.trim();
  if (!url) { say('الصق لينك الأول.'); return; }
  clearMsg(); res.classList.remove('on');
  go.disabled = true; go.innerHTML = '<span class="spin"></span>بنجيب الملف...';
  try {
    const r = await fetch('/api/info', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({url})
    });
    const d = await r.json();
    if (!d.ok) { say(d.message || 'حصلت مشكلة.'); return; }
    current = d.info;
    $('#thumb').src = current.thumbnail || '';
    document.querySelector('.thumb').style.display = current.thumbnail ? 'block' : 'none';
    $('#badge').textContent = current.platform_label || '';
    $('#dur').textContent = fmtDur(current.duration);
    $('#ttl').textContent = current.title || 'جاهز للتحميل';
    res.classList.add('on');
    res.scrollIntoView({behavior:'smooth', block:'nearest'});
  } catch(e) {
    say('النت قطع أو السيرفر مش رد. جرّب تاني.');
  } finally {
    go.disabled = false; go.textContent = 'هات الملف';
  }
}

document.querySelectorAll('.mode').forEach(b => {
  b.addEventListener('click', () => {
    if (!current) return;
    clearMsg();
    say('بدأ التحميل... الملفات الكبيرة بتاخد وقت، استنى ثانية.', 'ok');
    const a = document.createElement('a');
    a.href = '/api/download?mode=' + b.dataset.mode + '&url=' + encodeURIComponent(current.url);
    a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
  });
});

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(()=>{});

window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault(); deferred = e;
  $('#a2hs').classList.add('on');
});
$('#install').addEventListener('click', async () => {
  if (!deferred) return;
  deferred.prompt(); await deferred.userChoice; deferred = null;
  $('#a2hs').classList.remove('on');
});
