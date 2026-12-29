'use strict';
const el = id => document.getElementById(id);
const labels = {kind:'Type',issuer:'Issuer',number:'Reference',date:'Date',currency:'Currency',subtotal:'Subtotal',tax:'Tax',total:'Total'};
const states = {review:'Needs review',ready:'Ready to verify',approved:'Approved',rejected:'Rejected'};
let key='', current, page=0, timer, pending=false;

function notify(text) {
  clearTimeout(timer);
  el('message').textContent=text;
  el('message').hidden=false;
  timer=setTimeout(()=>el('message').hidden=true,4500);
}
async function run(task) {
  if (pending) return;
  pending=true;
  try {await task()} catch(err) {notify(err.message)}
  finally {pending=false}
}
async function api(path,body,secret='',binary=false) {
  const headers={'X-Ops-Key':key};
  if(secret) headers['X-Approval-Key']=secret;
  if(body) headers['Content-Type']='application/json';
  const r=await fetch(path,{headers,method:body?'POST':'GET',body:JSON.stringify(body),redirect:'error'});
  if(!r.ok) throw Error((await r.json().catch(()=>({}))).detail||'Service unavailable');
  return binary?r.blob():r.json();
}
function node(tag,text) {
  const n=document.createElement(tag);
  n.textContent=text;
  return n;
}
async function showPage(i) {
  el('scan').hidden=true;
  const blob=await api('/documents/'+current.id+'/pages/'+i,undefined,'',true);
  URL.revokeObjectURL(el('scan').src);
  el('scan').src=URL.createObjectURL(blob);
  el('scan').hidden=false;
  el('scan').classList.remove('large');
  el('zoom').textContent='Zoom';
  el('page').textContent=(i+1)+' / '+current.page_count;
  el('prev').disabled=i===0;
  el('next').disabled=i+1===current.page_count;
  page=i;
}
async function select(ref) {
  el('review').hidden=el('reader').hidden=true;
  el('secret').value='';
  el('empty').hidden=!!ref;
  current=null;
  if(!ref)return;
  const d=current=await api('/documents/'+ref);
  document.querySelectorAll('.row').forEach(n=>n.setAttribute('aria-current',String(n.dataset.id===ref)));
  const final=['approved','rejected'].includes(d.status);
  el('fields').replaceChildren();
  for (const [k,title] of Object.entries(labels)) {
    const label=node('label',title), input=document.createElement('input');
    input.name=k;
    input.id='v-'+k;
    input.value=d.fields[k];
    input.autocomplete='off';
    input.readOnly=final;
    label.append(input);
    el('fields').append(label);
  }
  el('badge').className=d.status;
  el('badge').textContent=states[d.status];
  el('notice').className=d.status==='review'||d.status==='rejected'?'warn':'';
  el('notice').textContent=final?(d.status==='approved'?'Included in exports':'Excluded from exports'):
    (d.alerts.join(' · ')||'Totals match. Verify each field.');
  el('decision').hidden=final;
  el('raw').textContent=d.lines.map(([t,c])=>(100*c).toFixed(1)+'%   '+t).join('\n')||'No text recognized';
  el('history').textContent=d.history.map(h=>h.at+' UTC  '+h.action).join('\n')+'\n'+JSON.stringify(d.original,null,2);
  document.querySelectorAll('details').forEach(n=>n.open=false);
  await showPage(0);
  el('reader').hidden=el('review').hidden=false;
}
async function refresh(ref) {
  const all=await api('/documents');
  const rows=all.filter(r=>!el('filter').value||r.status===el('filter').value);
  el('count').textContent=rows.length+' / '+all.length;
  const count=all.filter(r=>r.status==='approved').length;
  el('approved').textContent=count+' approved';
  document.querySelectorAll('#formats button').forEach(n=>n.disabled=!count);
  el('queue').replaceChildren();
  if(!rows.length)el('queue').append(node('p','No matching documents'));
  for(const row of rows) {
    const b=node('button',''), tag=node('span',states[row.status]);
    b.className='row';
    b.dataset.id=row.id;
    tag.className=row.status;
    b.append(node('strong',row.fields.issuer||'Unknown issuer'),node('em',row.fields.number||row.id.slice(0,10)),tag);
    b.onclick=()=>run(()=>select(row.id));
    el('queue').append(b);
  }
  await select(rows.find(r=>r.id===ref)?.id||rows[0]?.id);
}
el('login').onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
    key=el('key').value;
    el('key').value='';
    await refresh();
    el('login').hidden=true;
    el('lock').hidden=el('desk').hidden=false;
  });
};
el('lock').onclick=()=>location.reload();
el('filter').onchange=()=>run(()=>refresh());
el('reload').onclick=()=>run(()=>refresh(current?.id));
el('prev').onclick=()=>run(()=>showPage(page-1));
el('next').onclick=()=>run(()=>showPage(page+1));
el('zoom').onclick=()=>el('zoom').textContent=el('scan').classList.toggle('large')?'Fit':'Zoom';
el('upload').onclick=()=>{if(!pending)el('file').click()};
el('file').onchange=()=>run(async()=>{
  const file=el('file').files[0];
  el('file').value='';
  if(!file)return;
  if(file.size>5242880)throw Error('File exceeds 5 MiB');
  el('upload').textContent='Reading locally…';
  el('upload').disabled=true;
  try {
    const bytes=new Uint8Array(await file.arrayBuffer());
    let raw='';
    for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
    const result=await api('/events',{content_b64:btoa(raw)});
    el('filter').value='';
    await refresh(result.id);
    notify(result.replayed?'Already received. Opened existing record.':'OCR complete');
  } finally {
    el('upload').disabled=false;
    el('upload').textContent='＋ Upload file';
  }
});
el('review').onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
    const secret=el('secret').value;
    el('secret').value='';
    const action=e.submitter.value;
    const fields=Object.fromEntries(new FormData(el('review')));
    await api('/documents/'+current.id+'/decision',{fields,action},secret);
    el('filter').value='';
    await refresh(current.id);
    notify('Record '+action);
  });
};
document.querySelectorAll('#formats button').forEach(n=>n.onclick=()=>run(async()=>{
  const fmt=n.textContent.toLowerCase();
  const link=document.createElement('a');
  link.href=URL.createObjectURL(await api('/export/'+fmt,undefined,'',true));
  link.download='approved.'+fmt;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),10000);
  notify('Approved records exported to '+n.textContent);
}));
