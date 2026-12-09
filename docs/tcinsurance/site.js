(function(){
var b=document.querySelector('.menu-btn'),n=document.getElementById('nav');
if(b)b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o)});
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();var o=f.querySelector('.ok');o.hidden=false;o.scrollIntoView({block:'nearest'})})});
var sel=document.getElementById('itype');
document.querySelectorAll('.chip').forEach(function(c){c.addEventListener('click',function(){
 document.querySelectorAll('.chip').forEach(function(x){x.classList.remove('on')});c.classList.add('on');
 if(sel)sel.value=c.dataset.type;
 var q=document.getElementById('getquote');if(q)q.scrollIntoView({behavior:'smooth'});
})});
var qs=document.getElementById('qtype'),t=new URLSearchParams(location.search).get('type');
if(qs&&t)qs.value=t;
})();
