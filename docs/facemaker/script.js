(function(){
var mb=document.getElementById('menu-btn');
if(mb){mb.addEventListener('click',function(){var o=document.body.classList.toggle('menu-open');mb.setAttribute('aria-expanded',o?'true':'false');mb.textContent=o?'Close':'Menu';});}
var lb=document.getElementById('lb');
if(lb){var li=document.getElementById('lb-img');
document.querySelectorAll('.tile').forEach(function(t){t.addEventListener('click',function(){var im=t.querySelector('img');li.src=t.getAttribute('data-full');li.alt=im?im.alt:'';lb.showModal();});});
lb.addEventListener('click',function(e){if(e.target===lb||e.target.id==='lb-x'){lb.close();}});}
var cf=document.getElementById('cf');
if(cf){var q=new URLSearchParams(location.search).get('service');var sel=document.getElementById('f-service');
if(q&&sel){for(var i=0;i<sel.options.length;i++){if(sel.options[i].text===q){sel.selectedIndex=i;}}}
cf.addEventListener('submit',function(e){e.preventDefault();if(!cf.reportValidity||cf.reportValidity()){document.getElementById('ok').style.display='block';}});
cf.querySelectorAll('[required]').forEach(function(x){x.required=true;});}
})();
