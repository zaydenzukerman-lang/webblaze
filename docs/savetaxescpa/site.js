(function(){
var mb=document.querySelector('.mb'),nav=document.getElementById('nav');
mb&&mb.addEventListener('click',function(){var o=nav.classList.toggle('open');mb.setAttribute('aria-expanded',o)});
document.querySelectorAll('.ddb').forEach(function(b){b.addEventListener('click',function(){var p=b.parentNode,o=p.classList.toggle('open');b.setAttribute('aria-expanded',o)})});
document.querySelectorAll('form[data-preview]').forEach(function(f){f.addEventListener('submit',function(e){e.preventDefault();f.querySelector('.ok').hidden=false})});
var chips=document.getElementById('chips'),msg=document.getElementById('qmsg');
if(chips&&msg){chips.addEventListener('click',function(e){var c=e.target.closest('.chip');if(!c)return;
chips.querySelectorAll('.chip').forEach(function(x){x.classList.remove('sel')});c.classList.add('sel');
msg.value='I would like help with: '+c.dataset.v+'.';msg.focus()})}
var cs=document.getElementById('cs');
if(cs){var q=new URLSearchParams(location.search).get('service');
if(q){var m={};document.querySelectorAll('#cs optgroup option').forEach(function(o){m[o.textContent]=o});
var slugs={'tax-advice-planning-preparation':'Tax Advice, Planning and Preparation','individual-tax-preparation':'Individual Tax Preparation','corporation-partnership-llc-tax':'Corporation, Partnership and LLC Tax Preparation','compilation-review-audit-statements':'Compilation, Review and Audit Statements','estate-tax-planning':'Estate Tax Planning','payroll-services':'Payroll and Payroll Tax Services','licensed-investment-advisor':'Licensed Investment Advisor','registered-mortgage-solicitor':'Registered Mortgage Solicitor','forensic-accountant':'Forensic Accountant'};
if(slugs[q]&&m[slugs[q]])cs.value=slugs[q]}}
})();
