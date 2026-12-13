/* BLUE COURT — 公開サイトの小さな動き（メニュー、日付が過ぎた試合の非表示、ブログの絞り込み）。
   試合の表示そのものは scripts/daily_blog.py の build() が data/matches.json から書く。
   ここでは組み立てない（読み込み直後に空のヒーローが一瞬出るため。docs/design.md）。 */
(function () {
  "use strict";
  function el(id) { return document.getElementById(id); }
  function todayJst() {
    return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  }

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

  /* 公開後に日付が過ぎた試合を隠す（次に公開ボタンが押されるまで、ページは書き直されないため） */
  var today = todayJst();
  document.querySelectorAll("[data-until]").forEach(function (node) {
    if (node.getAttribute("data-until") < today) node.hidden = true;
  });
  var slots = document.querySelectorAll(".hero-slot");
  if (slots.length) {
    var shown = false;
    slots.forEach(function (slot) {
      var until = slot.getAttribute("data-until");
      var show = !shown && (until === null || until >= today);
      slot.hidden = !show;
      if (show) shown = true;
    });
  }
  var list = el("match-list");
  if (list) {
    var marked = false;
    list.querySelectorAll(".fx").forEach(function (row) {
      var next = !marked && !row.hidden && row.getAttribute("data-home") === "1";
      row.classList.toggle("is-next", next);
      if (next) marked = true;
    });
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
