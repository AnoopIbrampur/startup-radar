const $ = (selector, root = document) => root.querySelector(selector);
const shapes = {
  radar:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="m12 12 7-7"/><circle cx="12" cy="12" r="1"/>',
  grid:'<rect x="3" y="3" width="7" height="7" rx="1.3"/><rect x="14" y="3" width="7" height="7" rx="1.3"/><rect x="3" y="14" width="7" height="7" rx="1.3"/><rect x="14" y="14" width="7" height="7" rx="1.3"/>',
  briefcase:'<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M3 12a24 24 0 0 0 18 0m-9 1v2"/>',
  bookmark:'<path d="M6 5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16l-6-4-6 4z"/>',
  mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
  settings:'<circle cx="12" cy="12" r="3"/><path d="m9 3-.7 2.4-2 .9-2.3-.9L2.5 8l1.7 1.8v2.4L2.5 14l1.5 2.6 2.3-.8 2 .9.7 2.3h3l.7-2.3 2-.9 2.3.8 1.5-2.6-1.6-1.8V9.8L18.5 8 17 5.4l-2.3.9-2-.9L12 3z" transform="translate(.9 1)"/>',
  search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  chevron:'<path d="m9 6 6 6-6 6"/>',
  refresh:'<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-1l2 6m-16 0 2 6a7 7 0 0 0 12-1"/>',
  building:'<path d="M3 21h18M5 21V8l7-4v17m0-12h7v12M8 10v1m0 3v1m7-3v1m0 3v1"/>',
  spark:'<path d="m12 2 2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6z"/>',
  trend:'<path d="m3 18 6-6 4 3 7-9m-6 0h6v6"/>',
  pulse:'<path d="M2 12h5l3-6 4 12 3-6h5"/>',
  users:'<circle cx="9" cy="8" r="3"/><path d="M3 19v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2m2-13a3 3 0 0 1 0 6m4 7v-2a4 4 0 0 0-3-4"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8v.1"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  moon:'<path d="M20 15.4A8.7 8.7 0 0 1 8.6 4a8.7 8.7 0 1 0 11.4 11.4z"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
};
const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${shapes[name] || shapes.info}</svg>`;
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ext = (address, label, className = 'inline-source') => {
  try { if (new URL(address).protocol !== 'https:') return ''; } catch { return ''; }
  return `<a class="${className}" href="${esc(address)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
};
const fmt = new Intl.NumberFormat();
const date = value => {
  if (!value) return '—';
  const parsed = new Date(value.length === 10 ? value + 'T12:00:00' : value);
  return Number.isNaN(+parsed) ? '—' : new Intl.DateTimeFormat(undefined,{month:'short', day:'numeric', year:'numeric'}).format(parsed);
};
const stamp = value => value ? new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}).format(new Date(value)) : 'Never';
const pages = {radar:'Overview',roles:'Open roles',saved:'Watchlist',outreach:'Outreach',settings:'Settings',sources:'Data sources',signals:'Signal feed'};
const labels = {funding:'Funding report',founder:'Founder hiring',community:'Community hiring'};
const pageSize = 8;
const state = {page:'radar', filter:'all', query:'', sort:'fit', roleFilter:'all', rolePage:0, companyPage:0, signalFilter:"all", data:null, token:null, selected:null, settings:null, jobs:null, drafts:null, navigation:0};
const main = $('#main'), detail = $('#detail'), review = $('#review');
let notifyTimer, refreshTimer;
const themeToggle = $('#theme-toggle');
function applyTheme(theme) {
  document.documentElement.dataset.theme=theme;
  const dark=theme==='dark';
  themeToggle.setAttribute('aria-pressed',String(dark));
  themeToggle.title=dark?'Switch to light mode':'Switch to dark mode';
  themeToggle.innerHTML=icon(dark?'sun':'moon');
}
let theme='dark';
try { if(localStorage.getItem('startup-radar-theme')==='light') theme='light'; } catch {}
applyTheme(theme);
themeToggle.addEventListener('click',()=>{
  theme=document.documentElement.dataset.theme==='dark'?'light':'dark';
  applyTheme(theme);
  try { localStorage.setItem('startup-radar-theme',theme); } catch {}
});
for (const element of document.querySelectorAll('[data-icon]')) element.innerHTML = icon(element.dataset.icon);
for (const element of document.querySelectorAll('[data-page]')) element.setAttribute('aria-label',pages[element.dataset.page]);

