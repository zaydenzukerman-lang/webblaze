(function(){
var sels=document.querySelectorAll('[data-svc-select]');
function set(v){sels.forEach(function(s){s.value=v});document.querySelectorAll('[data-svc]').forEach(function(c){c.classList.toggle('sel',c.getAttribute('data-svc')===v);c.setAttribute('aria-pressed',c.getAttribute('data-svc')===v)});}
document.querySelectorAll('[data-svc]').forEach(function(c){c.addEventListener('click',function(){set(c.getAttribute('data-svc'))})});
sels.forEach(function(s){s.addEventListener('change',function(){set(s.value)})});
var q=new URLSearchParams(location.search).get('s');if(q)set(q);
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').hidden=false;})});
})();
