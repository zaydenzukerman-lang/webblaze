(function(){
var q=function(s,r){return (r||document).querySelector(s)},qa=function(s,r){return [].slice.call((r||document).querySelectorAll(s))};
qa('.dd-btn').forEach(function(b){b.addEventListener('click',function(){var li=b.parentNode;var o=li.classList.toggle('open');b.setAttribute('aria-expanded',o)})});
function setSvc(v){var s=q('select[name=coverage]');if(!s||!v)return;var found=false;qa('option',s).forEach(function(o){if(o.value===v||o.text===v){s.value=o.value||o.text;found=true}});
 if(!found){var map={'Commercial Property':'Commercial Property','Motorcycles and Golf Carts':'Motorcycle Insurance','Boat Insurance':'Boat and Personal Watercraft Insurance'};var t=map[v];if(t)s.value=t}
 var m=q('textarea[name=message]');if(m&&!m.value&&s.value)m.value='I would like a quote for '+s.value+'.';
 qa('.chip').forEach(function(c){c.classList.toggle('on',c.getAttribute('data-svc')===s.value)})}
qa('.chip').forEach(function(c){c.addEventListener('click',function(){var m=q('textarea[name=message]');if(m&&/^I would like a quote for/.test(m.value))m.value='';setSvc(c.getAttribute('data-svc'));var f=q('.qform');if(f)f.scrollIntoView({behavior:'smooth',block:'center'})})});
var s=q('select[name=coverage]');if(s)s.addEventListener('change',function(){var m=q('textarea[name=message]');if(m&&/^I would like a quote for/.test(m.value))m.value='';setSvc(s.value)});
var p=new URLSearchParams(location.search).get('svc');if(p)setSvc(p);
qa('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();q('.thanks',f).hidden=false})});
var lb=q('#lb');if(lb){qa('.gbtn').forEach(function(b){b.addEventListener('click',function(){var i=q('#lb-img');i.src=b.getAttribute('data-full');i.alt=b.getAttribute('data-alt');lb.showModal()})});
 lb.addEventListener('click',function(e){if(e.target!==q('#lb-img'))lb.close()})}
})();
