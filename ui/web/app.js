'use strict';
const $ = id => document.getElementById(id);
const player = $('player');
const states = {queued:'Wartet',running:'In Arbeit',done:'Fertig',error:'Fehler',cancelled:'Abgebrochen',interrupted:'Unterbrochen'};
const colors = ['#62b9ff','#ffbe6b','#69daa9','#e9a6ff','#fe8d95','#dada72'];
let signedIn = false, user = null, epoch = 0, current = null, clipEnd = null, clipStart = 0, voiceURL = null;
function el(tag, text, cls) { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; }
function message(text='') { $('message').textContent = text; }
async function api(path, options={}) {
  const headers = {...options.headers}; let body = options.body;
  if (body && !(body instanceof FormData)) { headers['Content-Type']='application/json'; body=JSON.stringify(body); }
  const response = await fetch('/api'+path,{...options,headers,body});
  const data = response.status===204 ? {} : await response.json();
  if (!response.ok) throw Object.assign(new Error(typeof data.detail==='string'?data.detail:'Anfrage fehlgeschlagen'), {status:response.status});
  return data;
}
function error(e) { if (e.status===401 && signedIn) { signedIn=false; show(); } message(e.message); }
function handler(id, fn) { $(id).addEventListener('submit',async e=>{e.preventDefault(); message(); const b=e.submitter||e.target.querySelector('button[type="submit"],button:not([type])'); b.disabled=true; try{await fn(e.target);}catch(err){error(err);}finally{b.disabled=false;}}); }
function urlJob(id) { return '/jobs/'+encodeURIComponent(id); }
function linkJob(id, name) { const a=el('a',name||id);a.href='#job/'+id;return a; }
handler('claim-job',async f=>{const token=epoch;const {job_id}=await api('/jobs/claim',{method:'POST',body:{job_id:f.elements.job_id.value.trim().toLowerCase()}});if(token===epoch){f.reset();location.hash='#job/'+job_id;}});
function fmt(t) { if(!Number.isFinite(t))return '–'; return String(Math.floor(t/60)).padStart(2,'0')+':'+(t%60).toFixed(1).padStart(4,'0'); }
async function dashboard(token) {
  const {jobs}=await api('/jobs'); if(token!==epoch)return;
  $('recent').replaceChildren();
  if(!jobs.length)$('recent').append(el('p','Noch keine Aufträge über diese Oberfläche.','muted'));
  for(const job of jobs){const row=el('div',null,'row');row.append(el('span',states[job.status]||job.status,'pill'),linkJob(job.job_id,job.filename),el('time',new Date(job.created_at*1000).toLocaleString('de-DE')));$('recent').append(row);}
  setTimeout(()=>{if(token===epoch)dashboard(token).catch(error);},5000);
}
async function listWords() {
  const terms=await api('/words'); $('word-list').replaceChildren();
  if(!terms.length)$('word-list').append(el('li','Noch keine Fachwörter.','muted'));
  for(const term of terms){const row=el('li',null,'row');row.append(el('p',term));if(user.role==='admin'){const b=el('button','Entfernen');b.onclick=async()=>{try{await api('/words?'+new URLSearchParams({term}),{method:'DELETE'});await listWords();}catch(e){error(e);}};const change=el('button','Bearbeiten');change.onclick=async()=>{const value=window.prompt('Begriff',term);if(value)try{await api('/words?'+new URLSearchParams({term}),{method:'PUT',body:{term:value}});await listWords();}catch(e){error(e);}};row.append(change,b);}$('word-list').append(row);}
}
function effective(job) { return (job.segments||[]).map((s,i)=>({...s,...job.corrections?.[i],index:i})); }
function draw() {
  const canvas=$('wave'), ctx=canvas.getContext('2d'), {width:w,height:h}=canvas; ctx.clearRect(0,0,w,h);
  if(!current?.peaks?.length)return;
  const {peaks,audio_seconds:duration}=current;
  const max=Math.max(.04,...peaks); ctx.strokeStyle='#90add2'; ctx.beginPath();
  peaks.forEach((value,i)=>{const x=(i+.5)*w/peaks.length,y=value/max*(h-20)*.45;ctx.moveTo(x,h*.55-y);ctx.lineTo(x,h*.55+y);});ctx.stroke();
  if(!duration)return;
  const turns=Array.isArray(current.turns)?current.turns.map(([start,end,speaker])=>({start,end,speaker})):effective(current);
  for(const s of turns){if(!Number.isFinite(s.start)||!Number.isFinite(s.end))continue;ctx.fillStyle=s.speaker?colors[Number(s.speaker.split('_').pop())%colors.length]:'#7c899f';ctx.fillRect(s.start*w/duration,0,Math.max(1,(s.end-s.start)*w/duration),9);}
  ctx.fillStyle='#fff';ctx.fillRect(player.currentTime*w/duration,0,2,h);
}
function play(start,end=null) { if(!current?.preview)return;clipStart=start;clipEnd=end;player.currentTime=start;player.play().catch(error); }
player.addEventListener('timeupdate',()=>{if(clipEnd!==null&&player.currentTime>=clipEnd){if($('loop').checked)player.currentTime=clipStart;else{player.pause();clipEnd=null;}}for(const row of $('segments').children)row.classList.toggle('active',Number(row.dataset.start)<=player.currentTime&&player.currentTime<Number(row.dataset.end));draw();});
$('rewind').onclick=()=>{player.currentTime=Math.max(0,player.currentTime-3);};$('speed').onchange=e=>{player.playbackRate=Number(e.target.value);};
$('wave').onclick=e=>{const box=e.target.getBoundingClientRect();if(current?.audio_seconds)play((e.clientX-box.left)/box.width*current.audio_seconds);};
function renderSegments(job, profiles) {
  const assignments=job.matches?.confirmed_assignments||{};
  const markers=$('segments');markers.replaceChildren();
  const speakers=new Set((job.segments||[]).map(s=>s.speaker).filter(Boolean));
  const filter=$('speaker-filter').value;
  for(const s of effective(job)) {
    if(filter&&(s.speaker||'?')!==filter)continue;
    const row=el('div',null,'row'); const b=el('button',`▶ ${fmt(s.start)}–${fmt(s.end)}`);b.disabled=!job.preview||!Number.isFinite(s.start);b.onclick=()=>play(s.start,s.end);
    row.dataset.start=s.start;row.dataset.end=s.end;
    const text=assignments[s.speaker]?.display_name||s.speaker||'Unklar';
    const edit=el('button','Korrigieren');edit.onclick=()=>{
      const form=el('form',null,'filters'),area=el('textarea'),select=el('select'),save=el('button','Speichern');area.value=s.text;area.maxLength=8000;area.setAttribute('aria-label','Transkripttext');select.add(new Option('Unklar',''));for(const label of speakers)select.add(new Option(label,label));select.value=s.speaker||'';
      const term=el('input');term.placeholder='Fachwort übernehmen (optional)';term.hidden=user.role!=='admin';
      form.append(area,select,term,save);row.replaceChildren(form);form.onsubmit=async e=>{e.preventDefault();try{await api(urlJob(job.job_id)+'/segments/'+s.index,{method:'PUT',body:{text:area.value,speaker:select.value||null}});if(term.value.trim()&&user.role==='admin')await api('/words',{method:'POST',body:{term:term.value}});await loadJob(job.job_id,epoch);}catch(err){error(err);}};
    };
    row.append(b,el('span',text,'pill'),el('p',s.text),edit);
    if(job.preview&&Array.isArray(job.turns)&&Number.isFinite(s.start)&&Number.isFinite(s.end)&&s.end-s.start>=2){const bounds=el('button','Zeitintervall übernehmen');bounds.onclick=()=>{setJobVoiceBounds(s.start,Math.min(s.end,s.start+60));jobVoicePanel.scrollIntoView({block:'nearest'});};row.append(bounds);}
    if(user.role==='admin'&&job.preview&&s.speaker&&Number.isFinite(s.start)&&Number.isFinite(s.end)){const prep=el('button','Probe zuschneiden');prep.onclick=()=>prepareClip(s,profiles,assignments[s.speaker]?.person_id);row.append(prep);}
    markers.append(row);
  }
}
function results(job, profiles) {
  jobVoicePanel.hidden=!(job.preview&&Array.isArray(job.turns));
  const assignments=job.matches?.confirmed_assignments||{};
  const speakers=new Set((job.segments||[]).map(s=>s.speaker).filter(Boolean));
  const filter=$('speaker-filter'), selected=filter.value;filter.replaceChildren(new Option('Alle',''),new Option('Ohne Zuordnung','?'));for(const label of speakers)filter.add(new Option(label,label));filter.value=[...filter.options].some(o=>o.value===selected)?selected:'';
  filter.onchange=()=>renderSegments(job,profiles); renderSegments(job,profiles);
  $('annotations').replaceChildren();
  const referenceTurns=sampleTurns(job);
  for(const label of speakers){
    const row=el('form',null,'row'), existing=el('select'), name=el('input'), save=el('button','Zuordnen');
    existing.setAttribute('aria-label','Vorhandenes Profil für '+label);name.setAttribute('aria-label','Neuer Name für '+label);name.placeholder='Neues Profil anlegen';name.maxLength=120;
    existing.add(new Option('Profil auswählen', ''));
    for(const p of profiles)existing.add(new Option(p.display_name,p.person_id));
    const candidates=job.matches?.speaker_matches?.[label]?.candidates||[];
    const assigned=profiles.find(p=>p.person_id===assignments[label]?.person_id);
    if(assigned)existing.value=assigned.person_id;
    name.hidden=user.role!=='admin';row.append(el('span',label,'pill'),existing,name,save);
    const clips=user.role==='admin'?referenceClips(label,referenceTurns):[];
    const choices=[];
    function updateSave(){const count=choices.filter(c=>c.input.checked).length;save.textContent=count?`Zuordnen und ${count} ${count===1?'Probe':'Proben'} speichern`:'Zuordnen';}
    if(clips.length){
      const panel=el('fieldset');panel.append(el('legend','Stimmproben auswählen (optional)'));
      for(const clip of clips){
        const interval=`${fmt(clip.start)}–${fmt(clip.end)}`, listen=el('button',`▶ ${interval} anhören`);
        listen.type='button';listen.onclick=()=>play(clip.start,clip.end);
        const input=el('input'), consent=el('label',null,'check'), option=el('div','', 'row');
        input.type='checkbox';input.onchange=updateSave;
        consent.append(input,` ${interval}: Nur diese Person spricht – übernehmen`);
        choices.push({clip,input});option.append(listen,consent);panel.append(option);
      }
      row.append(panel);
    }
    if(assigned){
      row.append(el('small',assigned.sample_count?`Stimmproben: ${assigned.sample_count}`:'Nur zugeordnet · noch keine Stimmprobe','muted'));
      if(user.role==='admin'){
        const add=el('button','Stimmprobe hinzufügen');
        add.type='button';add.onclick=()=>{if(clips.length)prepareClip(clips[0],profiles,assigned.person_id);else location.hash='#profiles';};row.append(add);
      }
    }
    if(candidates.length)row.append(el('small','Vorschläge: '+candidates.map(c=>`${c.display_name} (${c.similarity_score})`).join(', '),'muted'));
    function clearConsent(){for(const {input} of choices)input.checked=false;updateSave();}
    name.oninput=()=>{if(name.value.trim())existing.value='';clearConsent();};existing.onchange=()=>{if(existing.value)name.value='';clearConsent();};
    row.onsubmit=async e=>{
      e.preventDefault();const token=epoch,base=urlJob(job.job_id),selected=choices.filter(c=>c.input.checked).map(c=>c.clip);
      save.disabled=true;
      try{
        const assignment=await api(base+'/speakers/'+encodeURIComponent(label),{method:'POST',body:{name:name.value,person_id:existing.value||null}});
        let notice='Sprecher zugeordnet, ohne eine Stimmprobe zu speichern.';
        if(selected.length){
          let saved=0;const failures=[];
          for(const {start,end} of selected){
            try{await api(base+'/samples',{method:'POST',body:{start,end,person_id:assignment.person_id,confirmed:true}});saved++;}
            catch(err){failures.push(`${fmt(start)}–${fmt(end)}: ${err.message}`);}
          }
          notice=`Sprecher zugeordnet. ${saved} von ${selected.length} Stimmproben gespeichert.`+(failures.length?' Nicht gespeichert: '+failures.join('; '):'');
        }
        if(token===epoch){await loadJob(job.job_id,token);if(token===epoch)message(notice);}
      }catch(err){if(token===epoch)error(err);}finally{save.disabled=false;}
    };
    $('annotations').append(row);
  }
}
function sampleTurns(job){
  if(!job.preview)return [];
  const turns=Array.isArray(job.turns)&&job.turns.length?job.turns.map(([start,end,speaker])=>({start,end,speaker})):effective(job);
  return turns.filter(s=>Number.isFinite(s.start)&&Number.isFinite(s.end)&&s.end>s.start)
    .map(s=>({...s,start:Math.max(0,s.start),end:Math.min(job.audio_seconds,s.end)}));
}
function referenceClips(label,turns){
  const clean=[], own=[], others=turns.filter(s=>s.speaker!==label).sort((a,b)=>a.start-b.start);
  for(const s of turns.filter(s=>s.speaker===label).sort((a,b)=>a.start-b.start)){
    const prev=own.at(-1);
    if(prev&&s.start<=prev.end)prev.end=Math.max(prev.end,s.end);else own.push({...s});
  }
  for(const s of own){
    let start=s.start;
    for(const o of others){
      if(o.end<=start)continue;
      if(o.start>=s.end)break;
      if(o.start-start>=2)clean.push({start,end:o.start});start=Math.max(start,o.end);
    }
    if(s.end-start>=2)clean.push({start,end:s.end});
  }
  clean.sort((a,b)=>(b.end-b.start)-(a.end-a.start));
  const clips=clean.slice(0,3).map(({start,end})=>({start,end:Math.min(end,start+10)}));
  for(let i=0;i<clean.length&&clips.length<3;i++){
    const {start,end}=clean[i];
    for(let pos=start+10;end-pos>=2&&clips.length<3;pos+=10)clips.push({start:pos,end:Math.min(end,pos+10)});
  }
  return clips.sort((a,b)=>a.start-b.start);
}
async function loadJob(id,token) {
  const job=await api(urlJob(id));if(token!==epoch)return;
  current=job;$('result').hidden=false;$('filename').textContent=job.filename||id;
  const interval=job.matches?.match_interval;
  $('job-status').textContent=(states[job.status]||job.status)+(job.error?.message?' · '+job.error.message:'')+(interval?` · Sprechersuche: ${fmt(interval[0])}–${fmt(interval[1])}`:'');
  const src='/api'+urlJob(id)+'/audio';$('preview').hidden=!job.preview;
  if(job.preview&&player.getAttribute('src')!==src)player.src=src;
  draw();
  if(job.status==='done'){const profiles=await api('/speakers');if(token===epoch)results(job,profiles);}
  if(['queued','running'].includes(job.status))setTimeout(()=>{if(token===epoch)loadJob(id,token).catch(error);},2000);
}
const sampleForm=$('sample-form');
sampleForm.noValidate=true; // Show form errors next to the editor instead of silently skipping submit.
async function replacementChoices() {
  const {person,replacement}=sampleForm.elements;replacement.replaceChildren(new Option('Neue Probe',''));
  if(person.value)for(const s of await api('/speakers/'+person.value+'/samples'))replacement.add(new Option(`${s.seconds.toFixed(1)} s · ${s.sample_id.slice(0,8)}`,s.sample_id));
}
function clipBounds() { return [sampleForm.elements.start.valueAsNumber,sampleForm.elements.end.valueAsNumber]; }
function validateClip(a,b,maximum=12) { if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||Math.round((b-a)*1000)<2000||Math.round((b-a)*1000)>maximum*1000)throw new Error(`Ausschnitt: Start und Ende für 2–${maximum} Sekunden angeben.`); }
function drawClip() {
  const [a,b]=clipBounds(), canvas=$('clip-wave'),ctx=canvas.getContext('2d'),{width:w,height:h}=canvas;
  ctx.clearRect(0,0,w,h);const lo=Number($('clip-start').min),hi=Number($('clip-start').max),width=hi-lo;
  if(width<=0||!current?.audio_seconds)return;
  ctx.fillStyle='#badfff';ctx.fillRect((a-lo)*w/width,0,(b-a)*w/width,h);ctx.fillStyle='#355783';
  for(let i=0;i<w;i+=3){const t=lo+i/w*width;const y=(current.peaks[Math.floor(t/current.audio_seconds*current.peaks.length)]||0)*h*.5;ctx.fillRect(i,h/2-y,2,2*y);}
  let warning='Keine separaten Überlappungsdaten für diesen Auftrag.';
  if(Array.isArray(current.turns)){
    const turns=current.turns.filter(([s,e])=>s<b&&e>a);
    warning=new Set(turns.map(t=>t[2])).size>1?'Mehrere Sprecherlabels in der Auswahl – bitte kürzen und anhören.':'Bitte zur Kontrolle den Ausschnitt anhören.';
  }
  try{validateClip(a,b);if(b>current.audio_seconds+0.15)throw new Error('Das Ende liegt hinter der Aufnahme.');}catch(e){warning=e.message;}
  $('sample-overlap').textContent=warning;
}
function prepareClip(s,profiles,personId){
  sampleForm.reset();sampleForm.hidden=false;const {start,end,person}=sampleForm.elements;
  start.value=s.start.toFixed(2);end.value=Math.min(current.audio_seconds,s.end,s.start+10).toFixed(2);
  const lo=Math.max(0,s.start-3),hi=Math.min(current.audio_seconds,s.start+15);
  for(const [n,input] of [['start',start],['end',end]]){const slider=$('clip-'+n);slider.min=lo;slider.max=hi;slider.value=input.value;}
  person.replaceChildren(new Option('Profil auswählen',''));for(const p of profiles)person.add(new Option(p.display_name,p.person_id));person.value=personId||'';
  replacementChoices().catch(error);drawClip();sampleForm.scrollIntoView({block:'nearest'});
}
for(const name of ['start','end']){const field=sampleForm.elements[name], slider=$('clip-'+name);slider.oninput=()=>{field.value=slider.value;sampleForm.elements.confirmed.checked=false;drawClip();};field.oninput=()=>{slider.value=field.value;sampleForm.elements.confirmed.checked=false;drawClip();};}
sampleForm.elements.person.onchange=()=>replacementChoices().catch(error);
$('listen').onclick=()=>{const [a,b]=clipBounds();if(a>=0&&b>a)play(a,b);};
handler('sample-form',async f=>{const [start,end]=clipBounds();const status=$('sample-overlap');try{validateClip(start,end);if(!current?.preview)throw new Error('Die Audio-Vorschau ist nicht mehr verfügbar.');if(end>current.audio_seconds+0.15)throw new Error('Das Ende liegt hinter der Aufnahme.');if(!f.elements.person.value)throw new Error('Bitte ein Sprecherprofil auswählen.');if(!f.elements.confirmed.checked)throw new Error('Bitte bestätigen: Nur diese Stimme ist hörbar.');status.textContent='Probe wird geprüft und gespeichert …';await api(urlJob(current.job_id)+'/samples',{method:'POST',body:{start,end,person_id:f.elements.person.value,confirmed:true,sample_id:f.elements.replacement.value||null}});f.elements.confirmed.checked=false;status.textContent='Stimmprobe gespeichert.';await replacementChoices();}catch(err){status.textContent=err.message;if(err.status===401)error(err);}});
function exportJob(asJson){
  if(!current)return;const labels=current.matches?.confirmed_assignments||{};
  const segments=effective(current).map(s=>({start:s.start,end:s.end,speaker:s.speaker,display_name:labels[s.speaker]?.display_name||null,text:s.text}));
  const body=asJson?JSON.stringify({job_id:current.job_id,segments},null,2):segments.map(s=>`**${fmt(s.start)}–${fmt(s.end)} · ${s.display_name||s.speaker||'Unklar'}:** ${s.text}`).join('\n\n');
  const a=el('a'),url=URL.createObjectURL(new Blob([body],{type:asJson?'application/json':'text/markdown'}));a.href=url;a.download=current.job_id+(asJson?'.json':'.md');a.click();setTimeout(()=>URL.revokeObjectURL(url),500);
}
$('export-md').onclick=()=>exportJob(false);$('export-json').onclick=()=>exportJob(true);
const jobVoicePanel=$('job-voice-template').content.firstElementChild.cloneNode(true);
$('annotations').after(jobVoicePanel);
const jobVoiceForm=$('job-voice-form');
function setJobVoiceBounds(start,end){jobVoiceForm.elements.start.value=start.toFixed(3);jobVoiceForm.elements.end.value=end.toFixed(3);$('job-voice-result').replaceChildren();}
function intervalBounds(f){const start=f.elements.start.valueAsNumber,end=f.elements.end.valueAsNumber;validateClip(start,end,60);return {start,end};}
function noVoiceReferences(target){
  target.replaceChildren(el('p','Kein Abgleich möglich: Es sind keine Referenz-Stimmproben gespeichert. Ein zugeordneter Name allein reicht nicht.'));
  if(user.role==='admin'){const link=el('a','Stimmprobe hinzufügen');link.href='#profiles';target.append(link);}
  else target.append(el('p','Bitte einen Admin, eine Stimmprobe für das Profil zu speichern.'));
}
function renderVoiceMatches(target,result){
  const matches=Object.entries(result.speaker_matches);
  target.replaceChildren(el('p',matches.length?'Unbestätigte Vorschläge – die Ähnlichkeit ist keine Identitätswahrscheinlichkeit.':'Im Zeitintervall wurden keine Sprechersegmente gefunden.'));
  for(const [label,match] of matches){
    const group=el('div');group.append(el('strong',label));
    group.append(el('p',match.segments.map(s=>`${fmt(s.start)}–${fmt(s.end)}`).join(', '),'muted'));
    if(!match.candidates.length)group.append(el('p',match.status==='no_profiles'?'Keine Referenzproben gespeichert.':'Zu wenig verwertbare Sprache ohne überlappende Stimmen.'));
    for(const c of match.candidates)group.append(el('p',`${c.display_name} · Ähnlichkeit ${c.similarity_score}`));
    target.append(group);
  }
}
async function showVoiceMatches(target,path,body){
  const token=epoch;target.textContent='Referenz-Stimmproben werden geprüft …';
  try{
    const profiles=await api('/speakers');if(token!==epoch)return;
    if(!profiles.some(p=>p.sample_count>0)){noVoiceReferences(target);return;}
    target.textContent='Stimmen werden abgeglichen …';
    const result=await api(path,{method:'POST',body});if(token===epoch)renderVoiceMatches(target,result);
  }
  catch(err){if(token===epoch){target.textContent=err.message;if(err.status===401)error(err);}}
}
$('voice-form').elements.file.onchange=e=>{if(voiceURL)URL.revokeObjectURL(voiceURL);const file=e.target.files[0];voiceURL=file?URL.createObjectURL(file):null;if(voiceURL)$('voice-player').src=voiceURL;else{$('voice-player').removeAttribute('src');$('voice-player').load();}};
handler('voice-form',async f=>{intervalBounds(f);const file=f.elements.file.files.length,url=f.elements.url.value.trim();if(Boolean(file)===Boolean(url))throw new Error('Bitte entweder eine Datei oder eine Video-URL angeben.');const data=new FormData(f);if(!file)data.delete('file');await showVoiceMatches($('voice-result'),'/voice-match/interval',data);});
$('job-voice-listen').onclick=()=>{try{const {start,end}=intervalBounds(jobVoiceForm);play(start,end);}catch(err){error(err);}};
handler('job-voice-form',async f=>{if(!current?.preview)return;const bounds=intervalBounds(f);if(bounds.end>current.audio_seconds+.05)throw new Error('Das Ende liegt hinter der Aufnahme.');await showVoiceMatches($('job-voice-result'),urlJob(current.job_id)+'/voice-match',bounds);});
async function listProfiles(){
  const root=$('profile-list');root.replaceChildren();const people=await api('/speakers');
  if(!people.length)root.append(el('p','Noch keine Sprecherprofile. Lege ein Profil bei der Sprecherannotation an.'));
  else if(!people.some(p=>p.sample_count>0))root.append(el('p','Die Profile sind angelegt, aber ohne Stimmproben. Füge pro Stimme einen Ausschnitt mit nur dieser Person hinzu.'));
  for(const p of people){const card=el('article',null,'card');card.append(el('h2',p.display_name),el('p',`${p.sample_count} Stimmproben`),sampleUpload(p.person_id));for(const s of await api('/speakers/'+p.person_id+'/samples')){const row=el('div',null,'row'),audio=el('audio'),del=el('button','Probe entfernen');const path='/speakers/'+p.person_id+'/samples/'+s.sample_id;audio.controls=true;audio.preload='none';audio.src='/api'+path+'/audio';del.onclick=async()=>{if(window.confirm('Diese Stimmprobe löschen?'))try{await api(path,{method:'DELETE'});await listProfiles();}catch(e){error(e);}};row.append(el('span',`${s.seconds.toFixed(1)} s`),audio,del);card.append(row);}root.append(card);}
}
function sampleUpload(person){
  const panel=el('details'),form=el('form',null,'filters'),file=el('input'),start=el('input'),end=el('input'),confirmed=el('input'),save=el('button','Stimmprobe speichern'),status=el('p',null,'muted');
  form.noValidate=true;
  status.setAttribute('role','status'); file.type='file'; file.accept='.wav,.mp3,.mp4,.flac,.m4a,.ogg,.webm'; file.required=true; file.name='file';
  for(const [field,name,value] of [[start,'start','0'],[end,'end','8']]){field.type='number';field.name=name;field.value=value;field.min='0';field.step='0.01';field.required=true;}
  confirmed.type='checkbox';confirmed.required=true;confirmed.name='confirmed';confirmed.value='true';
  for(const [title,input] of [['Audiodatei',file],['Start (s)',start],['Ende (s)',end],['Nur diese Stimme hörbar',confirmed]]){const label=el('label',title,input===confirmed?'check':null);label.append(input);form.append(label);}
  form.append(save);panel.append(el('summary','Stimmprobe direkt hinzufügen'),form,status);
  for(const field of [file,start,end])field.oninput=()=>{confirmed.checked=false;status.textContent='';};
  form.onsubmit=async e=>{ e.preventDefault();save.disabled=true;try{if(!file.files.length)throw new Error('Bitte eine Audiodatei auswählen.');validateClip(start.valueAsNumber,end.valueAsNumber);if(!confirmed.checked)throw new Error('Bitte bestätigen: Nur diese Stimme ist hörbar.');status.textContent='Probe wird geprüft und gespeichert …';await api('/speakers/'+person+'/samples',{method:'POST',body:new FormData(form)});await listProfiles();message('Stimmprobe gespeichert.');}catch(err){status.textContent=err.message;if(err.status===401)error(err);}finally{save.disabled=false;}};
  return panel;
}
async function loadSettings(){
  const s=await api('/admin/backend'),f=$('settings-form');f.reset();f.elements.url.replaceChildren(...s.allowed_urls.map(url=>new Option(url,url)));f.elements.url.value=s.url;$('api-status').textContent=s.configured?'API-Token hinterlegt.':'Kein API-Token hinterlegt.';
}
handler('settings-form',async f=>{const body={url:f.elements.url.value};if(f.elements.clear.checked)body.token='';else if(f.elements.token.value)body.token=f.elements.token.value;await api('/admin/backend',{method:'PUT',body});await loadSettings();message('API-Einstellungen gespeichert.');});
$('api-check').onclick=async()=>{try{const r=await api('/admin/backend/health');$('api-status').textContent='Verbindung: '+r.status;}catch(e){error(e);}};

