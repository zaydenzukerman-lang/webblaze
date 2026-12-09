(function(){
var b=document.querySelector('.burger'),m=document.getElementById('menu');
if(b)b.addEventListener('click',function(){var o=m.classList.toggle('open');b.setAttribute('aria-expanded',o)});
var pest='',prop='';
var form=document.getElementById('qform');
function fill(){
  if(!form)return;
  var t=form.elements.message;
  var parts=[];
  if(pest)parts.push(pest);
  var s='Hello, I would like a quote';
  if(prop)s+=' for '+prop.toLowerCase();
  if(pest)s+='. Pest: '+pest;
  t.value=s+'.';
}
function mark(sel,val,attr){
  document.querySelectorAll(sel).forEach(function(c){c.setAttribute('aria-pressed',c.getAttribute(attr)===val)});
}
document.querySelectorAll('[data-pest]').forEach(function(c){
  c.addEventListener('click',function(e){
    if(c.tagName==='A'&&!document.getElementById('qform')){try{sessionStorage.setItem('yp-pest',c.dataset.pest)}catch(x){}return}
    e.preventDefault&&e.preventDefault();
    pest=c.dataset.pest;mark('#pests .chip',pest,'data-pest');fill();
    var q=document.getElementById('quote');if(q)q.scrollIntoView({behavior:'smooth'});
  });
});
document.querySelectorAll('[data-prop]').forEach(function(c){
  c.addEventListener('click',function(){prop=prop===c.dataset.prop?'':c.dataset.prop;mark('#props .chip',prop,'data-prop');fill()});
});
try{var sp=sessionStorage.getItem('yp-pest');if(sp&&form){sessionStorage.removeItem('yp-pest');pest=sp;mark('#pests .chip',pest,'data-pest');fill()}}catch(x){}
if(form)form.addEventListener('submit',function(e){
  e.preventDefault();
  var th=form.querySelector('.thanks');th.hidden=false;
});
})();
