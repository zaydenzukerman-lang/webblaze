(function(){
var sels=document.querySelectorAll('[data-svc-select]');
function set(v){sels.forEach(function(s){s.value=v});document.querySelectorAll('[data-svc]').forEach(function(c){c.classList.toggle('sel',c.getAttribute('data-svc')===v)});}
document.querySelectorAll('[data-svc]').forEach(function(c){c.addEventListener('click',function(){set(c.getAttribute('data-svc'));var b=document.getElementById('book');if(b){b.scrollIntoView({behavior:'smooth',block:'start'});var i=b.querySelector('input');if(i&&!matchMedia('(pointer:coarse)').matches)setTimeout(function(){i.focus({preventScroll:true})},400);}})});
sels.forEach(function(s){s.addEventListener('change',function(){set(s.value)})});
var q=new URLSearchParams(location.search).get('s');if(q)set(q);
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').hidden=false;})});
})();
