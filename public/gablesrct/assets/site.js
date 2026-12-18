(function(){
var menuBtn=document.getElementById('menubtn'),navEl=document.getElementById('mainnav');
if(menuBtn&&navEl){menuBtn.addEventListener('click',function(){var o=navEl.classList.toggle('open');menuBtn.setAttribute('aria-expanded',o?'true':'false')});}
var form=document.getElementById('apptform');
var sel=form&&form.querySelector('select[name=service]');
function pick(v){
 if(!sel)return;
 sel.value=v;
 document.querySelectorAll('.chip').forEach(function(c){c.setAttribute('aria-pressed',c.dataset.svc===v?'true':'false')});
}
document.querySelectorAll('.chip').forEach(function(c){
 c.addEventListener('click',function(){pick(c.dataset.svc);var n=form&&form.querySelector('input[name=name]');if(n&&window.matchMedia('(min-width:901px)').matches)n.focus({preventScroll:true})});
});
if(sel){
 sel.addEventListener('change',function(){pick(sel.value)});
 var q=new URLSearchParams(location.search).get('service');
 var start=q||sel.dataset.start||'';
 if(start){var ok=Array.prototype.some.call(sel.options,function(o){return o.value===start});if(ok)pick(start)}
}
if(form){form.addEventListener('submit',function(e){e.preventDefault();var t=document.getElementById('thanks');if(t){t.style.display='block';t.focus&&t.focus()}form.reset();pick(sel?sel.dataset.start||'':'')})}
document.querySelectorAll('.yt').forEach(function(b){
 b.addEventListener('click',function(){
  var f=document.createElement('iframe');f.className='vid';
  f.src='https://www.youtube-nocookie.com/embed/'+b.dataset.id+'?autoplay=1&rel=0';
  f.title=b.dataset.title;f.allow='autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;
  b.replaceWith(f);
 });
});
var mapBtn=document.getElementById('loadmap');
if(mapBtn){mapBtn.addEventListener('click',function(){
 var box=document.getElementById('mapbox');var f=document.createElement('iframe');
 f.src=mapBtn.dataset.src;f.title='Map showing Gables RCT Endodontics';f.loading='lazy';f.referrerPolicy='no-referrer-when-downgrade';
 box.textContent='';box.appendChild(f);
})}
var lb=document.getElementById('lb');
if(lb&&lb.showModal){
 var lbImg=lb.querySelector('img'),lbCap=lb.querySelector('p');
 document.querySelectorAll('.gal button').forEach(function(b){
  b.addEventListener('click',function(){lbImg.src=b.dataset.full;lbImg.alt=b.dataset.alt;lbCap.textContent=b.dataset.cap;lb.showModal()});
 });
 lb.addEventListener('click',function(e){if(e.target===lb)lb.close()});
 lb.querySelector('.x').addEventListener('click',function(){lb.close()});
}
})();
