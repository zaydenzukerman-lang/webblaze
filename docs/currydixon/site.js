(function(){
  document.querySelectorAll('.dd-btn').forEach(function(b){
    b.addEventListener('click',function(){var p=b.parentNode;var o=p.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false');});
  });
  var s=new URLSearchParams(location.search).get('service');
  if(s){document.querySelectorAll('select[name=service]').forEach(function(x){if(x.querySelector('option[value="'+s+'"]'))x.value=s;});}
  document.querySelectorAll('form[data-preview]').forEach(function(f){
    f.addEventListener('submit',function(e){e.preventDefault();var m=f.querySelector('.fmsg');if(m){m.hidden=false;}});
  });
})();
