(function(){
var burger=document.getElementById('burger'),nav=document.getElementById('nav');
if(burger&&nav){burger.addEventListener('click',function(){var o=nav.classList.toggle('open');burger.setAttribute('aria-expanded',o?'true':'false')});}
document.querySelectorAll('.dd-btn').forEach(function(b){b.addEventListener('click',function(){var li=b.parentNode,o=li.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false')})});
document.addEventListener('keydown',function(e){if(e.key==='Escape'){document.querySelectorAll('.has-dd.open').forEach(function(l){l.classList.remove('open')})}});
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();var m=f.querySelector('.fmsg');if(m)m.hidden=false})});
var tabs=document.querySelectorAll('[data-tab]');
tabs.forEach(function(t){t.addEventListener('click',function(){tabs.forEach(function(x){var on=x===t;x.setAttribute('aria-selected',on?'true':'false');document.getElementById('p'+x.dataset.tab).hidden=!on})})});
var sel=document.getElementById('f-service');
if(sel){var m=location.search.match(/[?&]service=([^&#]+)/);if(m){var v=decodeURIComponent(m[1]);for(var i=0;i<sel.options.length;i++){if(sel.options[i].value===v){sel.selectedIndex=i;break}}}}
var vb=document.querySelector('.vbtn');
if(vb){vb.addEventListener('click',function(){var f=document.createElement('iframe');f.src='https://www.youtube-nocookie.com/embed/'+vb.dataset.yt+'?autoplay=1';f.title='SecureSend video';f.allow='autoplay; encrypted-media; fullscreen';f.allowFullscreen=true;vb.parentNode.replaceChild(f,vb)})}
var sf=document.getElementById('sform');
if(sf){var s=document.createElement('script');s.src=document.querySelector('script[src$="site.js"]').src.replace('site.js','search-index.js');
 s.onload=function(){var q=document.getElementById('q'),r=document.getElementById('sres');
  function go(){var t=q.value.trim().toLowerCase();if(!t){r.innerHTML='';return}var w=t.split(/\s+/);
   var hits=window.SIDX.filter(function(p){var h=(p[1]+' '+p[2]).toLowerCase();return w.every(function(x){return h.indexOf(x)>-1})});
   r.innerHTML=hits.length?'<ul>'+hits.map(function(p){var a=document.createElement('a');a.href='../'+p[0];a.textContent=p[1];var d=document.createElement('p');d.textContent=p[2];var li=document.createElement('li');li.appendChild(a);li.appendChild(d);return li.outerHTML}).join('')+'</ul>':'<p>No pages matched. Try another word.</p>'}
  sf.addEventListener('submit',function(e){e.preventDefault();go()});q.addEventListener('input',go)};
 document.head.appendChild(s)}
})();
