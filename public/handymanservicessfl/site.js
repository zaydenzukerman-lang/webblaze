// Homespring Handyman Services — preview site behavior (no data leaves the browser)
document.addEventListener('DOMContentLoaded', function () {
  // mobile nav
  var menuBtn = document.querySelector('.menu-btn');
  var nav = document.querySelector('nav.links');
  if (menuBtn && nav) {
    menuBtn.addEventListener('click', function () {
      nav.classList.toggle('open');
      menuBtn.setAttribute('aria-expanded', nav.classList.contains('open') ? 'true' : 'false');
    });
    nav.querySelectorAll('a').forEach(function (a) {
      a.addEventListener('click', function () { nav.classList.remove('open'); });
    });
  }

  // preview-only forms
  document.querySelectorAll('form.preview-form').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var ok = form.querySelector('.form-success');
      if (ok) {
        ok.style.display = 'block';
        ok.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      form.reset();
    });
  });

  // service picker: prefill the contact message + jump to contact page
  var picker = document.getElementById('service-picker');
  if (picker) {
    var go = document.getElementById('picker-go');
    go.addEventListener('click', function () {
      var val = picker.value;
      if (!val) { picker.focus(); return; }
      window.location.href = '/handymanservicessfl/contact/?service=' + encodeURIComponent(val);
    });
  }

  // on contact page, read ?service= and prefill
  var params = new URLSearchParams(window.location.search);
  var svc = params.get('service');
  if (svc) {
    var msg = document.getElementById('msg');
    var svcField = document.getElementById('service-field');
    if (svcField) svcField.value = svc;
    if (msg && !msg.value) {
      msg.value = "Hi, I'm interested in help with: " + svc + ". ";
    }
  }
});
