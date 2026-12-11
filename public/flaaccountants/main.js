(function(){
var b=document.querySelector('.mb'),n=document.getElementById('nv');
if(b)b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o)});
var sel=document.getElementById('svsel');
if(sel){
 var q=new URLSearchParams(location.search).get('service');
 function mark(v){sel.value=v||'';document.querySelectorAll('#pick .chip').forEach(function(c){c.classList.toggle('on',c.dataset.s===v)})}
 if(q)mark(q);
 document.querySelectorAll('#pick .chip').forEach(function(c){c.addEventListener('click',function(){mark(c.classList.contains('on')?'':c.dataset.s)})});
 sel.addEventListener('change',function(){mark(sel.value)});
 var f=document.getElementById('cf');
 f.addEventListener('submit',function(e){e.preventDefault();document.getElementById('ok').hidden=false});
}
})();