async function api(path, data) {
  const bypassCache = {cache:'no-store'};
  const options = data === undefined ? bypassCache : {method:'POST', headers:{'Content-Type':'application/json','X-Radar-Token':state.token},body:JSON.stringify(data),...bypassCache};
  const response = await fetch('/api/' + path,options);
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Request failed.');
  return result;
}
const btn = (name, content, cls = '', attrs = '') => `<button type="button" class="button ${cls}" data-action="${name}" ${attrs}>${content}</button>`;
const attr = (name, value) => `data-${name}="${esc(value)}"`;
function identify(name) {
  return String(name).trim().split(/\s+/).slice(0,2).map(word => word[0]).join('').toUpperCase();
}
function companyLogo(name) {
  let sum = [...name].reduce((total,char)=> total+char.charCodeAt(0),0);
  const initials = identify(name);
  return `<span class="company-logo c${sum % 6}" aria-hidden="true">${esc(initials.length === 1 ? name.slice(0,2).toUpperCase() : initials)}</span>`;
}
function score(points) {
  const tone = points >= 76 ? 'strong' : points >= 49 ? '' : 'neutral';
  return `<span class="score ${tone}">${points}</span>`;
}
function badge(text) {
  const cls = /funding|Early-career/.test(text) ? 'funding' : /founder|community/i.test(text) ? 'founder' : /technical openings|preferred location/i.test(text) ? 'growth' : '';
  return `<span class="badge ${cls}">${esc(text)}</span>`;
}
const heading = (title, description, action='') => `<div class="section-header"><div><h1>${esc(title)}</h1><p>${esc(description)}</p></div>${action}</div>`;
const empty = (title, message, action='') => `<div class="empty"><strong>${esc(title)}</strong>${esc(message)}${action ? '<br>'+action : ''}</div>`;
function updateChrome() {
  const {profileName,metrics}=state.data;
  updateRefreshChrome(state.data);
  $('#sidebar-name').textContent=profileName;
  $('#initials').textContent=identify(profileName);
  $('#saved-count').textContent=metrics.saved;
  $('#saved-count').hidden=!metrics.saved;
}
function updateRefreshChrome({run,syncing,lastSuccess}) {
  const label=syncing?'Refreshing feeds':lastSuccess?'Updated '+stamp(lastSuccess):'Awaiting first refresh';
  $('#sidebar-sync').textContent=label;
  const dashboardLabel=$('#dashboard-refresh');
  if(dashboardLabel) dashboardLabel.textContent=label;
  $('.source-indicator').classList.toggle('warn',!run?.success || Boolean(run?.failed));
  const refresh=$('#refresh');
  refresh.disabled=syncing;
  refresh.classList.toggle('spin',syncing);
  refresh.innerHTML=icon('refresh')+(syncing?'Refreshing…':'Refresh radar');
}
function metrics() {
  const data=state.data.metrics;
  const entries=[
    ['tracked','Companies tracked','Across monitored sources','building','indigo','radar','all'],
    ['matches','High-fit roles','Role score of 65 or higher','spark','mint','roles','high'],
    ['funding','Recently funded','Reports from the last 180 days','trend','blue','radar','funding'],
    ['saved','On your watchlist','Saved for follow-up','bookmark','amber','saved','all'],
  ];
  return `<div class="metrics">${entries.map(([key,label,sub,glyph,tone,page,filter])=>
  `<button type="button" class="metric" data-action="metric" ${attr('target',page)} ${attr('value',filter)}>
    <span class="metric-icon tone-${tone}">${icon(glyph)}</span><span><span class="metric-label">${label}</span><strong class="metric-value">${fmt.format(data[key])}</strong><small>${sub}</small></span></button>`).join('')}</div>`;
}
function feedEntry(item) {
  const [glyph,tone]=item.kind==='funding'?['trend','mint']:item.kind==='founder'?['users','indigo']:['briefcase','blue'];
  return `<li class="feed-entry"><span class="feed-icon tone-${tone}">${icon(glyph)}</span><div>
    <strong>${esc(item.companyName)}</strong>
    <div class="role-small">${esc(item.title)}</div>
    <div class="role-small">${esc(labels[item.kind])} · ${date(item.date)}</div>
    ${ext(item.url,'Source')}
  </div></li>`;
}
function feed() {
  const list=state.data.signals.filter(s=>state.filter==='funding' ? s.kind==='funding' : true).slice(0,4);
  return `<div class="right-stack"><section class="panel">
  <header class="panel-title"><div><h2>Signal feed</h2><p>Funding and public hiring activity</p></div><span class="sub-tag">LATEST</span></header>
  ${list.length?`<ul class="feed-list">${list.map(feedEntry).join('')}</ul>`:empty('No recent signals','Funding reports and community hiring posts appear after a successful refresh.')}
  <a class="feed-footer" href="#signals">View signal feed</a></section>
  <section class="method-card"><h3>${icon('info')} How fit is scored</h3><p>Role alignment, seniority, skills, location, and public hiring evidence contribute to each score. Open a company for the breakdown.</p></section></div>`;
}
function currentCompanyRows() {
  const term=state.query.trim().toLowerCase();
  return state.data.companies.filter(c=>{
    if (state.page==='saved' && !c.saved) return false;
    if (state.filter==='funding'&&!c.tags.includes('Funding report')) return false;
    if (state.filter==='founder'&&!c.tags.includes('Founder hiring')) return false;
    if (state.filter==='growth'&&!(c.growth>0)) return false;
    if (state.filter==='high'&&c.score<65) return false;
    return !term || [c.name,c.domain,c.top?.title,c.top?.location,...c.tags].join(' ').toLowerCase().includes(term);
  }).sort((a,b)=> state.sort==='name' ? a.name.localeCompare(b.name) : state.sort==='roles' ? b.jobCount-a.jobCount || b.score-a.score : state.sort==='funding-date' ? (b.fundingDate||'').localeCompare(a.fundingDate||'') || b.score-a.score : b.score-a.score || a.name.localeCompare(b.name));
}
function filters(items, action, active) {
  const labels={'company-filter':'Company filters','role-filter':'Role filters','signal-filter':'Signal filters'};
  return `<div class="segments" role="group" aria-label="${labels[action]}">
  ${items.map(([key,label])=>`<button type="button" class="filter" data-action="${action}" ${attr('value',key)} aria-pressed="${key===active}">${label}</button>`).join('')}</div>`;
}
function paging(total, index, action, size=pageSize) {
  const start = index*size;
  if(!total) return '';
  return `<div class="table-foot"><span>${start+1}–${Math.min(total,start+size)} of ${fmt.format(total)}</span>
   <div class="pagination">${btn(action,'Previous','subtle',`${attr('value',index-1)} ${index===0?'disabled':''}`)}
   ${btn(action,'Next','subtle',`${attr('value',index+1)} ${start+size>=total?'disabled':''}`)}</div></div>`;
}
function watchButton(c) {
  return `<button type="button" class="icon-action" data-action="save" ${attr('company',c.id)} ${attr('value',c.saved?'remove':'add')} aria-pressed="${Boolean(c.saved)}" aria-label="${c.saved?'Remove '+esc(c.name)+' from':'Add '+esc(c.name)+' to'} watchlist" title="Watchlist">${icon('bookmark')}</button>`;
}
function companyRows() {
  const all=currentCompanyRows();
  state.companyPage=Math.max(0,Math.min(state.companyPage,Math.ceil(all.length/pageSize)-1));
  const rows=all.slice(state.companyPage*pageSize,(state.companyPage+1)*pageSize);
  if(!rows.length && state.filter==='funding' && state.page==='radar') {
    return state.query.trim()
      ? empty('No funded companies match your search','Clear the search to see the funding announcements already captured.',btn('clear-search','Clear search','soft'))
      : empty('No funding rounds captured in the last 180 days','Check the funding feeds in Data sources.','<a href="#sources" class="button soft">Data sources</a>');
  }
  if(!rows.length) return empty(state.page==='saved' && !state.data.metrics.saved?'Your watchlist is empty':'No companies match',state.page==='saved'&&!state.data.metrics.saved?'Save a company from the radar to revisit its roles and signals here.':'Try a different filter or check source status.',state.page==='saved'?'<a href="#radar" class="button soft">Explore companies</a>':'');
  return `<div class="table-wrap"><table class="company-table"><thead><tr><th scope="col">Company</th><th scope="col">${state.filter==='funding'?'Funding announcement':'Top role'}</th><th scope="col">Signals</th><th scope="col">Fit</th><th scope="col"><span class="visually-hidden">Watchlist</span></th></tr></thead><tbody>
   ${rows.map(c=>`<tr><td><button type="button" class="company-button" data-action="company" ${attr('company',c.id)}>${companyLogo(c.name)}<span><strong>${esc(c.name)}</strong><small>${esc(c.domain || 'Website unverified')}</small></span></button></td>
   <td>${state.filter==='funding'?`${ext(c.fundingUrl,c.fundingTitle)}<span class="role-small">${date(c.fundingDate)}${c.jobCount?' · '+c.jobCount+' open technical roles':''}</span>`:
     c.top?`${esc(c.top.title)}<span class="role-small">${esc(c.top.location.split(' · ')[0] || 'Location unspecified')}</span>`:'<span class="role-small">No verified posting</span>'}</td>
   <td><div class="badges">${[...c.tags].sort((a,b)=>Number(/funding|founder|community|^\+/i.test(b))-Number(/funding|founder|community|^\+/i.test(a))).slice(0,2).map(badge).join('') || (c.jobCount ? badge(c.jobCount+' technical roles') : '')}</div></td>
   <td>${score(c.score)}</td><td>${watchButton(c)}</td></tr>`).join('')}</tbody></table></div>${paging(all.length,state.companyPage,'company-page')}`;
}
function rankings() {
  return `<section class="panel" id="rankings" tabindex="-1">${state.page==='radar'?'<header class="panel-title"><div><h2>Startup rankings</h2><p>Ranked by your candidate profile and hiring signals</p></div></header>':''}
  <div class="filters">${filters([['all','All companies'],['high','High fit'],['funding','Funded'],['founder','Founder-led'],['growth','Growing']],'company-filter',state.filter)}
  <span class="grow"></span><select id="company-sort" aria-label="Sort companies"><option value="fit" ${state.sort==='fit'?'selected':''}>Highest fit</option>${state.filter==='funding'?`<option value="funding-date" ${state.sort==='funding-date'?'selected':''}>Newest funding</option>`:''}<option value="roles" ${state.sort==='roles'?'selected':''}>Most open roles</option><option value="name" ${state.sort==='name'?'selected':''}>Company name</option></select></div>
  <div id="company-results" aria-live="polite">${companyRows()}</div></section>`;
}
function dashboard() {
  return `<section class="hero" aria-labelledby="hero-title"><div class="hero-copy">
    <h1 id="hero-title">Your startup radar</h1><p>See who’s hiring, who’s raised funding, and where your experience fits.</p>
    <div class="hero-actions">${btn('jump','Explore companies','pale')}<div class="refresh-line"><span id="dashboard-refresh" role="status"></span><a href="#sources">Data sources</a></div></div>
  </div><div class="radar-art" aria-hidden="true"><div class="radar-dial">${'<i class="blip"></i>'.repeat(5)}</div></div></section>
  ${metrics()}<div class="columns">${rankings()}${feed()}</div>`;
}
function matchingJobs() {
  const term=state.query.trim().toLowerCase();
  return (state.jobs||[]).filter(j=>{
    let valid=state.roleFilter==='all'
      || (state.roleFilter==='high' && j.score>=65)
      || (state.roleFilter==='early' && /^early-career|^\d+\+/.test(j.level.toLowerCase()) && j.factors[1].points>0)
      || (state.roleFilter==='preferred' && /Preferred location|Secondary location/.test(j.region))
      || (state.roleFilter==='remote' && j.region.startsWith('Remote'));
    return valid && (!term || [j.title,j.location,j.companyName,...j.skills].join(' ').toLowerCase().includes(term));
  }).sort((a,b)=>b.score-a.score || a.title.localeCompare(b.title));
}
function roleRows() {
  const all=matchingJobs();
  const size=12;
  state.rolePage=Math.max(0,Math.min(state.rolePage,Math.ceil(all.length/size)-1));
  const rows=all.slice(state.rolePage*size,(state.rolePage+1)*size);
  if(!rows.length) return empty('No matching roles','Try a broader filter or refresh public sources.');
  return `<div class="table-wrap"><table class="company-table role-table"><thead><tr><th scope="col">Role</th><th scope="col">Location</th><th scope="col">Experience</th><th scope="col">Fit</th><th scope="col">Source</th></tr></thead><tbody>
  ${rows.map(j=>`<tr><td><button type="button" class="company-button" data-action="company" ${attr('company',j.company)} ${attr('job',j.id)}>${companyLogo(j.companyName)}<span><strong>${esc(j.title)}</strong><small>${esc(j.companyName)}</small></span></button></td>
  <td>${esc(j.location || 'Unspecified')}</td><td>${badge(j.level)}${j.visa==='Restriction language'?'<div class="role-small warn-text">Sponsorship restriction language</div>':''}</td><td>${score(j.score)}</td><td>${ext(j.url,'Posting')}</td></tr>`).join('')}
  </tbody></table></div>${paging(all.length,state.rolePage,'role-page',size)}`;
}
function roles() {
  return heading('Open roles','Technical roles from public careers boards, ranked for your profile.')+
    `<section class="panel roles-panel"><div class="filters">${filters([['all','All technical roles'],['high','High fit'],['early','Early career'],['preferred','Preferred locations'],['remote','Remote']],'role-filter',state.roleFilter)}</div><div id="role-results" aria-live="polite">${roleRows()}</div></section>`;
}
function signals() {
  const list=state.data.signals.filter(s=>state.signalFilter==='all'||s.kind===state.signalFilter);
  return heading('Signal feed','Recent funding coverage and public hiring posts.')+`<div class="panel">
  <div class="filters label-gap">${filters([['all','All signals'],['funding','Funding'],['founder','Founder hiring'],['community','Community hiring']],'signal-filter',state.signalFilter)}</div>
  ${list.length?`<ul class="feed-list">${list.map(feedEntry).join('')}</ul>`:empty('No recent signals','Check the data sources or refresh the radar.')}</div>`;
}
const field = (caption,key,val, options='') => `<label>${caption}<input name="${key}" value="${esc(val)}" ${options}></label>`;
const area = (caption,key,val, rows=3) => `<label>${caption}<textarea name="${key}" rows="${rows}">${esc(val)}</textarea></label>`;
const titled = (title,sub) => `<h2>${esc(title)}</h2><p class="help">${esc(sub)}</p>`;
function settings() {
  const {profile:p,gmail:g}=state.settings;
  const gmailNote=new URLSearchParams(location.search).get('gmail');
  return heading('Settings','Edit the candidate profile that drives matching and outreach.')+
    `<div class="settings-layout"><section class="panel content-panel">
    ${titled('Candidate profile','Changes apply to the next ranking calculation.')}
    <form class="form" data-form="profile">
     <div class="field-row">${field('Name','name',p.name,'required maxlength="160"')}${field('University','university',p.university)}</div>
     <div class="field-row">${field('Graduation','graduation',p.graduation)}${field('GPA','gpa',p.gpa)}</div>
     ${field('Academic background','education',p.education)}
     ${field('Portfolio URL','portfolio',p.portfolio,'type="url"')}
     ${area('Experience','experience',p.experience)}
     ${area('Skills · one per line','skills',p.skills.join('\n'),6)}
     ${area('Independent projects · one per line','projects',p.projects.join('\n'))}
     ${area('Target roles · one per line','roles',p.roles.join('\n'),8)}
     ${area('Work authorization','workAuthorization',p.workAuthorization)}
     <div class="field-row">${field('Preferred location','preferredLocation',p.preferredLocation)}${field('Secondary location','secondaryLocation',p.secondaryLocation)}</div>
     ${field('Target maximum years of experience','maxYears',p.maxYears,'type="number" min="0" max="30" required')}
     <label class="check"><input type="checkbox" name="otherUS" ${p.otherUS?'checked':''}> Open to other US locations</label>
     <label class="check"><input type="checkbox" name="remote" ${p.remote?'checked':''}> Open to remote roles</label>
     <button class="button primary" type="submit">Save profile</button>
    </form></section><div class="right-stack"><section class="panel content-panel">
     ${titled('Gmail',g.connected?'Connected as '+g.address+' for approved outreach.':g.configured?'Connect Gmail to send after reviewing a draft.':'Direct sending requires Gmail OAuth credentials. You can open saved drafts in Gmail and send them there manually.')}
     ${gmailNote?`<p class="help" role="status">${esc({connected:'Gmail connected.',expired:'Connection request expired.',denied:'Gmail permission was declined.',failed:'Gmail authorization could not be completed.'}[gmailNote] || '')}</p>`:''}
     ${g.connected?btn('disconnect','Disconnect'):g.configured?btn('connect',icon('mail')+'Connect Gmail','primary'):'<p class="small-text">See the README for the OAuth callback URL and setup.</p>'}
     </section><section class="panel content-panel">${titled('Public data sources','Manage careers boards and inspect the last refresh for each source.')}<a href="#sources" class="button soft">Data sources</a></section></div></div>`;
}
function sources() {
  const {sources:runsSources,runs}=state.settings;
  return heading('Data sources','Funding and hiring sources refresh every three hours while the app is running. Failed reads retain the last successful snapshot.')+
  `<div class="settings-layout"><section class="panel content-panel"><h2>Source health</h2>
  <ul class="data-list">${runsSources.map(s=>`<li><strong>${s.url ? ext(s.url,s.label,'text-link') : esc(s.label)}</strong>
   <small>${s.checked ? 'Checked '+stamp(s.checked) : 'Waiting for first refresh'}${s.success ? ' · '+fmt.format(s.count)+' records' : ''}</small>
   ${s.error?`<small class="warn-text">Last check failed · ${esc(s.error)}${s.success?' · Last success '+stamp(s.success):''}</small>`:''}</li>`).join('')}</ul></section>
   <div class="right-stack"><section class="panel content-panel">${titled('Add a careers board','Enter the slug from the company’s public jobs URL.')}
   <form class="form" data-form="board">${field('Company name','name','','required')}${field('Company domain','domain','','required placeholder="example.com"')}
   <label>Provider<select name="provider"><option value="ashby">Ashby</option><option value="greenhouse">Greenhouse</option><option value="lever">Lever</option></select></label>
   ${field('Public board slug','slug','','required')}<button type="submit" class="button primary">Add board</button></form>
   </section><section class="panel content-panel"><h2>Refresh history</h2><ul class="data-list">${runs.slice(0,15).map(r=>`<li><strong>${stamp(r.finished)}</strong><small>${r.success} successful · ${r.failed} failed</small></li>`).join('')||'<li>Refresh history will appear here.</li>'}</ul></section></div></div>`;
}
function outreach() {
  const {drafts,gmail}=state.drafts;
  const statusNames={draft:'Draft',sent:'Sent',sending:'Check Gmail Sent',uncertain:'Delivery unconfirmed'};
  return heading('Outreach','Review and personalize your emails before sending.',`<a href="#settings" class="button ${gmail.connected?'soft':''}">${icon('mail')}${gmail.connected?'Gmail connected':'Gmail settings'}</a>`)+
  `<section class="panel"><header class="panel-title"><div><h2>Outreach queue</h2><p>${drafts.filter(d=>d.status==='draft').length} editable</p></div></header>
  ${drafts.map(d=>`<article class="draft-card">${companyLogo(d.companyName)}<div><strong>${esc(d.subject)}</strong><p>${esc(d.companyName)}${d.recipient?' · '+esc(d.recipient):''}</p><small>${stamp(d.sent||d.updated)}${d.error?' · '+esc(d.error):''}</small></div>
    ${badge(statusNames[d.status]||d.status)}${btn('edit-draft',d.status==='draft'?'Review':'View','',attr('value',d.id))}</article>`).join('') || empty('No outreach drafts yet','Open a company on the radar to write a personalized introduction.','<a class="button soft" href="#radar">Explore companies</a>')}</section>`;
}
async function render() {
  if(!state.data) return;
  const page=state.page, navigation=++state.navigation;
  $('#crumb').textContent=pages[page];
  for(const link of document.querySelectorAll('nav a')) {
    const active=link.dataset.page===page || (page==='sources' && link.dataset.page==='settings');
    link.toggleAttribute('aria-current',active);
    if(active) link.setAttribute('aria-current','page');
  }
  updateChrome();
  if(page==='roles'&&!state.jobs || ['settings','sources'].includes(page)&&!state.settings || page==='outreach'&&!state.drafts) {
    main.innerHTML='<p class="placeholder" role="status">Loading…</p>';
  }
  try {
    if(page==='roles'&&!state.jobs) state.jobs=(await api('roles')).jobs;
    if(['settings','sources'].includes(page)&&!state.settings) state.settings=await api('settings');
    if(page==='outreach'&&!state.drafts) state.drafts=await api('drafts');
    if(navigation!==state.navigation) return;
    main.innerHTML=page==='radar'?dashboard():page==='roles'?roles():page==='saved'?heading('Watchlist','Keep promising startups and their hiring history in one place.')+rankings():
      page==='outreach'?outreach():page==='settings'?settings():page==='sources'?sources():signals();
    updateRefreshChrome(state.data);
  } catch(error) {
    if(navigation===state.navigation) main.innerHTML=empty('This view could not load',error.message,btn('reload','Try again','soft'));
  }
}
function hashPage() {
  const page=location.hash.slice(1);
  return Object.hasOwn(pages,page)?page:'radar';
}
function navigate(page) {
  if(state.page===page) render();
  else location.hash=page;
}
const dialogHead = (title,sub='')=>`<header class="dialog-head"><div><h2>${esc(title)}</h2>${sub?'<p>'+esc(sub)+'</p>':''}</div>${btn('close',icon('close'),'icon-only subtle','aria-label="Close dialog"')}</header>`;
function factor(f) {
  return `<div class="score-line"><span><strong>${esc(f.label)}</strong>${f.detail?'<small>'+esc(f.detail)+'</small>':''}</span><span>${f.points>0?'+':''}${f.points}</span></div>`;
}
function roleDetail(j, selected) {
  return `<details class="role-detail" ${j.id===selected?'open':''}><summary>${esc(j.title)} · ${j.score}</summary>
   <p>${esc(j.location || 'Location unspecified')} · First seen ${date(j.first_seen)}${j.published?' · Published '+date(j.published):''}</p>
   ${j.factors.map(factor).join('')}
   ${j.visaQuote?`<p>Posting language “${esc(j.visaQuote)}”</p>`:''}
   <p>${ext(j.url,'Open original listing')}</p></details>`;
}
const compactSheet=matchMedia('(max-width: 710px)');
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
let sheetOffset=0, sheetFrame=0, sheetTarget=0, drag=null;

