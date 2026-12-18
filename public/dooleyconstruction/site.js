(function(){
var mb=document.getElementById('menuBtn'),nav=document.getElementById('nav');
if(mb&&nav){mb.addEventListener('click',function(){var o=nav.classList.toggle('open');mb.setAttribute('aria-expanded',o?'true':'false')});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&nav.classList.contains('open')){nav.classList.remove('open');mb.setAttribute('aria-expanded','false');mb.focus()}})}
var sub=document.getElementById('subject'),chips=document.querySelectorAll('.chip');
function sel(v){if(!sub)return;sub.value=v;chips.forEach(function(c){c.setAttribute('aria-pressed',c.dataset.s===v?'true':'false')})}
chips.forEach(function(c){c.addEventListener('click',function(){var on=c.getAttribute('aria-pressed')==='true';sel(on?'':c.dataset.s);var m=document.getElementById('msg');if(m&&!on)m.focus({preventScroll:true})})});
if(sub){sub.addEventListener('change',function(){sel(sub.value)});var q=new URLSearchParams(location.search).get('s');if(q)sel(q)}
var qf=document.getElementById('qf');
if(qf){qf.addEventListener('submit',function(ev){ev.preventDefault();var ok=document.getElementById('qfok');if(qf.reportValidity&&!qf.reportValidity())return;ok.hidden=false;ok.scrollIntoView({block:'nearest'})})}
var fl=document.querySelectorAll('.fl');
fl.forEach(function(b){b.addEventListener('click',function(){fl.forEach(function(x){x.classList.remove('on');x.setAttribute('aria-pressed','false')});b.classList.add('on');b.setAttribute('aria-pressed','true');var f=b.dataset.f;document.querySelectorAll('#pgrid .pc').forEach(function(c){c.hidden=!(f==='all'||(' '+c.dataset.cats+' ').indexOf(' '+f+' ')>-1)})})});
var gs=[].slice.call(document.querySelectorAll('.gallery .g'));
if(gs.length){var lb=document.createElement('div');lb.className='lb';lb.hidden=true;lb.setAttribute('role','dialog');lb.setAttribute('aria-modal','true');lb.setAttribute('aria-label','Photo viewer');
lb.innerHTML='<button class="x" type="button" aria-label="Close">&times;</button><button class="p" type="button" aria-label="Previous photo">&lsaquo;</button><span class="lbi"></span><button class="n" type="button" aria-label="Next photo">&rsaquo;</button>';
document.body.appendChild(lb);var box=lb.querySelector('.lbi'),im=null,i=0,last=null;
function show(n){i=(n+gs.length)%gs.length;if(!im){im=document.createElement('img');box.appendChild(im)}im.src=gs[i].dataset.full;im.alt=gs[i].querySelector('img').alt}
function open(n){last=document.activeElement;show(n);lb.hidden=false;lb.querySelector('.x').focus()}
function close(){lb.hidden=true;if(im){im.remove();im=null}if(last)last.focus()}
gs.forEach(function(g,n){g.addEventListener('click',function(ev){ev.preventDefault();open(n)})});
lb.querySelector('.x').onclick=close;lb.querySelector('.p').onclick=function(){show(i-1)};lb.querySelector('.n').onclick=function(){show(i+1)};
lb.addEventListener('click',function(ev){if(ev.target===lb)close()});
document.addEventListener('keydown',function(ev){if(lb.hidden)return;if(ev.key==='Escape')close();if(ev.key==='ArrowLeft')show(i-1);if(ev.key==='ArrowRight')show(i+1)})}
})();
