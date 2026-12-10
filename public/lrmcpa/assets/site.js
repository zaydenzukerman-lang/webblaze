(function(){
var d=document;
var burger=d.getElementById('burger'),nav=d.getElementById('nav');
if(burger){burger.addEventListener('click',function(){var o=nav.classList.toggle('open');burger.setAttribute('aria-expanded',o)})}
d.querySelectorAll('.has-dd').forEach(function(li){
  var b=li.querySelector('.dd-btn');
  if(b)b.addEventListener('click',function(e){e.preventDefault();var o=li.classList.toggle('open');b.setAttribute('aria-expanded',o)});
});
// preview-only forms
d.querySelectorAll('form.pform').forEach(function(f){
  f.addEventListener('submit',function(e){e.preventDefault();var m=f.querySelector('.msg');if(m)m.hidden=false;});
});
// prefill from ?service=
var qs=new URLSearchParams(location.search),sv=qs.get('service');
if(sv){d.querySelectorAll('select[data-service]').forEach(function(s){
  for(var i=0;i<s.options.length;i++){if(s.options[i].value===sv){s.selectedIndex=i;return}}
})}
// service picker on home
var pick=d.querySelector('[data-picker]');
if(pick){
  var data=JSON.parse(d.getElementById('svcdata').textContent),out=d.getElementById('pkout');
  pick.addEventListener('change',function(){
    var it=data.filter(function(x){return x.s===pick.value})[0];
    if(!it){out.innerHTML='<p class="pkd">Pick a service above to read what we do and request a consultation.</p>';return}
    var h=d.createElement('div');
    var t=d.createElement('h3');t.textContent=it.l;
    var p=d.createElement('p');p.className='pkd';p.textContent=it.d||it.g;
    var a=d.createElement('div');a.className='pkact';
    var l1=d.createElement('a');l1.className='btn ghost';l1.href=it.u;l1.textContent='Read about '+it.l;
    var l2=d.createElement('a');l2.className='btn';l2.href='contact/?service='+encodeURIComponent(it.l)+'#consult';l2.textContent='Request a consultation';
    a.appendChild(l1);a.appendChild(l2);h.appendChild(t);h.appendChild(p);h.appendChild(a);
    out.innerHTML='';out.appendChild(h);
  });
}
// review char counter
var ta=d.querySelector('textarea[data-count]');
if(ta){var r=d.querySelector('[data-remaining]');ta.addEventListener('input',function(){r.textContent=999-ta.value.length})}
// search
var q=d.getElementById('q');
if(q){
  var s=d.createElement('script');s.src='../assets/search-index.js';
  s.onload=function(){
    var res=d.getElementById('results'),note=d.getElementById('rnote');
    function run(){
      var v=q.value.trim().toLowerCase();res.innerHTML='';note.hidden=true;
      if(v.length<2)return;
      var hits=window.SITEINDEX.filter(function(x){return (x.t+' '+x.d).toLowerCase().indexOf(v)>-1}).slice(0,30);
      if(!hits.length){note.hidden=false;return}
      hits.forEach(function(x){var li=d.createElement('li'),a=d.createElement('a'),b=d.createElement('b');
        a.href='../'+x.u+'/';b.textContent=x.t;a.appendChild(b);
        if(x.d){var sp=d.createElement('span');sp.textContent=x.d.length>150?x.d.slice(0,147)+'...':x.d;a.appendChild(sp)}
        li.appendChild(a);res.appendChild(li)});
    }
    q.addEventListener('input',run);run();
  };
  d.head.appendChild(s);
}
})();
