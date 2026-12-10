(function(){
var $=function(s,r){return (r||document).querySelector(s)},$$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s))};
var nav=$('#nav'),bg=$('#burger');
if(bg)bg.addEventListener('click',function(){var o=nav.classList.toggle('open');bg.setAttribute('aria-expanded',o)});
$$('.dd-btn').forEach(function(b){b.addEventListener('click',function(e){e.preventDefault();var li=b.parentNode,o=li.classList.toggle('open');b.setAttribute('aria-expanded',o)})});
document.addEventListener('click',function(e){if(!e.target.closest('.has-dd'))$$('.has-dd.open').forEach(function(l){l.classList.remove('open')})});
$$('form.form').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();var ok=$('.ok',f);if(ok)ok.hidden=false})});
var sel=$('#svcsel');
function setSvc(v){if(!sel)return;sel.value=v||'';$$('.chip').forEach(function(c){c.classList.toggle('on',c.dataset.svc===v)})}
var q=new URLSearchParams(location.search).get('service');if(q)setSvc(q);
$$('.chip').forEach(function(c){c.addEventListener('click',function(){setSvc(c.dataset.svc);var f=$('#reqform');if(f){f.scrollIntoView({behavior:'smooth',block:'center'});var n=$('input[name=name]',f);if(n)setTimeout(function(){n.focus({preventScroll:true})},400)}})});
if(sel)sel.addEventListener('change',function(){setSvc(sel.value)});
var flt=$('#flt');
if(flt){var acc=$('#acc'),ds=$$('details',acc),em=$('#empty');
 flt.addEventListener('input',function(){var v=flt.value.trim().toLowerCase(),n=0;ds.forEach(function(d){var m=!v||d.textContent.toLowerCase().indexOf(v)>-1;d.style.display=m?'':'none';if(m){n++;d.open=!!v}});if(em)em.hidden=n>0});
 var ea=$('#expall');if(ea)ea.addEventListener('click',function(){var o=ea.dataset.o!=='1';ds.forEach(function(d){if(d.style.display!=='none')d.open=o});ea.dataset.o=o?'1':'0';ea.textContent=o?'Collapse all':'Expand all'})}
var gs=$('#gsearch');
if(gs){var ges=$$('.ge'),gl=$$('.gl'),em2=$('#empty');
 gs.addEventListener('input',function(){var v=gs.value.trim().toLowerCase(),n=0;ges.forEach(function(g){var m=!v||g.textContent.toLowerCase().indexOf(v)>-1;g.style.display=m?'':'none';if(m)n++});gl.forEach(function(s){s.style.display=$$('.ge',s).some(function(g){return g.style.display!=='none'})?'':'none'});em2.hidden=n>0})}
var fd=$('#fdata');
if(fd){var rows=JSON.parse(fd.textContent),body=$('#fbody'),shown=0,per=25,fs=$('#fsearch'),ft=$('#ftype'),cnt=$('#fcount'),more=$('#fmore'),cur=[];
 function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;')}
 function draw(reset){if(reset){body.innerHTML='';shown=0;var v=fs.value.trim().toLowerCase(),t=ft.value;cur=rows.filter(function(r){return(!t||r[2]===t)&&(!v||(r[0]+' '+r[3]).toLowerCase().indexOf(v)>-1)})}
  var h='';cur.slice(shown,shown+per).forEach(function(r){h+='<tr><td><a href="'+r[1]+'" target="_blank" rel="noopener">'+esc(r[0])+'</a></td><td>'+esc(r[2])+'</td><td>'+esc(r[3])+'</td></tr>'});
  body.insertAdjacentHTML('beforeend',h);shown=Math.min(cur.length,shown+per);cnt.textContent='Showing '+shown+' of '+cur.length;more.style.display=shown<cur.length?'':'none'}
 fs.addEventListener('input',function(){draw(true)});ft.addEventListener('change',function(){draw(true)});more.addEventListener('click',function(){draw(false)});draw(true)}
})();
