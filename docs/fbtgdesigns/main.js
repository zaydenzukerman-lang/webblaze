(function(){
var mb=document.getElementById('menuBtn'),mn=document.getElementById('mainNav');
if(mb&&mn){mb.addEventListener('click',function(){var o=mn.classList.toggle('open');mb.setAttribute('aria-expanded',o?'true':'false');});}
var form=document.getElementById('cform');
if(form){
var chips=form.querySelectorAll('.chip'),msg=document.getElementById('msg');
var labels={kitchens:'Kitchens','baths':'Baths','wall-units':'Wall Units & Home Offices','fine-furniture':'Fine Furniture',standard:'Standard cabinets',other:'Something else'};
var picked=null;
function pick(v){
chips.forEach(function(c){c.setAttribute('aria-pressed',c.dataset.p===v?'true':'false');});
var line='I am planning: '+labels[v]+'. ';
if(picked&&msg.value.indexOf('I am planning: '+labels[picked]+'. ')===0){msg.value=msg.value.replace('I am planning: '+labels[picked]+'. ','');}
if(msg.value.indexOf('I am planning:')!==0){msg.value=line+msg.value;}
picked=v;}
chips.forEach(function(c){c.addEventListener('click',function(){pick(c.dataset.p);});});
var q=new URLSearchParams(location.search).get('project');
var map={kitchens:'kitchens',baths:'baths','wall-units':'wall-units','fine-furniture':'fine-furniture'};
if(q&&map[q]){pick(map[q]);}
form.addEventListener('submit',function(e){e.preventDefault();document.getElementById('ok').hidden=false;});
}
})();
