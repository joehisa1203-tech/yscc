/* HAMA — 公開サイトの小さな動き（メニュー、ブログの絞り込み）。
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
})();
