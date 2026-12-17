(function(){
var mb=document.getElementById('menubtn'),mn=document.getElementById('mainnav');
if(mb&&mn){mb.addEventListener('click',function(){var o=mn.classList.toggle('open');mb.setAttribute('aria-expanded',o?'true':'false');});}
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').hidden=false;});});
var chips=document.querySelectorAll('.chip');
chips.forEach(function(c){c.setAttribute('aria-pressed','false');c.addEventListener('click',function(){
chips.forEach(function(x){x.setAttribute('aria-pressed',x===c?'true':'false');});
var s=document.getElementById('hservice');if(s){s.value=c.getAttribute('data-svc');var f=document.getElementById('hfn');if(f)f.focus({preventScroll:false});}});});
var q=new URLSearchParams(location.search).get('service'),cs=document.getElementById('cservice');
if(q&&cs){for(var i=0;i<cs.options.length;i++){if(cs.options[i].value===q){cs.value=q;}}}
})();
