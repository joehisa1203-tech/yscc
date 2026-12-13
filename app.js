/* HAMA — 公開サイトの小さな動き（メニュー、ブログの絞り込み、回るロゴの一時停止）。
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

  /* blog index: ヘッダーのメニューの ?cat= で絞り込む（一覧ページに切り替えの帯は置かない。docs/design.md） */
  var grid = el("post-grid");
  if (grid) {
    var cat = new URLSearchParams(location.search).get("cat") || "all";
    grid.querySelectorAll("li[data-cat]").forEach(function (li) {
      li.hidden = !(cat === "all" || li.getAttribute("data-cat") === cat);
    });
    document.querySelectorAll(".global-nav a").forEach(function (a) {
      var c = new URL(a.href, location.href).searchParams.get("cat");
      var here = a.pathname === location.pathname && (c ? c === cat : cat === "all");
      if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
  }

  /* 写真の無い記事の表紙（.logo-3d）は画面に入っている間だけ回す。一覧に何十枚も並ぶので、
     画面外まで回し続けると古い端末で重くなる */
  if ("IntersectionObserver" in window) {
    var spinners = document.querySelectorAll(".logo-3d");
    var watch = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { e.target.classList.toggle("is-paused", !e.isIntersecting); });
    });
    spinners.forEach(function (s) { watch.observe(s); });
  }
})();
