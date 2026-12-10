(function(){
var sel=document.getElementById('svcSel'),out=document.getElementById('pickOut'),chips=document.querySelectorAll('.chip');
function pick(v){if(!sel)return;sel.value=v;chips.forEach(function(c){c.classList.toggle('on',c.dataset.svc===v)});
var o=sel.options[sel.selectedIndex];if(out)out.textContent=v?'Selected: '+o.text+'. Fill in the form and we will help.':'';}
chips.forEach(function(c){c.addEventListener('click',function(){pick(c.dataset.svc)})});
if(sel){sel.addEventListener('change',function(){pick(sel.value)});var q=new URLSearchParams(location.search).get('service');if(q)pick(q);}
var f=document.getElementById('contactForm');
if(f)f.addEventListener('submit',function(e){e.preventDefault();document.getElementById('formOk').hidden=false});
})();