function placeSheet(offset) {
  sheetOffset=offset;
  detail.style.setProperty('--sheet-offset',`${offset}px`);
}
function settleSheet(target, velocity=0) {
  cancelAnimationFrame(sheetFrame);
  sheetTarget=target;
  const start=sheetOffset-target;
  const rate=2*Math.PI/0.31;
  const spring=velocity+rate*start;
  const began=performance.now();
  function step(frame) {
    const t=(frame-began)/1000;
    const remaining=(start+spring*t)*Math.exp(-rate*t);
    placeSheet(target+remaining);
    if(Math.abs(remaining)>0.5 && t<0.5) sheetFrame=requestAnimationFrame(step);
    else if(target>0) detail.close();
    else placeSheet(0);
  }
  sheetFrame=requestAnimationFrame(step);
}
function closeDialog(dialog) {
  if(dialog===detail&&compactSheet.matches&&!reducedMotion.matches) settleSheet(detail.offsetHeight+16);
  else dialog.close();
}
detail.addEventListener('pointerdown',event=>{
  if(!event.target.closest('.sheet-handle')||!compactSheet.matches||reducedMotion.matches||!event.isPrimary||event.button!==0) return;
  cancelAnimationFrame(sheetFrame);
  detail.setPointerCapture(event.pointerId);
  drag={id:event.pointerId,startY:event.clientY,offset:sheetOffset,target:sheetTarget,active:false,samples:[[event.clientY,event.timeStamp]]};
});
detail.addEventListener('pointermove',event=>{
  if(drag?.id!==event.pointerId) return;
  const delta=event.clientY-drag.startY;
  if(!drag.active&&Math.abs(delta)<8) return;
  drag.active=true;
  drag.samples.push([event.clientY,event.timeStamp]);
  drag.samples=drag.samples.filter(([,time])=>time>=event.timeStamp-90);
  const offset=drag.offset+delta;
  placeSheet(offset>=0?offset:offset*0.35/(1+Math.abs(offset)/90));
});
function finishDrag(event) {
  if(drag?.id!==event.pointerId) return;
  const [previousY,previousTime]=drag.samples[0];
  const elapsed=event.timeStamp-previousTime;
  const velocity=elapsed>0?(event.clientY-previousY)*1000/elapsed:0;
  const projected=sheetOffset+Math.max(-1000,Math.min(1000,velocity))*0.12;
  const shouldClose=drag.active?projected>Math.min(128,detail.offsetHeight/3):drag.target>0;
  drag=null;
  if(detail.hasPointerCapture(event.pointerId)) detail.releasePointerCapture(event.pointerId);
  if(event.type==='pointerup') settleSheet(shouldClose?detail.offsetHeight+16:0,velocity);
  else settleSheet(0);
}
detail.addEventListener('pointerup',finishDrag);
detail.addEventListener('pointercancel',finishDrag);
detail.addEventListener('lostpointercapture',finishDrag);
detail.addEventListener('close',()=>{
  cancelAnimationFrame(sheetFrame);
  placeSheet(0);
  sheetTarget=0;
  drag=null;
});
for(const preference of [compactSheet,reducedMotion]) {
  preference.addEventListener('change',()=>{
    cancelAnimationFrame(sheetFrame);
    if(drag&&detail.hasPointerCapture(drag.id)) detail.releasePointerCapture(drag.id);
    drag=null;
    sheetTarget=0;
    placeSheet(0);
  });
}

