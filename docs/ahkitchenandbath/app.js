(function(){
var mb=document.getElementById('menuBtn'),nv=document.getElementById('mainNav');
if(mb&&nv){mb.addEventListener('click',function(){var o=nv.classList.toggle('open');mb.setAttribute('aria-expanded',o?'true':'false');mb.textContent=o?'Close':'Menu';});}
var picks=[].slice.call(document.querySelectorAll('[data-pick]'));
var tray=document.getElementById('tray');
if(picks.length&&tray){
 var chosen=[];
 var msg=tray.querySelector('.msg'),go=tray.querySelector('a.btn'),clr=tray.querySelector('.clr');
 var base=tray.getAttribute('data-contact');
 function draw(){
  tray.classList.toggle('on',chosen.length>0);
  msg.textContent=chosen.length+' selected: '+chosen.map(function(c){return c.name}).join(', ');
  var svc=chosen.length?chosen[0].svc:'';
  go.href=base+'?service='+encodeURIComponent(svc)+'&materials='+encodeURIComponent(chosen.map(function(c){return c.name}).join('|'))+'#quote';
 }
 picks.forEach(function(b){
  b.addEventListener('click',function(){
   var n=b.getAttribute('data-pick'),i=-1;
   chosen.forEach(function(c,k){if(c.name===n)i=k});
   if(i>-1){chosen.splice(i,1);b.setAttribute('aria-pressed','false');}
   else{chosen.push({name:n,svc:b.getAttribute('data-svc')});b.setAttribute('aria-pressed','true');}
   draw();
  });
 });
 clr.addEventListener('click',function(){chosen=[];picks.forEach(function(b){b.setAttribute('aria-pressed','false')});draw();});
}
var qf=document.getElementById('quoteForm');
if(qf){
 var q=new URLSearchParams(location.search);
 var sv=q.get('service'),mt=q.get('materials');
 var sel=qf.querySelector('select[name=service]');
 if(sv&&sel){[].slice.call(sel.options).forEach(function(o){if(o.value===sv)sel.value=sv});}
 var ta=qf.querySelector('textarea');
 if(mt&&ta){ta.value='I am interested in: '+mt.split('|').join(', ')+'.';}
 qf.addEventListener('submit',function(e){e.preventDefault();var t=document.getElementById('thanks');t.classList.add('on');t.focus();qf.reset();});
}
})();
