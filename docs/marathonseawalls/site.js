(function(){
var mb=document.querySelector('.menu-btn'),mn=document.getElementById('mainnav');
if(mb&&mn){mb.addEventListener('click',function(){var o=mn.classList.toggle('open');mb.setAttribute('aria-expanded',o)});}
var sels=document.querySelectorAll('select[data-service]');
function setSvc(v){sels.forEach(function(s){for(var i=0;i<s.options.length;i++){if(s.options[i].text===v){s.selectedIndex=i;}}})}
try{var sp=new URLSearchParams(location.search).get('service');if(sp)setSvc(sp)}catch(e){}
document.querySelectorAll('.picker button').forEach(function(b){b.addEventListener('click',function(){
 document.querySelectorAll('.picker button').forEach(function(x){x.setAttribute('aria-pressed','false')});
 b.setAttribute('aria-pressed','true');setSvc(b.dataset.svc);
 var f=document.getElementById('form');if(f)f.scrollIntoView({behavior:'smooth'});
 var fi=f&&f.querySelector('input');if(fi)setTimeout(function(){fi.focus({preventScroll:true})},500);
})});
document.querySelectorAll('.qform').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();
 var ok=true;f.querySelectorAll('[required]').forEach(function(i){if(!i.value.trim())ok=false});
 var t=f.querySelector('.thanks');t.textContent=ok?'Thanks! This is a design preview, so nothing was sent.':'Please fill in your first name, last name and email address.';t.hidden=false;})});
var lb=document.getElementById('lb');
if(lb){var li=null;
 document.querySelectorAll('.gallery a').forEach(function(a){a.addEventListener('click',function(e){e.preventDefault();if(!li){li=document.createElement('img');lb.appendChild(li)}li.src=a.href;li.alt=a.querySelector('img').alt;lb.showModal()})});
 lb.addEventListener('click',function(e){if(e.target===lb||e.target.className==='lbx')lb.close()});}
})();
