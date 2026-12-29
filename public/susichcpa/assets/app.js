(function(){
var b=document.getElementById('menubtn'),n=document.getElementById('navwrap');
if(b&&n){b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false');});}
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();var m=f.querySelector('.fm');if(m){m.hidden=false;m.scrollIntoView({block:'nearest'});}});});
var chips=document.querySelectorAll('.chip');
var svcLinks={};
chips.forEach(function(c){c.addEventListener('click',function(){
chips.forEach(function(x){x.setAttribute('aria-pressed','false');});c.setAttribute('aria-pressed','true');
var sel=document.getElementById('svc-home');if(sel){sel.value=c.getAttribute('data-pick');}
var out=document.getElementById('pickout');if(out){out.hidden=false;document.getElementById('pickexcerpt').textContent='Selected: '+c.getAttribute('data-pick')+'. The request form below is filled in for you.';
var m=window.__svc&&window.__svc[c.getAttribute('data-pick')];document.getElementById('picklink').href=m||'services/';}
});});
function filt(inp,rows){if(!inp)return;inp.addEventListener('input',function(){var q=inp.value.toLowerCase();rows.forEach(function(r){r.style.display=r.textContent.toLowerCase().indexOf(q)>-1?'':'none';});});}
var ff=document.getElementById('formfilter');if(ff)filt(ff,[].slice.call(document.querySelectorAll('#formtable tbody tr')));
var gf=document.getElementById('glossfilter');if(gf)filt(gf,[].slice.call(document.querySelectorAll('#gloss tr')));
var d=document.getElementById('dirform');
if(d){d.addEventListener('submit',function(e){e.preventDefault();var o=(document.getElementById('dfrom').value+' '+document.getElementById('dzip').value).trim();
var u='https://www.google.com/maps/dir/?api=1&destination='+encodeURIComponent('9990 SW 60th Street, Miami, FL 33173')+(o?'&origin='+encodeURIComponent(o):'');
window.open(u,'_blank','noopener');});}
})();
