/* 下書きの本文エディタ（ブロック型）。設計は docs/admin.md「本文のブロック」。
   本文は「段落・見出し・箇条書き・この記事でわかること・画像」のブロックを並べたもの。
   - Enter で次の段落。日本語の変換中（isComposing）の Enter では分けない。
   - 空のブロックで「/」→ ブロックの種類を選ぶメニュー。「## 」で見出し、「- 」で箇条書き。
   - 左の「⋮⋮」でブロックのメニュー（上下へ移動・種類の変更・削除）。ドラッグで並べ替え。
   - 画像はメニュー・ドラッグ＆ドロップ・貼り付けで追加。ブラウザで縮めてから送る（長辺2000px・900KB以下）。
   - 編集は1.2秒止まると自動で保存する（公開はしない）。保存先は data-autosave。
   CSP は script-src 'self'。インラインのスクリプトは書かない。初期値は <script type="application/json">。 */
(function () {
  "use strict";
  var root = document.getElementById("blocks");
  var field = document.getElementById("blocks-field");
  var form = document.getElementById("draft-form");
  if (!root || !field || !form) return;

  var TYPES = {
    paragraph: { label: "段落", hint: "ふつうの文章" },
    heading: { label: "見出し", hint: "章のはじまり" },
    list: { label: "箇条書き", hint: "持ち物・手順など" },
    points: { label: "この記事でわかること", hint: "本文の前に置く要点" },
    image: { label: "画像", hint: "パソコン・スマホから選ぶ" }
  };
  var MAX_SIDE = 2000, MAX_BYTES = 900 * 1024;
  var state = "saved", timer = null, inflight = false, again = false;
  var blocks = [];

  // ---- data -----------------------------------------------------------------
  function uid() { return Math.random().toString(36).slice(2, 10); }
  function make(type, data) {
    var b = { id: uid(), type: type };
    if (type === "paragraph" || type === "heading") b.text = (data && data.text) || "";
    else if (type === "list" || type === "points") b.items = (data && data.items && data.items.length) ? data.items.slice() : [""];
    else if (type === "image") {
      b.key = data.key; b.url = data.url; b.alt = data.alt || ""; b.caption = data.caption || "";
      b.w = data.w; b.h = data.h; b.pending = !!data.pending; b.error = data.error || "";
    }
    return b;
  }
  function serialize() {
    return blocks.filter(function (b) { return !(b.type === "image" && !b.key); }).map(function (b) {
      if (b.type === "paragraph" || b.type === "heading") return { type: b.type, text: b.text };
      if (b.type === "list" || b.type === "points") return { type: b.type, items: b.items };
      return { type: "image", key: b.key, alt: b.alt, caption: b.caption };
    });
  }
  function indexOf(id) { for (var i = 0; i < blocks.length; i++) if (blocks[i].id === id) return i; return -1; }

  // ---- saving ---------------------------------------------------------------
  var stateEl = document.getElementById("save-state");
  function setState(next, text) {
    state = next;
    if (stateEl) { stateEl.textContent = text; stateEl.setAttribute("data-state", next); }
  }
  function changed() {
    field.value = JSON.stringify(serialize());
    setState("dirty", "未保存の変更があります");
    clearTimeout(timer);
    timer = setTimeout(save, 1200);
  }
  function save() {
    clearTimeout(timer);
    if (inflight) { again = true; return; }
    field.value = JSON.stringify(serialize());
    inflight = true;
    setState("saving", "保存中…");
    var data = new FormData(form);
    data.delete("action");
    fetch(root.getAttribute("data-autosave"), { method: "POST", body: data, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (res) {
        var t = new Date(res.savedAt);
        setState("saved", "保存済み " + ("0" + t.getHours()).slice(-2) + ":" + ("0" + t.getMinutes()).slice(-2) + "（未公開）");
        showProblems(res.problems || []);
      })
      .catch(function () { setState("error", "保存できませんでした。通信を確かめて「保存する」を押してください"); })
      .then(function () { inflight = false; if (again) { again = false; save(); } });
  }
  function showProblems(list) {
    var box = document.getElementById("check-result");
    if (!box) return;
    box.textContent = "";
    var head = document.createElement("p");
    head.className = "adm-check " + (list.length ? "error" : "ok");
    var strong = document.createElement("strong");
    strong.textContent = list.length ? "このままでは公開できません" : "公開できます";
    head.appendChild(strong);
    box.appendChild(head);
    if (list.length) {
      var ul = document.createElement("ul");
      ul.className = "adm-problems";
      list.forEach(function (p) { var li = document.createElement("li"); li.textContent = p; ul.appendChild(li); });
      box.appendChild(ul);
    }
  }
  // タイトル・要約・カテゴリー・トップの写真の説明も自動保存の対象にする。
  document.querySelectorAll('[form="draft-form"]').forEach(function (el) {
    if (el === field || el.type === "submit") return;
    el.addEventListener("input", changed);
    el.addEventListener("change", changed);
  });
  window.addEventListener("beforeunload", function (event) {
    if (state === "dirty" || state === "saving" || state === "error") { event.preventDefault(); event.returnValue = ""; }
  });
  form.addEventListener("submit", function () { field.value = JSON.stringify(serialize()); clearTimeout(timer); state = "saved"; });

  // ---- rendering ------------------------------------------------------------
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function grow(t) { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; }
  function area(cls, value, placeholder, label) {
    var t = el("textarea", cls);
    t.rows = 1; t.value = value || ""; t.placeholder = placeholder || "";
    t.setAttribute("aria-label", label);
    t.addEventListener("input", function () { grow(t); });
    return t;
  }

  function render(focusId, where) {
    root.textContent = "";
    blocks.forEach(function (b, i) { root.appendChild(renderBlock(b, i)); });
    root.appendChild(adder());
    root.querySelectorAll("textarea").forEach(grow);
    if (focusId) focusBlock(focusId, where);
  }

  function adder() {
    var b = el("button", "adm-blk-add", "＋ ブロックを追加");
    b.type = "button";
    b.addEventListener("click", function () { openMenu(b, blocks.length, null); });
    return b;
  }

  function renderBlock(b, i) {
    var row = el("div", "adm-blk adm-blk-" + b.type);
    row.setAttribute("data-id", b.id);
    var gutter = el("div", "adm-blk-gutter");
    var plus = el("button", "adm-blk-btn", "＋");
    plus.type = "button"; plus.title = "下にブロックを追加";
    plus.setAttribute("aria-label", "下にブロックを追加");
    plus.addEventListener("click", function () { openMenu(plus, indexOf(b.id) + 1, null); });
    var handle = el("button", "adm-blk-btn adm-blk-handle", "⋮⋮");
    handle.type = "button"; handle.title = "ドラッグで移動／クリックでメニュー";
    handle.setAttribute("aria-label", TYPES[b.type].label + "のメニュー");
    handle.draggable = true;
    handle.addEventListener("click", function () { openBlockMenu(handle, b); });
    handle.addEventListener("dragstart", function (e) {
      e.dataTransfer.setData("text/x-hama-block", b.id);
      e.dataTransfer.effectAllowed = "move";
      row.classList.add("is-dragging");
    });
    handle.addEventListener("dragend", function () { row.classList.remove("is-dragging"); clearDrop(); });
    gutter.appendChild(plus); gutter.appendChild(handle);
    row.appendChild(gutter);
    var body = el("div", "adm-blk-body");
    row.appendChild(body);

    if (b.type === "paragraph" || b.type === "heading") {
      var t = area("adm-blk-text", b.text,
        b.type === "heading" ? "見出し" : (blocks.length === 1 ? "本文を書く（「/」でブロックを選ぶ）" : "「/」でブロックを選ぶ"),
        TYPES[b.type].label);
      t.addEventListener("input", function () {
        // 日本語入力中は「/」が「／」で入ることがある。確定した「/」「／」だけの段落でもメニューを開く。
        if (b.type === "paragraph" && (t.value === "/" || t.value === "／")) { t.value = ""; b.text = ""; openMenu(t, indexOf(b.id), b); return; }
        b.text = t.value; shortcut(b, t); changed();
      });
      t.addEventListener("keydown", function (e) { textKeys(e, b, t); });
      t.addEventListener("paste", function (e) { pasteInto(e, b, t); });
      body.appendChild(t);
    } else if (b.type === "list" || b.type === "points") {
      if (b.type === "points") body.appendChild(el("p", "adm-blk-label", "この記事でわかること"));
      var ul = el("ul", "adm-blk-items");
      b.items.forEach(function (item, n) {
        var li = el("li");
        var t2 = area("adm-blk-text", item, "項目", TYPES[b.type].label + " " + (n + 1));
        t2.addEventListener("input", function () { b.items[n] = t2.value.replace(/\n/g, " "); changed(); });
        t2.addEventListener("keydown", function (e) { itemKeys(e, b, n, t2); });
        li.appendChild(t2);
        ul.appendChild(li);
      });
      body.appendChild(ul);
    } else if (b.type === "image") {
      body.appendChild(renderImage(b));
    }
    row.addEventListener("dragover", function (e) {
      if (!dragKind(e)) return;
      e.preventDefault();
      var r = row.getBoundingClientRect();
      clearDrop();
      row.classList.add(e.clientY < r.top + r.height / 2 ? "drop-before" : "drop-after");
    });
    row.addEventListener("drop", function (e) {
      var kind = dragKind(e);
      if (!kind) return;
      e.preventDefault();
      var r = row.getBoundingClientRect();
      var at = indexOf(b.id) + (e.clientY < r.top + r.height / 2 ? 0 : 1);
      clearDrop();
      if (kind === "block") moveTo(e.dataTransfer.getData("text/x-hama-block"), at);
      else addFiles(e.dataTransfer.files, at);
    });
    return row;
  }

  function renderImage(b) {
    var fig = el("figure", "adm-blk-figure");
    if (b.pending) fig.appendChild(el("div", "adm-blk-pending", "画像を送っています…"));
    else if (b.error) fig.appendChild(el("div", "adm-blk-pending is-error", b.error));
    else {
      var img = el("img");
      img.src = b.url; img.alt = b.alt; img.loading = "lazy";
      if (b.w && b.h) { img.width = b.w; img.height = b.h; }
      fig.appendChild(img);
    }
    if (!b.key) return fig;
    var alt = el("input", "adm-blk-alt");
    alt.value = b.alt; alt.maxLength = 200;
    alt.placeholder = "画像の説明（必須）: 何が写っているかを一文で";
    alt.setAttribute("aria-label", "画像の説明（代替テキスト）");
    alt.addEventListener("input", function () { b.alt = alt.value; changed(); });
    var cap = el("input", "adm-blk-caption");
    cap.value = b.caption; cap.maxLength = 120;
    cap.placeholder = "注記・クレジット（任意。画像の下に小さく表示）";
    cap.setAttribute("aria-label", "画像の注記・クレジット");
    cap.addEventListener("input", function () { b.caption = cap.value; changed(); });
    fig.appendChild(alt); fig.appendChild(cap);
    return fig;
  }

  function focusBlock(id, where) {
    var row = root.querySelector('[data-id="' + id + '"]');
    if (!row) return;
    var fields = row.querySelectorAll("textarea, input");
    if (!fields.length) { var h = row.querySelector(".adm-blk-handle"); if (h) h.focus(); return; }
    var t = where === "end" || typeof where === "number" ? fields[fields.length - 1] : fields[0];
    if (typeof where === "object" && where && where.item != null) t = fields[where.item] || t;
    t.focus();
    var pos = typeof where === "number" ? where : (where === "end" || (where && where.end)) ? t.value.length : 0;
    if (t.setSelectionRange) t.setSelectionRange(pos, pos);
  }

  // ---- editing --------------------------------------------------------------
  function insert(at, block, focusWhere) {
    blocks.splice(at, 0, block);
    render(block.id, focusWhere || "start");
    changed();
  }
  function remove(b, focusPrev) {
    var i = indexOf(b.id);
    blocks.splice(i, 1);
    if (!blocks.length) blocks.push(make("paragraph"));
    var target = blocks[Math.max(0, focusPrev ? i - 1 : Math.min(i, blocks.length - 1))];
    render(target.id, "end");
    changed();
  }
  function setType(b, type) {
    var i = indexOf(b.id), next;
    var text = b.type === "paragraph" || b.type === "heading" ? b.text : (b.items || []).join("\n");
    if (type === "paragraph" || type === "heading") next = make(type, { text: text.replace(/\n/g, " ") });
    else next = make(type, { items: text ? text.split("\n") : [""] });
    blocks[i] = next;
    render(next.id, "end");
    changed();
  }
  function move(b, step) {
    var i = indexOf(b.id), j = i + step;
    if (j < 0 || j >= blocks.length) return;
    blocks.splice(i, 1);
    blocks.splice(j, 0, b);
    render(b.id, "end");
    changed();
  }
  function moveTo(id, at) {
    var i = indexOf(id);
    if (i < 0) return;
    var b = blocks.splice(i, 1)[0];
    if (at > i) at -= 1;
    blocks.splice(at, 0, b);
    render(b.id, "end");
    changed();
  }

  function shortcut(b, t) {
    if (b.type !== "paragraph") return;
    var m = /^(#{1,3} |- )/.exec(t.value);
    if (!m) return;
    var rest = t.value.slice(m[0].length);
    var type = m[0].charAt(0) === "#" ? "heading" : "list";
    var i = indexOf(b.id);
    blocks[i] = make(type, type === "heading" ? { text: rest } : { items: [rest] });
    render(blocks[i].id, "end");
  }

  function composing(e) { return e.isComposing || e.keyCode === 229; }

  function textKeys(e, b, t) {
    if (composing(e)) return;
    var i = indexOf(b.id);
    if (e.key === "/" && t.value === "" ) { e.preventDefault(); openMenu(t, i, b); return; }
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); move(b, e.key === "ArrowUp" ? -1 : 1); return; }
    if (e.key === "Enter") {
      e.preventDefault();
      var before = t.value.slice(0, t.selectionStart), after = t.value.slice(t.selectionEnd);
      b.text = before;
      insert(i + 1, make("paragraph", { text: after }), "start");
      return;
    }
    if (e.key === "Backspace" && t.selectionStart === 0 && t.selectionEnd === 0) {
      var prev = blocks[i - 1];
      if (b.type === "heading") { e.preventDefault(); setType(b, "paragraph"); focusBlock(b.id, 0); return; }
      if (!prev) return;
      if (prev.type === "paragraph" || prev.type === "heading") {
        e.preventDefault();
        var join = prev.text.length;
        prev.text += t.value;
        blocks.splice(i, 1);
        render(prev.id, join);
        changed();
      } else if (t.value === "") {
        e.preventDefault();
        remove(b, true);
      }
      return;
    }
    if (e.key === "ArrowUp" && t.selectionStart === 0 && i > 0) { e.preventDefault(); focusBlock(blocks[i - 1].id, "end"); }
    if (e.key === "ArrowDown" && t.selectionEnd === t.value.length && i < blocks.length - 1) { e.preventDefault(); focusBlock(blocks[i + 1].id, "start"); }
  }

  function itemKeys(e, b, n, t) {
    if (composing(e)) return;
    var i = indexOf(b.id);
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); move(b, e.key === "ArrowUp" ? -1 : 1); return; }
    if (e.key === "Enter") {
      e.preventDefault();
      if (t.value === "" ) {
        // 空の項目で Enter → 箇条書きを抜けて段落へ（Notion と同じ）
        b.items.splice(n, 1);
        if (!b.items.length) { blocks[i] = make("paragraph"); render(blocks[i].id, "start"); changed(); return; }
        insert(i + 1, make("paragraph"), "start");
        return;
      }
      var after = t.value.slice(t.selectionEnd);
      b.items[n] = t.value.slice(0, t.selectionStart);
      b.items.splice(n + 1, 0, after);
      render(b.id, { item: n + 1 });
      changed();
      return;
    }
    if (e.key === "Backspace" && t.selectionStart === 0 && t.selectionEnd === 0) {
      e.preventDefault();
      if (n === 0 && b.items.length === 1) { blocks[i] = make("paragraph", { text: t.value }); render(blocks[i].id, 0); changed(); return; }
      if (n === 0) return;
      var join = b.items[n - 1].length;
      b.items[n - 1] += t.value;
      b.items.splice(n, 1);
      render(b.id, { item: n - 1 });
      var f = root.querySelector('[data-id="' + b.id + '"]').querySelectorAll("textarea")[n - 1];
      f.setSelectionRange(join, join);
      changed();
      return;
    }
    if (e.key === "ArrowUp" && t.selectionStart === 0) {
      e.preventDefault();
      if (n > 0) focusBlock(b.id, { item: n - 1, end: true }); else if (i > 0) focusBlock(blocks[i - 1].id, "end");
    }
    if (e.key === "ArrowDown" && t.selectionEnd === t.value.length) {
      e.preventDefault();
      if (n < b.items.length - 1) focusBlock(b.id, { item: n + 1 }); else if (i < blocks.length - 1) focusBlock(blocks[i + 1].id, "start");
    }
  }

  function pasteInto(e, b, t) {
    var files = imageFiles(e.clipboardData && e.clipboardData.files);
    if (files.length) { e.preventDefault(); addFiles(files, indexOf(b.id) + 1); return; }
    var text = e.clipboardData && e.clipboardData.getData("text/plain");
    if (!text || text.indexOf("\n") < 0) return;
    // 複数の段落を貼ると、段落ごとのブロックに分ける。
    e.preventDefault();
    var parts = text.replace(/\r\n/g, "\n").split(/\n\s*\n|\n/).map(function (s) { return s.trim(); }).filter(Boolean);
    var before = t.value.slice(0, t.selectionStart), after = t.value.slice(t.selectionEnd);
    b.text = before + parts.shift();
    var i = indexOf(b.id), last = b;
    parts.forEach(function (p) { last = make("paragraph", { text: p }); blocks.splice(++i, 0, last); });
    var caret = last.text.length;
    last.text += after;
    render(last.id, caret);
    changed();
  }

  // ---- menus ----------------------------------------------------------------
  var menu = null;
  function closeMenu() {
    if (menu) { menu.remove(); menu = null; document.removeEventListener("mousedown", outside, true); }
  }
  function outside(e) { if (menu && !menu.contains(e.target)) closeMenu(); }
  function popup(anchor, items) {
    closeMenu();
    menu = el("div", "adm-blk-menu");
    menu.setAttribute("role", "menu");
    items.forEach(function (it) {
      var btn = el("button", "adm-blk-menu-item" + (it.danger ? " is-danger" : ""));
      btn.type = "button";
      btn.setAttribute("role", "menuitem");
      btn.appendChild(el("span", null, it.label));
      if (it.hint) btn.appendChild(el("small", null, it.hint));
      btn.addEventListener("click", function () { closeMenu(); it.run(); });
      menu.appendChild(btn);
    });
    menu.addEventListener("keydown", function (e) {
      var list = Array.prototype.slice.call(menu.querySelectorAll("button"));
      var k = list.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); list[(k + 1) % list.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); list[(k - 1 + list.length) % list.length].focus(); }
      if (e.key === "Escape") { e.preventDefault(); closeMenu(); anchor.focus(); }
    });
    var r = anchor.getBoundingClientRect(), host = root.getBoundingClientRect();
    menu.style.top = (r.bottom - host.top + 4) + "px";
    menu.style.left = Math.max(0, r.left - host.left) + "px";
    root.appendChild(menu);
    menu.querySelector("button").focus();
    document.addEventListener("mousedown", outside, true);
  }
  // 追加メニュー。replace があれば、その空のブロックを選んだ種類に置き換える。
  function openMenu(anchor, at, replace) {
    popup(anchor, Object.keys(TYPES).map(function (type) {
      return { label: TYPES[type].label, hint: TYPES[type].hint, run: function () {
        if (type === "image") { pickImage(replace ? indexOf(replace.id) : at, replace); return; }
        if (replace) { setType(replace, type); return; }
        insert(at, make(type), "start");
      } };
    }));
  }
  function openBlockMenu(anchor, b) {
    var items = [
      { label: "上へ移動", hint: "Alt + ↑", run: function () { move(b, -1); } },
      { label: "下へ移動", hint: "Alt + ↓", run: function () { move(b, 1); } }
    ];
    if (b.type !== "image") {
      Object.keys(TYPES).forEach(function (type) {
        if (type !== "image" && type !== b.type) items.push({ label: TYPES[type].label + "に変える", run: function () { setType(b, type); } });
      });
    }
    items.push({ label: "削除", danger: true, run: function () { remove(b, true); } });
    popup(anchor, items);
  }

  // ---- images ---------------------------------------------------------------
  function imageFiles(list) {
    return Array.prototype.filter.call(list || [], function (f) { return /^image\//.test(f.type); });
  }
  function pickImage(at, replace) {
    var input = el("input");
    input.type = "file"; input.accept = "image/*"; input.multiple = true;
    input.addEventListener("change", function () {
      if (replace && !replace.text) blocks.splice(indexOf(replace.id), 1);
      addFiles(input.files, Math.min(at, blocks.length));
    });
    input.click();
  }
  function addFiles(list, at) {
    imageFiles(list).forEach(function (file, n) {
      var b = make("image", { pending: true });
      blocks.splice(at + n, 0, b);
      upload(file, b);
    });
    render();
  }
  function shrink(file) {
    if (!window.createImageBitmap) return Promise.resolve(file);
    return createImageBitmap(file, { imageOrientation: "from-image" }).then(function (bmp) {
      var scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
      var c = document.createElement("canvas");
      c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(bmp, 0, 0, c.width, c.height);
      function encode(q) {
        return new Promise(function (ok) { c.toBlob(ok, "image/jpeg", q); }).then(function (blob) {
          return blob.size > MAX_BYTES && q > 0.5 ? encode(q - 0.1) : blob;
        });
      }
      return encode(0.86);
    }, function () { return file; });
  }
  function upload(file, b) {
    shrink(file).then(function (blob) {
      if (blob.size > MAX_BYTES) throw new Error("画像が大きすぎます。小さくしてから入れてください");
      var data = new FormData();
      data.append("csrf", form.querySelector('input[name="csrf"]').value);
      data.append("image", blob, "image.jpg");
      return fetch(root.getAttribute("data-upload"), { method: "POST", body: data, credentials: "same-origin" });
    }).then(function (r) {
      return r.json().catch(function () { return { error: "画像を受け取れませんでした（" + r.status + "）" }; });
    }).then(function (res) {
      if (res.error) throw new Error(res.error);
      b.pending = false; b.key = res.key; b.url = res.url; b.w = res.w; b.h = res.h;
      render(b.id);
      changed();
    }).catch(function (err) {
      b.pending = false;
      b.error = (err && err.message && !/^\d+$/.test(err.message)) ? err.message : "画像を送れませんでした";
      render();
    });
  }

  // ファイルを本文の空いている所に落としても入るように。
  function dragKind(e) {
    var types = Array.prototype.slice.call(e.dataTransfer ? e.dataTransfer.types : []);
    if (types.indexOf("text/x-hama-block") >= 0) return "block";
    if (types.indexOf("Files") >= 0) return "files";
    return "";
  }
  function clearDrop() {
    root.querySelectorAll(".drop-before, .drop-after").forEach(function (n) { n.classList.remove("drop-before", "drop-after"); });
  }
  root.addEventListener("dragover", function (e) { if (dragKind(e)) e.preventDefault(); });
  root.addEventListener("drop", function (e) {
    if (e.defaultPrevented || !dragKind(e)) return;
    e.preventDefault();
    clearDrop();
    if (dragKind(e) === "files") addFiles(e.dataTransfer.files, blocks.length);
  });

  // ---- start ----------------------------------------------------------------
  var initial = [];
  try { initial = JSON.parse(document.getElementById("blocks-data").textContent || "[]"); } catch (err) { initial = []; }
  blocks = initial.map(function (b) { return make(b.type, b); });
  if (!blocks.length) blocks.push(make("paragraph"));
  render();
  document.querySelectorAll("textarea[data-grow]").forEach(function (t) {
    grow(t);
    t.addEventListener("input", function () { grow(t); });
    t.addEventListener("keydown", function (e) { if (e.key === "Enter" && !composing(e)) e.preventDefault(); });
  });
})();