function show() {
  const token=++epoch; const [requested,id]=location.hash.slice(1).split('/');
  const pages=['home','job','words','voice'];if(user?.role==='admin')pages.push('profiles','settings');
  const page=signedIn&&pages.includes(requested)?requested:signedIn?'home':'login';
  for(const s of ['login','home','job','words','voice','profiles','settings'])$(s).hidden=s!==page;
  document.querySelectorAll('.admin').forEach(n=>{n.hidden=user?.role!=='admin';});
  $('nav').hidden=!signedIn;
  if(page==='home')dashboard(token).catch(error);
  if(page==='words')listWords().catch(error);
  if(page==='job'){$('result').hidden=true;$('sample-form').hidden=true;jobVoicePanel.hidden=true;jobVoiceForm.reset();$('job-voice-result').replaceChildren();$('segments').replaceChildren();$('annotations').replaceChildren();if(id)loadJob(id,token).catch(error);}
  if(page==='settings')loadSettings().catch(error);
  if(page==='profiles')listProfiles().catch(error);
  player.pause();$('voice-player').pause();clipEnd=null;
  if(!signedIn){current=null;player.removeAttribute('src');player.load();$('voice-form').reset();if(voiceURL)URL.revokeObjectURL(voiceURL);voiceURL=null;$('voice-player').removeAttribute('src');$('voice-player').load();$('voice-result').replaceChildren();}
}
handler('login-form',async f=>{user=await api('/login',{method:'POST',body:Object.fromEntries(new FormData(f))});f.reset();signedIn=true;show();});
handler('word-form',async f=>{await api('/words',{method:'POST',body:{term:new FormData(f).get('term')}});f.reset();await listWords();});
for(const id of ['file-search-options','url-search-options'])$(id).append($('search-options').content.cloneNode(true));
function searchOptions(f){const {match,match_start,match_end}=f.elements;if(!match_start.value&&!match_end.value)return {match:match.checked};const start=match_start.valueAsNumber,end=match_end.valueAsNumber;validateClip(start,end,60);return {match:true,match_start:start,match_end:end};}
handler('upload',async f=>{const data=new FormData(f),options=searchOptions(f);data.delete('match_start');data.delete('match_end');for(const [k,v] of Object.entries(options))data.set(k,String(v));data.set('glossary',String(f.elements.glossary.checked));message('Audio wird vorbereitet und hochgeladen …');const job=await api('/jobs',{method:'POST',body:data});message();const hash='#job/'+job.job_id;if(location.hash===hash)show();else location.hash=hash;});
handler('import-form',async f=>{const options=$('upload').elements,search=searchOptions(f);message('Tonspur wird heruntergeladen und vorbereitet …');const job=await api('/jobs/import',{method:'POST',body:{url:f.elements.url.value,language:options.language.value,glossary:options.glossary.checked,...search}});f.reset();message();location.hash='#job/'+job.job_id;});
$('logout').onclick=async()=>{try{await api('/logout',{method:'POST'});signedIn=false;user=null;show();}catch(e){error(e);}};
window.addEventListener('hashchange',()=>{message();show();});
api('/me').then(account=>{user=account;signedIn=true;show();}).catch(e=>{show();if(e.status!==401)error(e);});