function showDialog(dialog, markup) {
  const restoreFocus=dialog.open&&dialog.contains(document.activeElement);
  const handle=dialog===detail?'<div class="sheet-handle" aria-hidden="true"></div>':'';
  dialog.innerHTML=handle+markup;
  const heading=$('h2',dialog);
  heading.id=dialog.id+'-title';
  dialog.setAttribute('aria-labelledby',heading.id);
  if(!dialog.open) {
    dialog.showModal();
    if(dialog===detail&&compactSheet.matches&&!reducedMotion.matches) {
      placeSheet(40);
      settleSheet(0);
    }
  } else if(restoreFocus) $('[data-action="close"]',dialog).focus({preventScroll:true});
}
async function showCompany(companyId, jobId='') {
  state.selected=companyId;
  showDialog(detail,dialogHead('Company')+'<p class="placeholder" role="status">Loading hiring history…</p>');
  try {
    const c=await api('company/'+encodeURIComponent(companyId));
    if(state.selected!==companyId || !detail.open) return;
    const recent=c.signals.map(s=>`<details class="signal-detail"><summary>${esc(labels[s.kind])} · ${date(s.date)} · ${esc(s.title)}</summary><p>${esc(s.detail)}</p>${ext(s.url,'Open evidence')}</details>`).join('');
    const contacts=c.contacts.map(p=>`<li><strong>${esc(p.name)}</strong> ${p.role?'· '+esc(p.role):''}<small>${p.email?esc(p.email)+' · ':''}${ext(p.url,'Public source')}</small>
     ${btn('compose',icon('mail')+'Draft email','soft',`${attr('company',c.id)} ${attr('contact',p.id)}`)}</li>`).join('');
    const closed=c.closed.map(j=>`<li>${ext(j.url,j.title)}<small>First seen ${date(j.first_seen)} · Removed from board ${date(j.closed)}</small></li>`).join('');
    const ordered=[...c.jobs].sort((a,b)=>(b.id===jobId)-(a.id===jobId)||b.score-a.score);
    showDialog(detail,dialogHead(c.name,c.domain || 'Company website unverified')+`<div class="dialog-body">
    <div class="actions">${c.domain?ext('https://'+c.domain,'Company site','button'):''}${watchButton(c)}${btn('compose',icon('mail')+'Draft outreach','primary',`${attr('company',c.id)} ${attr('job',jobId)}`)}</div>
    ${c.sourceWarnings.length?`<p class="small-text warn-text">Some careers data may be stale. ${esc(c.sourceWarnings.join(' · '))}</p>`:''}
    <section><h3>Company fit ${score(c.score)}</h3><p class="small-text">Best current role fit plus recent evidence, capped at 100.</p>
    ${factor({label:'Best current role',points:c.top?.score||0,detail:c.top?.title||'No public board role captured'})}${c.bonuses.filter(b=>b.points).map(factor).join('')}</section>
    <section><h3>Current roles · ${c.jobs.length}</h3>${ordered.map(j=>roleDetail(j,jobId)).join('')||'<p class="small-text">No technical role has been captured from a careers board.</p>'}</section>
    <section><h3>Public signals</h3>${recent||'<p class="small-text">No public hiring or funding evidence captured for this company yet.</p>'}
    <details class="label-gap"><summary>Add source-backed evidence</summary>
    <form class="form label-gap" data-form="evidence" ${attr('company',c.id)}>
      <label>Type<select name="kind"><option value="funding">Funding report</option><option value="founder">Founder hiring</option><option value="community">Community hiring</option></select></label>
      ${field('Title','title','','required')}${field('Date','date','','required type="date"')}${field('Source URL','url','','required type="url"')}${area('Notes','detail','')}
      <button type="submit" class="button soft">Save evidence</button>
    </form></details></section>
    <section><h3>Public contacts</h3>${contacts?`<ul class="data-list">${contacts}</ul>`:'<p class="small-text">No contacts saved. Use a company page or a public hiring post to verify a recipient.</p>'}
    <details class="label-gap"><summary>Add a contact</summary><form class="form label-gap" data-form="contact" ${attr('company',c.id)}>
     ${field('Name','name','','required')}${field('Role','role','')}${field('Email','email','','type="email"')}${field('Public source URL','url','','required type="url"')}
     <button type="submit" class="button soft">Save contact</button></form></details></section>
    <section><h3>Hiring history</h3>
    <p class="small-text">${c.growth===null?'A growth comparison needs successful snapshots at least 7 days apart.':`${c.growth>0?'+':''}${c.growth} technical openings compared with ${date(c.baseline)}.`}</p>
    ${c.trend.length?`<ul class="data-list trend">${c.trend.slice(-12).reverse().map(s=>`<li><span>${date(s.day)}</span><strong>${s.technical} technical · ${s.jobs} total</strong></li>`).join('')}</ul>`:''}
    ${closed?`<details><summary>Removed listings</summary><ul class="data-list">${closed}</ul></details>`:''}</section>
    </div>`);
    if(jobId) $('.role-detail[open]',detail)?.scrollIntoView({block:'center'});
    detail.company=c;
  } catch(error) {
    showDialog(detail,dialogHead('Company')+empty('Company could not load',error.message));
  }
}
function draftFields(d,gmail) {
  if(d.status&&d.status!=='draft') {
    return `<p class="small-text">${d.status==='sent'?'Sent '+stamp(d.sent):esc(d.error || 'Delivery state requires checking Gmail Sent.')}</p>
      <p class="small-text">To ${esc(d.recipient)}</p><pre class="preview-mail">${esc(d.body)}</pre>`;
  }
  return `<form class="form" data-form="draft" ${attr('company',d.company)} ${d.id?attr('id',d.id):''}>
  ${field('Recipient','recipient',d.recipient,'type="email" maxlength="254"')}${field('Subject','subject',d.subject,'required maxlength="180"')}
  ${area('Message','body',d.body,11)}
  <div class="actions"><button class="button soft" type="submit" value="save">Save draft</button>
     <button class="button primary" type="submit" value="${gmail.connected?'approve':'gmail'}">${gmail.connected?'Review and approve':'Review for Gmail'}</button></div>
  </form>`;
}
async function compose(companyId,jobId='',contactId='') {
  const [company,settingsData]=await Promise.all([api('company/'+encodeURIComponent(companyId)),api('settings')]);
  const p=settingsData.profile;
  const role=company.jobs.find(j=>j.id===jobId)||company.top;
  const person=company.contacts.find(c=>String(c.id)===contactId);
  const project=p.projects[0];
  const skills=(role?.skills?.length?role.skills:p.skills).slice(0,3);
  const experience=p.experience.split(/(?<=[.!?])\s+|\n+/)
    .map(line=>line.trim()).find(line=> line.length>25 && skills.some(skill=>skill.length>2 && line.toLowerCase().includes(skill.toLowerCase())));
  const overlap=skills.length ? 'My experience includes '+new Intl.ListFormat('en').format(skills)+'.' : '';
  const connection=experience ? 'One example from my background: '+experience : project ? 'One of my independent projects is '+project+'.' : '';
  const evidence=role?`I saw the ${role.title} opening (${role.url}).`:company.recent[0]?`I came across this update from your team: ${company.recent[0].title} (${company.recent[0].url}).`:`I’m reaching out about technical opportunities at ${company.name}.`;
  const body=[`Hi ${person?.name?.split(' ')[0] || company.name+' team'},`,'',evidence,
    `I'm ${p.name}${p.university?', with a background at '+p.university:''}. ${overlap} ${connection}`.trim(),
    '',`Would you be open to a brief conversation about ${role?'the role':'engineering opportunities on your team'}?`,'',`Thanks,\n${p.name}${p.portfolio?'\n'+p.portfolio:''}`].join('\n');
  if(detail.open) detail.close();
  showDialog(review,dialogHead('Draft outreach',company.name)+`<div class="dialog-body">${draftFields({company:company.id,recipient:person?.email||'',subject:role?`${role.title} at ${company.name}`:`Technical opportunities at ${company.name}`,body},settingsData.gmail)}</div>`);
}
function gmailReview(d,manual) {
  const address='https://mail.google.com/mail/?view=cm&fs=1&'+new URLSearchParams({to:d.recipient,su:d.subject,body:d.body});
  showDialog(review,dialogHead(manual?'Review in Gmail':'Approve this email',d.subject)+`<div class="dialog-body">
  <p class="small-text"><strong>To</strong> ${esc(d.recipient)}</p><pre class="preview-mail">${esc(d.body)}</pre>
  <p class="small-text">${manual?'Gmail opens a compose window. Use its Send button to send the message. Startup Radar keeps this item as a draft.':'This sends the exact message shown through your connected Gmail account.'}</p>
  <div class="actions">${btn('edit-draft','Back to draft','',attr('value',d.id))}
    ${manual?ext(address,'Open Gmail compose','button primary'):btn('send',icon('mail')+'Approve and send','primary',`${attr('value',d.id)} ${attr('key',d.contentKey)}`)}</div></div>`);
}
function updateResults() {
  if($('#company-results')) $('#company-results').innerHTML=companyRows();
  if($('#role-results')) $('#role-results').innerHTML=roleRows();
}
async function refreshDashboard() {
  state.data=await api('dashboard');
  updateChrome();
}
async function checkRefresh(notify=false, attempt=0) {
  try {
    const status=await api('status');
    updateRefreshChrome(status);
    if (status.syncing || (notify && attempt===0)) {
      refreshTimer=setTimeout(()=>checkRefresh(notify,attempt+1),1500);
      return;
    }
    if (status.run?.id !== state.data.run?.id) {
      await refreshDashboard();
      state.settings=null;
      state.jobs=null;
      if(!['settings','outreach'].includes(state.page)) await render();
      const run=state.data.run;
      if(notify && run) toast(run.success?`Refresh complete · ${run.success} successful${run.failed?`, ${run.failed} failed`:''}.`:
        'Refresh failed. Data sources lists the provider errors.',!run.success);
    }
  } catch(error) { if(notify) toast(error.message,true); }
  refreshTimer=setTimeout(()=>checkRefresh(),45000);
}
function toast(message,error=false) {
  const el=$('#toast');
  clearTimeout(notifyTimer);
  el.hidden=false;
  el.textContent=message;
  el.classList.toggle('error',error);
  notifyTimer=setTimeout(()=>{el.hidden=true;},error?9500:4500);
}
async function editDraft(id) {
  state.drafts=await api('drafts');
  const draft=state.drafts.drafts.find(item=>item.id===id);
  if(!draft) throw new Error('Draft not found.');
  showDialog(review,dialogHead(draft.status==='draft'?'Review draft':draft.subject,draft.companyName)+`<div class="dialog-body">${draftFields(draft,state.drafts.gmail)}</div>`);
}
async function handleAction(action, control) {
  const {company,target,value,job,contact,key}=control.dataset;
  if(action==='reload') return render();
  if(action==='clear-search') {
    state.query='';
    $('#global-search').value='';
    updateResults();
    $('#global-search').focus();
  }
  if(action==='jump') {
    $('#rankings').scrollIntoView({block:'start'});
    $('#rankings').focus({preventScroll:true});
  }
  if(action==='close') closeDialog(control.closest('dialog'));
  if(action==='refresh') {
    await api('sync',{});
    clearTimeout(refreshTimer);
    checkRefresh(true);
  }
  if(action==='metric') {
    state.query='';
    $('#global-search').value='';
    state.companyPage=state.rolePage=0;
    if(target==='roles') state.roleFilter=value;
    else {
      state.filter=value;
      state.sort=value==='funding'?'funding-date':'fit';
    }
    navigate(target);
  }
  if(action==='company-filter' || action==='role-filter') {
    if(action==='company-filter') {
      state.filter=value;
      state.companyPage=0;
      if(value==='funding') state.sort='funding-date';
      else if(state.sort==='funding-date') state.sort='fit';
      await render();
      $(`button[data-action="company-filter"][data-value="${value}"]`)?.focus();
      return;
    }
    else {state.roleFilter=value;state.rolePage=0;}
    for(const chip of control.parentElement.querySelectorAll('[aria-pressed]')) chip.setAttribute('aria-pressed',String(chip===control));
    updateResults();
  }
  if(action==='signal-filter') {
    state.signalFilter=value;
    await render();
    $(`button[data-action="signal-filter"][data-value="${value}"]`)?.focus();
  }
  if(action==='company-page'||action==='role-page') {
    if(action==='company-page') state.companyPage=Number(value);
    else state.rolePage=Number(value);
    updateResults();
    const replacement=$(`button[data-action="${action}"][data-value="${Number(value)+(control.textContent==='Next'?1:-1)}"]`);
    if(replacement&&!replacement.disabled) replacement.focus();
    else $(`button[data-action="${action}"]:not([disabled])`)?.focus();
  }
  if(action==='company') return showCompany(company,job);
  if(action==='save') {
    const next=control.getAttribute('aria-pressed')!=='true';
    await api('save',{company,saved:next});
    await refreshDashboard();
    updateResults();
    if(detail.open&&state.selected===company) {
      control.setAttribute('aria-pressed',String(next));
      control.setAttribute('aria-label',next?'Remove '+detail.company?.name+' from watchlist':'Add '+detail.company?.name+' to watchlist');
      if(detail.company) detail.company.saved=next;
    }
    const metric=$('.metric[data-target=saved] .metric-value');
    if(metric) metric.textContent=fmt.format(state.data.metrics.saved);
    toast(next?'Company saved to your watchlist.':'Company removed from your watchlist.');
  }
  if(action==='compose') return compose(company,job,contact);
  if(action==='edit-draft') return editDraft(Number(value));
  if(action==='connect') {
    const response=await api('gmail/start',{});
    location.assign(response.url);
  }
  if(action==='disconnect') {
    await api('gmail/disconnect',{});
    state.settings=state.drafts=null;
    await render();
    toast('Gmail disconnected from Startup Radar.');
  }
  if(action==='send') {
    control.disabled=true;
    try {
      await api('send',{id:Number(value),contentKey:key,approve:true});
      review.close();
      state.drafts=null;
      navigate('outreach');
      toast('Message sent through Gmail.');
    } catch(error) {
      await editDraft(Number(value)).catch(()=>{control.disabled=false;});
      throw error;
    }
  }
}
document.addEventListener('click',event=>{
  const control=event.target.closest('button[data-action]');
  if(!control||control.disabled) return;
  handleAction(control.dataset.action,control).catch(error=>toast(error.message,true));
});
document.addEventListener('change',event=>{
  if(event.target.id==='company-sort') {
    state.sort=event.target.value;state.companyPage=0;updateResults();
  }
});
$('#global-search').addEventListener('input',event=>{
  state.query=event.target.value;
  state.companyPage=state.rolePage=0;
  if(!['radar','roles','saved'].includes(state.page)) navigate('radar');
  else updateResults();
});
$('#global-search').addEventListener('keydown',event=>{
  if(event.key==='Enter' && state.query.trim()) {
    state.roleFilter='all';
    if(state.page!=='roles') navigate('roles');
    else updateResults();
  }
});
document.addEventListener('keydown',event=>{
  if(event.key==='/'&&!detail.open&&!review.open&&!event.metaKey&&!event.ctrlKey&&!event.altKey &&
      !event.target.closest('input, textarea, select, [contenteditable]')) {
    event.preventDefault();
    $('#global-search').focus();
  }
});
document.addEventListener('submit',async event=>{
  const form=event.target.closest('[data-form]');
  if(!form) return;
  event.preventDefault();
  const type=form.dataset.form;
  const data=Object.fromEntries(new FormData(form));
  const submit=event.submitter;
  if(submit) submit.disabled=true;
  try {
    if(type==='profile') {
      for(const key of ['roles','skills','projects']) data[key]=data[key].split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
      data.maxYears=Number(data.maxYears);
      for(const key of ['remote','otherUS']) data[key]=form.elements[key].checked;
      await api('profile',data);
      state.settings=state.jobs=null;
      await refreshDashboard();
      await render();
      toast('Candidate profile saved.');
    }
    if(type==='board') {
      await api('boards',data);
      state.settings=null;
      await render();
      clearTimeout(refreshTimer);
      checkRefresh(true);
      toast('Board added. Refreshing public sources.');
    }
    if(type==='contact'||type==='evidence') {
      await api(type==='contact'?'contacts':'evidence',{...data,company:form.dataset.company});
      await refreshDashboard();
      updateResults();
      await showCompany(form.dataset.company);
      toast(type==='contact'?'Contact saved.':'Evidence saved.');
    }
    if(type==='draft') {
      const action=submit?.value || 'save';
      data.company=form.dataset.company;
      if(form.dataset.id) data.id=Number(form.dataset.id);
      if(action!=='save'&&!data.recipient.trim()) throw new Error('Enter a recipient before reviewing.');
      const saved=await api('drafts',data);
      state.drafts=null;
      if(action==='save') {
        review.close();
        navigate('outreach');
        toast('Outreach draft saved.');
      } else gmailReview(saved,action==='gmail');
    }
  } catch(error) { toast(error.message,true); }
  finally { if(submit) submit.disabled=false; }
});
window.addEventListener('hashchange',()=>{
  const previous=state.page;
  state.page=hashPage();
  if(state.page!==previous) {
    if(state.page==='saved') { state.filter='all'; if(state.sort==='funding-date') state.sort='fit'; }
    if(['saved','radar'].includes(state.page)) state.companyPage=0;
    if(!['radar','saved','roles'].includes(state.page)) {
      state.query='';
      $('#global-search').value='';
    }
    window.scrollTo({top:0});
  }
  render();
});
state.page=hashPage();
try {
  state.data=await api('bootstrap');
  state.token=state.data.token;
  await render();
  if(state.data.syncing) checkRefresh(true);
  else refreshTimer=setTimeout(()=>checkRefresh(),45000);
} catch(error) {
  main.innerHTML=empty('Startup Radar could not load',error.message,'<a href="/" class="button soft">Reload</a>');
}
