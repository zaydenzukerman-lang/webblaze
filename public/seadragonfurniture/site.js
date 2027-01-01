(function(){
var b=document.getElementById('menuBtn'),n=document.getElementById('nav');
if(b&&n){b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false')});}
var f=document.getElementById('contactForm');
if(f){
 var q=new URLSearchParams(location.search).get('service');
 if(q){var r=f.querySelector('input[name=service][value="'+q+'"]');if(r){r.checked=true}}
 f.addEventListener('submit',function(e){e.preventDefault();var t=document.getElementById('thanks');t.hidden=false;});
}
})();
