/* BLUE COURT — 公開サイトの小さな動き（メニュー、試合日程、ブログの絞り込み）。
   試合日程は data/matches.json を読む。JSが動かなくても本文・記事一覧は読める。 */
(function () {
  "use strict";
  var LEAGUE = "https://www.jfl.or.jp/jfl-pc/view/s.php?a=2591&f=2026A001_spc.html";
  var TICKET = "https://ticket.yscc1986.net/";
  var EXT = '<svg class="ext" viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M6 3h7v7M13 3 4 12" fill="none" stroke="currentColor" stroke-width="1.6"/></svg><span class="visually-hidden">（新しいタブで開きます）</span>';

  function el(id) { return document.getElementById(id); }
  function safe(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function todayJst() {
    return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  }
  var WEEKDAY = { SUN: "日", MON: "月", TUE: "火", WED: "水", THU: "木", FRI: "金", SAT: "土" };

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

  /* schedule (top page only) */
  function fixture(m) {
    var home = m.location === "HOME";
    var url = home ? (m.ticketUrl || TICKET) : LEAGUE;
    var action = home ? "チケット情報" : "JFL公式日程";
    var day = Number(m.month) + "." + Number(m.day);
    return '<article class="fixture">' +
      '<div class="fixture-date"><strong>' + safe(day) + '</strong><span>' + safe(m.year) + ' ' + safe(m.weekday) + ' ' + safe(m.time) + '</span></div>' +
      '<div class="fixture-type"><span class="tag' + (home ? ' tag-home' : '') + '">' + (home ? "HOME" : "AWAY") + '</span><span>' + safe(m.round) + '</span></div>' +
      '<div class="fixture-main"><h3>Y.S.C.C.横浜<span class="vs">vs</span>' + safe(m.opponent) + '</h3>' +
      '<p>' + safe(m.venue) + '（' + safe(m.city) + '）</p></div>' +
      '<div class="fixture-action"><a class="btn ' + (home ? 'btn-primary' : 'btn-secondary') + ' btn-sm" href="' + safe(url) + '" target="_blank" rel="noopener noreferrer">' + action + EXT + '</a>' +
      (m.ticketStatus ? '<small>チケット: ' + safe(m.ticketStatus) + '（確認日時点）</small>' : '') + '</div>' +
      '</article>';
  }
  function nextHome(matches) {
    var card = el("next-card");
    if (!card) return;
    var home = matches.filter(function (m) { return m.location === "HOME"; })[0];
    if (!home) { card.hidden = true; return; }
    card.innerHTML = '<p class="label">次のホームゲーム</p>' +
      '<p class="next-date"><strong>' + Number(home.month) + '.' + Number(home.day) + '</strong><span>' + safe(home.weekday) + ' ' + safe(home.time) + ' KICK OFF</span></p>' +
      '<p class="next-match">Y.S.C.C.横浜 vs ' + safe(home.opponent) + '<small>' + safe(home.venue) + '／' + safe(home.round) + '</small></p>' +
      '<a href="' + safe(home.ticketUrl || TICKET) + '" target="_blank" rel="noopener noreferrer">公式チケット情報' + EXT + '</a>';
    card.hidden = false;
  }
  var list = el("match-list");
  if (list) {
    fetch("./data/matches.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw Error("matches"); return r.json(); })
      .then(function (data) {
        var today = todayJst();
        var matches = (data.matches || []).filter(function (m) { return m.date >= today; })
          .sort(function (a, b) { return a.date.localeCompare(b.date); });
        if (data.lastVerified && el("verified")) {
          var v = String(data.lastVerified).split("-");
          el("verified").textContent = Number(v[0]) + "年" + Number(v[1]) + "月" + Number(v[2]) + "日";
        }
        list.innerHTML = matches.length ? matches.slice(0, 5).map(fixture).join("") :
          '<p class="empty">掲載中の今後の試合はありません。<a href="' + LEAGUE + '" target="_blank" rel="noopener noreferrer">JFL公式日程</a>で最新情報をご確認ください。</p>';
        nextHome(matches);
      })
      .catch(function () {
        list.innerHTML = '<p class="empty">日程を読み込めませんでした。<a href="' + LEAGUE + '" target="_blank" rel="noopener noreferrer">JFL公式日程</a>でご確認ください。</p>';
      });
  }

  /* blog index filter */
  var tabs = el("cat-tabs"), grid = el("post-grid"), count = el("post-count");
  if (tabs && grid) {
    var buttons = tabs.querySelectorAll("button");
    function apply(cat) {
      var shown = 0;
      grid.querySelectorAll("li[data-cat]").forEach(function (li) {
        var on = cat === "all" || li.getAttribute("data-cat") === cat;
        li.hidden = !on;
        if (on) shown++;
      });
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-cat") === cat)); });
      if (count) count.textContent = shown + "件の記事";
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
