/* 管理画面の補助（無くても使える）: 文字数の表示、保存前に離れるときの確認、公開前の確認。
   CSP は script-src 'self'。インラインのスクリプトは書かない。 */
(function () {
  "use strict";
  document.querySelectorAll("[data-count]").forEach(function (field) {
    var range = field.getAttribute("data-count").split("-").map(Number);
    var out = field.parentNode.querySelector(".adm-count");
    if (!out) return;
    function update() {
      var n = field.value.replace(/\s/g, "").length;
      out.textContent = "いま" + n + "文字（目安 " + range[0] + "〜" + range[1] + "）";
      out.classList.toggle("is-out", n > 0 && (n < range[0] || n > range[1]));
    }
    field.addEventListener("input", update);
    update();
  });

  var guarded = document.querySelector("form[data-guard]");
  var dirty = false;
  if (guarded) {
    var id = guarded.id;
    document.querySelectorAll('[form="' + id + '"]').forEach(function (field) {
      field.addEventListener("input", function () { dirty = true; });
      field.addEventListener("change", function () { dirty = true; });
    });
    window.addEventListener("beforeunload", function (event) {
      if (dirty) { event.preventDefault(); event.returnValue = ""; }
    });
  }

  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var trigger = event.submitter && event.submitter.getAttribute("data-confirm") ? event.submitter : form;
      var message = trigger.getAttribute("data-confirm");
      if (message && !window.confirm(message)) { event.preventDefault(); return; }
      dirty = false;
    });
  });
})();
