(function(){
var hd=document.getElementById('hd'),hb=document.getElementById('hamb');
if(hb&&hd){hb.addEventListener('click',function(){var o=hd.classList.toggle('open');hb.setAttribute('aria-expanded',o?'true':'false');hb.setAttribute('aria-label',o?'Close menu':'Open menu')})}
var sel=document.getElementById('service');
if(sel){var q=new URLSearchParams(location.search).get('service');if(q){sel.value=q}}
document.querySelectorAll('form[data-preview]').forEach(function(f){
f.addEventListener('submit',function(e){e.preventDefault();var n=f.querySelector('.note');n.textContent='Thanks! This is a design preview, so nothing was sent.';n.hidden=false})});
})();
