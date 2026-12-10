(function(){
var b=document.querySelector('.burger'),n=document.getElementById('nav');
if(b)b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o)});
var s=document.getElementById('subject');
document.querySelectorAll('.chip').forEach(function(c){c.addEventListener('click',function(){
 document.querySelectorAll('.chip').forEach(function(x){x.setAttribute('aria-pressed','false')});
 c.setAttribute('aria-pressed','true');if(s){s.value=c.dataset.svc;}})});
var m=location.search.match(/[?&]service=([^&]+)/);
if(m&&s){var v=decodeURIComponent(m[1].replace(/\+/g,' '));s.value=v;document.querySelectorAll('.chip').forEach(function(c){if(c.dataset.svc===v)c.setAttribute('aria-pressed','true')})}
document.querySelectorAll('.pform').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').style.display='block'})});
})();