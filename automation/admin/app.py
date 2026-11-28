"""BLUE COURT admin screen: log in, check the daily draft, press 公開.

Served by gunicorn on 127.0.0.1:${ADMIN_PORT}; nginx forwards https://yscc.joeai.co.jp/admin/
to it. Every route lives under /admin/ so nginx needs a single location.
設計と理由は docs/admin.md。
"""
from __future__ import annotations

import hmac
import secrets
import time
from datetime import timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from markupsafe import escape
from werkzeug.middleware.proxy_fix import ProxyFix

from automation.app import config, drafts, writer

from . import auth

PREFIX = "/admin"
# パスワードが通ってから6桁を入れるまでの猶予。過ぎたらパスワードからやり直し。
PENDING_SECONDS = 5 * 60


def create_app(throttle: auth.Throttle | None = None) -> Flask:
    app = Flask(__name__, static_url_path=PREFIX + "/static")
    # nginx が X-Forwarded-For を $remote_addr で上書きして渡す（1段だけ信用する）。
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.config.update(
        SECRET_KEY=auth.session_secret(),
        SESSION_COOKIE_NAME="bc_admin",
        SESSION_COOKIE_PATH=PREFIX,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=config.ADMIN_COOKIE_SECURE,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    limiter = throttle or auth.Throttle()

    # --- security plumbing --------------------------------------------------

    @app.after_request
    def headers(response: Response) -> Response:
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Cache-Control"] = "no-store"
        # JS は使わない。プレビューは記事ページの <style> を含むので style だけ inline を許す。
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'none'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
        )
        return response

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not sent or not hmac.compare_digest(sent, session.get("csrf", "")):
                abort(400, "フォームの有効期限が切れました。ページを開き直してください")

    def current_user() -> str | None:
        name = session.get("user")
        if not name:
            return None
        # パスワード変更・アカウント削除で、それ以前のログインを無効にする。
        if auth.generation(name) != session.get("gen"):
            session.clear()
            return None
        return name

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            g.user = user
            return view(*args, **kwargs)
        return wrapped

    def client_ip() -> str:
        return request.remote_addr or "unknown"

    # --- login --------------------------------------------------------------

    @app.route(PREFIX + "/login", methods=["GET", "POST"])
    def login():
        # POST 以外（GET・HEAD）はログイン画面を返すだけ。以前は GET 以外をすべて
        # ログイン試行として扱い、HEAD（死活監視など）が失敗回数に数えられて
        # 正しい利用者まで15分締め出されうる状態だった（2026-11-28 本番反映時に発見）。
        if request.method != "POST":
            if current_user():
                return redirect(url_for("dashboard"))
            return render_template("login.html", error=None, no_users=not auth.load_users())
        name = request.form.get("username", "").strip()[:40]
        password = request.form.get("password", "")[:200]
        keys = ("ip:" + client_ip(), "user:" + name)
        if limiter.blocked(*keys):
            print(f"[ADMIN] login blocked (too many failures) user={name!r} ip={client_ip()}")
            return render_template("login.html", no_users=False,
                                   error="失敗が続いたため、しばらくログインできません。15分ほど待ってください"), 429
        entry = auth.verify(name, password)
        if entry is None:
            limiter.fail(*keys)
            print(f"[ADMIN] login failed user={name!r} ip={client_ip()}")
            return render_template("login.html", no_users=False,
                                   error="名前かパスワードが違います"), 401
        if not entry.get("totp"):
            # 二段階認証は必須。未登録のアカウントはパスワードが合ってもログインさせない。
            print(f"[ADMIN] login refused (no two-factor) user={name!r} ip={client_ip()}")
            return render_template("login.html", no_users=False,
                                   error="このアカウントは二段階認証が未設定です。管理者に「再設定URL」を作ってもらってください"), 403
        # パスワードはここまで。ログイン済みにはせず、6桁の確認待ちとして覚えておく。
        # 失敗回数はまだ消さない（パスワードを知る人がコードを総当たりする場合も数える）。
        session.clear()  # ログイン前のセッションを引き継がない
        session["pending"] = {"user": name, "gen": int(entry.get("generation", 0)), "at": time.time()}
        return redirect(url_for("login_code"))

    def pending_login() -> dict | None:
        pending = session.get("pending")
        if not pending or time.time() - float(pending.get("at", 0)) > PENDING_SECONDS:
            return None
        if auth.generation(pending.get("user", "")) != pending.get("gen"):
            return None
        return pending

    @app.route(PREFIX + "/login/code", methods=["GET", "POST"])
    def login_code():
        pending = pending_login()
        if pending is None:
            session.clear()
            return redirect(url_for("login"))
        name = pending["user"]
        if request.method != "POST":
            return render_template("login_code.html", error=None)
        keys = ("ip:" + client_ip(), "user:" + name)
        if limiter.blocked(*keys):
            session.clear()
            print(f"[ADMIN] login blocked (too many failures) user={name!r} ip={client_ip()}")
            return render_template("login.html", no_users=False,
                                   error="失敗が続いたため、しばらくログインできません。15分ほど待ってください"), 429
        if not auth.verify_totp(name, request.form.get("code", "")[:20]):
            limiter.fail(*keys)
            print(f"[ADMIN] two-factor failed user={name!r} ip={client_ip()}")
            return render_template("login_code.html",
                                   error="コードが違うか、すでに使われたコードです。次に表示される6桁を入力してください"), 401
        limiter.clear(*keys)
        session.clear()
        session.permanent = True
        session["user"] = name
        session["gen"] = pending["gen"]
        print(f"[ADMIN] login ok user={name!r} ip={client_ip()}")
        return redirect(url_for("dashboard"))

    @app.post(PREFIX + "/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # --- dashboard ----------------------------------------------------------

    @app.get(PREFIX + "/")
    @login_required
    def dashboard():
        items = drafts.load()
        for item in items:
            item["problems"] = drafts.problems(item)
        posts = drafts.load_posts()
        today = drafts.publisher.today_jst()
        has_today = any(p.get("date") == today for p in posts) or any(d["date"] == today for d in items)
        return render_template("dashboard.html", drafts=items, posts=posts[:40], today=today,
                               has_today=has_today, base=base_url())

    @app.get(PREFIX)
    def root():
        return redirect(url_for("dashboard"))

    @app.post(PREFIX + "/drafts/new")
    @login_required
    def new_draft():
        created = drafts.create_today()
        if created:
            flash(f"今日の下書きを作りました（{created['note']}）", "ok")
            return redirect(url_for("draft", draft_id=created["id"]))
        flash("今日の記事か下書きがすでにあります", "error")
        return redirect(url_for("dashboard"))

    @app.post(PREFIX + "/rebuild")
    @login_required
    def rebuild():
        with drafts.lock():
            result = drafts.publisher.rebuild_and_ship("content: rebuild BLUE COURT site")
        flash("公開サイトを書き出し直しました。" + result["git"], "ok" if result["pushed"] else "error")
        return redirect(url_for("dashboard"))

    # --- one draft ----------------------------------------------------------

    def load_draft(draft_id: str) -> dict:
        try:
            return drafts.get(draft_id)
        except drafts.DraftError:
            abort(404)

    @app.get(PREFIX + "/drafts/<draft_id>")
    @login_required
    def draft(draft_id):
        item = load_draft(draft_id)
        has_photo = bool(item.get("photo")) and drafts.photo_path(draft_id).exists()
        return render_template("draft.html", d=item, problems=drafts.problems(item),
                               categories=writer.EDIT_CATEGORIES, has_photo=has_photo,
                               body_text="\n\n".join(item.get("body", [])))

    @app.post(PREFIX + "/drafts/<draft_id>")
    @login_required
    def save_draft(draft_id):
        load_draft(draft_id)
        form = request.form
        body = [p for p in form.get("body", "").replace("\r\n", "\n").split("\n\n")]
        found = drafts.update(draft_id, form.get("category", ""), form.get("headline", ""),
                              form.get("summary", ""), body,
                              alt=form.get("alt"), credit=form.get("credit"))
        if form.get("action") != "publish":
            flash("保存しました（まだ公開していません）" if not found
                  else "保存しました。ただしこのままでは公開できません", "ok" if not found else "error")
            return redirect(url_for("draft", draft_id=draft_id))
        try:
            result = drafts.publish(draft_id)
        except drafts.DraftError as error:
            flash(str(error), "error")
            return redirect(url_for("draft", draft_id=draft_id))
        print(f"[ADMIN] published {draft_id} by {g.user!r}")
        flash("公開しました。" + result["git"], "ok" if result["pushed"] else "error")
        return redirect(url_for("dashboard"))

    @app.post(PREFIX + "/drafts/<draft_id>/regenerate")
    @login_required
    def regenerate(draft_id):
        load_draft(draft_id)
        try:
            title = drafts.regenerate(draft_id)
            flash(f"AIが書き直しました: {title}", "ok")
        except drafts.DraftError as error:
            flash(str(error), "error")
        return redirect(url_for("draft", draft_id=draft_id))

    @app.get(PREFIX + "/drafts/<draft_id>/preview")
    @login_required
    def preview(draft_id):
        item = load_draft(draft_id)
        post = drafts.to_post(item)
        marker = "assets/__draft_photo__"
        if item.get("photo") and drafts.photo_path(draft_id).exists():
            post["hero"] = {"src": marker, "alt": item["photo"].get("alt", ""),
                            "credit": item["photo"].get("credit", "")}
        html = drafts.publisher.load_daily_blog().page(post)
        photo_url = url_for("draft_photo", draft_id=draft_id)
        html = html.replace("../" + str(escape(marker)), photo_url)
        # 記事ページは /blog/ からの相対パスで CSS を読むので、基準を合わせる。
        html = html.replace("<head>", '<head><base href="/blog/">', 1)
        banner = ('<div style="background:var(--orange);color:var(--navy);font-weight:800;padding:10px 16px;'
                  'position:sticky;top:0;z-index:99">プレビュー（未公開）— この画面は公開サイトには出ていません</div>')
        html = html.replace("<body>", "<body>" + banner, 1)
        return Response(html, mimetype="text/html")

    @app.get(PREFIX + "/drafts/<draft_id>/photo")
    @login_required
    def draft_photo(draft_id):
        path = drafts.photo_path(draft_id)
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="image/jpeg", max_age=0)

    @app.post(PREFIX + "/drafts/<draft_id>/photo/remove")
    @login_required
    def remove_photo(draft_id):
        load_draft(draft_id)
        drafts.remove_photo(draft_id)
        flash("写真を外しました", "ok")
        return redirect(url_for("draft", draft_id=draft_id))

    @app.get(PREFIX + "/drafts/<draft_id>/photos")
    @login_required
    def choose_photo(draft_id):
        item = load_draft(draft_id)
        if not config.drive_configured():
            flash(f"Google Drive が設定されていません（{config.drive_status()}）", "error")
            return redirect(url_for("draft", draft_id=draft_id))
        from automation.app import drive_photos
        try:
            images = drive_photos.folder_images()
        except Exception as error:
            images = None
            print(f"[ADMIN] Drive list failed: {error}")
        if images is None:
            flash("Google Drive のフォルダに届きませんでした", "error")
            return redirect(url_for("draft", draft_id=draft_id))
        used = {e["fileId"]: e for e in drive_photos.load_ledger().get("photos", [])}
        others = drafts.photo_on_drafts([d for d in drafts.load() if d["id"] != draft_id])
        return render_template("photos.html", d=item, images=images, used=used, others=others)

    @app.post(PREFIX + "/drafts/<draft_id>/photos")
    @login_required
    def set_photo(draft_id):
        load_draft(draft_id)
        try:
            drafts.set_photo(draft_id, request.form.get("file_id", ""),
                             request.form.get("name", "")[:200])
            flash("写真を差し替えました。代替テキストを写真に合わせて直してください", "ok")
        except drafts.DraftError as error:
            flash(str(error), "error")
        return redirect(url_for("draft", draft_id=draft_id))

    @app.get(PREFIX + "/drive/<file_id>/thumb")
    @login_required
    def thumb(file_id):
        if not drafts.ID_RE.match(file_id):
            abort(404)
        cache = config.ADMIN_DATA_DIR / "thumbs" / f"{file_id}.jpg"
        if not cache.exists():
            from automation.app import drive_photos
            try:
                data = drive_photos.thumbnail_jpeg(
                    drive_photos.download(drive_photos.build_service(), file_id))
            except Exception as error:
                print(f"[ADMIN] thumbnail failed for {file_id}: {type(error).__name__}")
                abort(404)
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(data)
        return send_file(cache, mimetype="image/jpeg", max_age=0)

    # --- unpublish ----------------------------------------------------------

    def load_post(post_id: str) -> dict:
        post = next((p for p in drafts.load_posts() if p["id"] == post_id), None)
        if post is None:
            abort(404)
        return post

    @app.get(PREFIX + "/posts/<post_id>/unpublish")
    @login_required
    def confirm_unpublish(post_id):
        return render_template("unpublish.html", post=load_post(post_id), base=base_url())

    @app.post(PREFIX + "/posts/<post_id>/unpublish")
    @login_required
    def unpublish(post_id):
        load_post(post_id)
        try:
            result = drafts.unpublish(post_id)
        except drafts.DraftError as error:
            flash(str(error), "error")
            return redirect(url_for("dashboard"))
        print(f"[ADMIN] unpublished {post_id} by {g.user!r}")
        flash("非公開にしました（下書きに戻しました）。" + result["git"], "ok" if result["pushed"] else "error")
        return redirect(url_for("dashboard"))

    # --- users and invitations ---------------------------------------------
    # クライアントが使うので、アカウントの作成・再設定は招待URLだけで完結させる（ターミナル不要）。
    # 招待URLは画面に一度だけ表示する。flash（=署名付きCookie。中身は読める）には入れない。

    @app.get(PREFIX + "/users")
    @login_required
    def users_page():
        invites = sorted(auth.load_invites().items(), key=lambda kv: kv[1].get("createdAt", ""))
        return render_template("users.html", users=sorted(auth.load_users().items()),
                               invites=invites, now=time.time())

    def show_invite(name: str, reset: bool):
        try:
            token = auth.create_invite(name, g.user)
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("users_page"))
        print(f"[ADMIN] invite created for {name!r} (reset={reset}) by {g.user!r}")
        return render_template("invite_created.html", name=name, reset=reset,
                               url=base_url() + "admin/invite/" + token, hours=auth.INVITE_HOURS)

    @app.post(PREFIX + "/users/invite")
    @login_required
    def invite_user():
        name = request.form.get("name", "").strip()
        if name in auth.load_users():
            flash(f"{name} はすでにいます。パスワードや認証アプリを作り直すときは、一覧の「再設定URLを作る」を使ってください", "error")
            return redirect(url_for("users_page"))
        return show_invite(name, reset=False)

    @app.post(PREFIX + "/users/<name>/reset")
    @login_required
    def reset_user(name):
        if name not in auth.load_users():
            abort(404)
        return show_invite(name, reset=True)

    @app.post(PREFIX + "/users/<name>/remove")
    @login_required
    def remove_user(name):
        users = auth.load_users()
        if name not in users:
            abort(404)
        if name == g.user:
            flash("自分自身は削除できません", "error")
        elif len(users) <= 1:
            flash("最後の1人は削除できません", "error")
        else:
            auth.remove_user(name)
            print(f"[ADMIN] user {name!r} removed by {g.user!r}")
            flash(f"{name} を削除しました（ログイン中でも次の操作でログアウトされます）", "ok")
        return redirect(url_for("users_page"))

    @app.post(PREFIX + "/invites/<key>/revoke")
    @login_required
    def revoke_invite(key):
        if auth.revoke_invite(key):
            print(f"[ADMIN] invite {key[:8]} revoked by {g.user!r}")
            flash("招待URLを取り消しました", "ok")
        return redirect(url_for("users_page"))

    # --- invitation landing (no login) ---------------------------------------

    @app.route(PREFIX + "/invite/<token>", methods=["GET", "POST"])
    def invite(token):
        keys = ("ip:" + client_ip(),)
        if limiter.blocked(*keys):
            return render_template("invite_invalid.html", blocked=True), 429
        entry = auth.find_invite(token)
        if entry is None:
            # 鍵は推測できない長さだが、総当たりの試行はログインと同じ回数制限に数える。
            limiter.fail(*keys)
            print(f"[ADMIN] invalid invite link ip={client_ip()}")
            return render_template("invite_invalid.html", blocked=False), 404
        error = None
        if request.method == "POST":
            step = request.form.get("step")
            if step == "password":
                try:
                    auth.start_enrollment(token, request.form.get("password", "")[:200],
                                          request.form.get("confirm", "")[:200])
                    return redirect(url_for("invite", token=token))
                except ValueError as problem:
                    error = str(problem)
            elif step == "restart":
                auth.restart_enrollment(token)
                return redirect(url_for("invite", token=token))
            elif step == "code":
                name = auth.finish_enrollment(token, request.form.get("code", "")[:20])
                if name:
                    session.clear()
                    session.permanent = True
                    session["user"] = name
                    session["gen"] = auth.generation(name)
                    print(f"[ADMIN] invite completed user={name!r} ip={client_ip()}")
                    flash("設定が終わりました。次回からは名前・パスワード・認証アプリの6桁でログインします", "ok")
                    return redirect(url_for("dashboard"))
                limiter.fail(*keys)
                error = "6桁が一致しません。認証アプリに今表示されている6桁を入力してください"
            entry = auth.find_invite(token) or entry
        if entry.get("totp"):
            import segno
            uri = auth.totp_uri(entry["name"], entry["totp"])
            qr = segno.make(uri, error="m").svg_data_uri(scale=5, dark="#081b36", light="#ffffff")
            key = " ".join(entry["totp"][i:i + 4] for i in range(0, len(entry["totp"]), 4))
            return render_template("invite_code.html", entry=entry, qr=qr, key=key, error=error), \
                (401 if error else 200)
        return render_template("invite_password.html", entry=entry, error=error,
                               min_password=auth.MIN_PASSWORD), (400 if error else 200)

    @app.errorhandler(400)
    @app.errorhandler(404)
    def error_page(error):
        return render_template("error.html", error=error), error.code

    return app


def base_url() -> str:
    import os
    base = os.environ.get("SITE_BASE_URL", "https://yscc.joeai.co.jp/")
    return base if base.endswith("/") else base + "/"
