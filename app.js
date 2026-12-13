/* BLUE COURT — 公開サイトの小さな動き（メニュー、トップのロゴの出し入れ、ブログの絞り込み）。
   ページの中身は scripts/daily_blog.py の build() が書く。ここで組み立てない。 */
(function () {
  "use strict";
  function el(id) { return document.getElementById(id); }

  /* menu */
  var toggle = el("menu-button"), mobile = el("mobile-nav");
  if (toggle && mobile) {
    toggle.addEventListener("click", function () {
      var open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      toggle.setAttribute("aria-label", open ? "メニューを開く" : "メニューを閉じる");
      mobile.hidden = open;
    });
    mobile.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("click", function () { mobile.hidden = true; toggle.setAttribute("aria-expanded", "false"); });
    });
  }

  /* トップ：題字（巨大なロゴ）が見えている間は、ヘッダーの小さなロゴを隠す（同じロゴを2つ並べない） */
  var masthead = document.querySelector(".masthead-logo");
  if (masthead && "IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      document.body.classList.toggle("masthead-in-view", entries[0].isIntersecting);
    }).observe(masthead);
  }

  /* blog index filter */
  var tabs = el("cat-tabs"), grid = el("post-grid"), count = el("post-count");
  if (tabs && grid) {
    var buttons = tabs.querySelectorAll("button");
    function apply(cat) {
      var visible = 0;
      grid.querySelectorAll("li[data-cat]").forEach(function (li) {
        var on = cat === "all" || li.getAttribute("data-cat") === cat;
        li.hidden = !on;
        if (on) visible++;
      });
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-cat") === cat)); });
      if (count) count.textContent = visible + "件の記事";
      document.querySelectorAll(".global-nav a").forEach(function (a) {
        var c = new URL(a.href, location.href).searchParams.get("cat");
        var here = a.pathname === location.pathname && (c ? c === cat : cat === "all");
        if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      });
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        var cat = b.getAttribute("data-cat");
        apply(cat);
        try { history.replaceState(null, "", cat === "all" ? location.pathname : "?cat=" + encodeURIComponent(cat)); } catch (e) {}
      });
    });
    var initial = new URLSearchParams(location.search).get("cat");
    if (initial) apply(initial);
  }
})();
