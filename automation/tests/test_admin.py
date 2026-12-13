"""Tests for the semi-automatic flow: drafts, the 公開 button and the admin login.

Everything runs in a temporary copy of the site. sandbox() points **every** path that
can be written — including SITE_EXPORT_DIR (the live /var/www/yscc inside the
container) — at the temporary directory, and checks it did. See CLAUDE.md:
a test that wrote to the export dir once replaced the live site.

Break one on purpose and the matching test must fail, e.g.:
- make drafts.create_for() also call publisher.rebuild_and_ship()  -> DraftIsNotPublicTest
- drop the problems() check from drafts.publish()                   -> PublishTest
- remove limiter.blocked() from the login view                      -> LoginTest
"""
from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from PIL import Image

from automation.app import config, drafts, drive_photos, publisher, writer

LLM_ARTICLE = {
    "category": "観戦ガイド",
    "title": "スタジアムに着いてから試合開始までの過ごし方",
    "summary": "開場からキックオフまでの時間も観戦の一部です。初めてでも落ち着いて楽しむための順番を整えました。",
    "lead": "導入の文章。" * 20,
    "points": ["一つ目のわかること", "二つ目のわかること", "三つ目のわかること"],
    "sections": [{"heading": f"{n}つ目の見出し", "body": ["一段落目。" * 20, "二段落目。" * 20],
                  "items": ["持ち物A", "持ち物B"] if n == 1 else []} for n in range(1, 5)],
    "audience": "はじめてスタジアムへ行く、横浜・神奈川に住む社会人",
}
REPO = Path(__file__).resolve().parents[2]

# build() はトップページの目印の間にヘッダー・記事欄・フッターを差し込む。
INDEX_HTML = ("<html><!-- build:header --><!-- /build:header --><main>top"
              "<!-- build:journal --><!-- /build:journal --></main>"
              "<!-- build:footer --><!-- /build:footer --></html>")

@contextmanager
def sandbox(posts: list[dict] | None = None, article: dict | None = LLM_ARTICLE):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        export = Path(tmp) / "public"
        (root / "data").mkdir(parents=True)
        (root / "blog").mkdir()
        (root / "index.html").write_text(INDEX_HTML, encoding="utf-8")
        for name in ("site.css", "app.js"):   # ページは CSS・JS の中身のハッシュを URL に付ける（asset()）
            (root / name).write_bytes((REPO / name).read_bytes())
        (root / "data" / "posts.json").write_text(
            json.dumps({"posts": posts or []}, ensure_ascii=False), encoding="utf-8")
        patches = [
            mock.patch.object(config, "SITE_ROOT", root),
            mock.patch.object(config, "POSTS_FILE", root / "data" / "posts.json"),
            mock.patch.object(config, "PHOTO_DIR", root / "assets" / "photos"),
            mock.patch.object(config, "PHOTO_LEDGER", root / "data" / "photos.json"),
            mock.patch.object(config, "ADMIN_DATA_DIR", root / "admin-data"),
            mock.patch.object(config, "SITE_EXPORT_DIR", export),
            mock.patch.object(config, "GIT_PUSH", False),
            mock.patch.object(config, "drive_configured", lambda: False),
            mock.patch.object(writer, "write_article", lambda *_a, **_k: article),
        ]
        for patch in patches:
            patch.start()
        try:
            # 書き出し先が一時ディレクトリであること自体を確かめる（公開中のサイトを守る）。
            assert config.SITE_EXPORT_DIR == export and str(export).startswith(tmp)
            yield root, export
        finally:
            for patch in reversed(patches):
                patch.stop()


def jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (1600, 900), (10, 40, 80)).save(buffer, format="JPEG")
    return buffer.getvalue()


def posts_in(root: Path) -> list[dict]:
    return json.loads((root / "data" / "posts.json").read_text(encoding="utf-8"))["posts"]


class DraftIsNotPublicTest(unittest.TestCase):
    def test_the_daily_run_makes_a_draft_and_publishes_nothing(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            self.assertEqual(draft["status"], "draft")
            self.assertEqual(draft["headline"], LLM_ARTICLE["title"])
            self.assertEqual(posts_in(root), [])                  # posts.json は変わらない
            self.assertEqual(list((root / "blog").iterdir()), [])  # 記事ページも作らない
            self.assertFalse(export.exists())                     # 公開ディレクトリに触れない

    def test_falls_back_to_the_written_rotation_when_the_llm_declines(self):
        with sandbox(article=None) as (root, _):
            draft = drafts.create_for("2026-11-29")
            self.assertIn("予備", draft["note"])
            self.assertTrue(draft["titlePrefix"].startswith("2026年11月29日"))
            self.assertEqual(drafts.problems(draft), [])

    def test_makes_only_one_draft_per_day(self):
        with sandbox() as _:
            self.assertIsNotNone(drafts.create_for("2026-11-29"))
            self.assertIsNone(drafts.create_for("2026-11-29"))
            self.assertEqual(len(drafts.load()), 1)

    def test_no_draft_when_the_day_is_already_published(self):
        with sandbox(posts=[{"id": "x", "date": "2026-11-29", "title": "t"}]) as _:
            self.assertIsNone(drafts.create_for("2026-11-29"))

    def test_an_unpublished_draft_stays_a_draft_the_next_day(self):
        with sandbox() as (root, _):
            drafts.create_for("2026-11-29")
            drafts.create_for("2026-11-30")
            self.assertEqual([d["date"] for d in drafts.load()], ["2026-11-30", "2026-11-29"])
            self.assertEqual(posts_in(root), [])


class PublishTest(unittest.TestCase):
    def test_publish_puts_the_article_on_the_site(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            result = drafts.publish(draft["id"])
            post = posts_in(root)[0]
            self.assertEqual(post["id"], "2026-11-29-daily-football")
            # 新形式の記事のタイトルに日付の前置きは付けない（日付は別に表示する）。
            self.assertEqual(post["title"], LLM_ARTICLE["title"])
            self.assertEqual(post["sections"], LLM_ARTICLE["sections"])
            self.assertEqual(post["audience"], LLM_ARTICLE["audience"])
            self.assertNotIn("body", post)
            self.assertNotIn("status", post)
            self.assertTrue((export / "blog" / "2026-11-29-daily-football.html").exists())
            self.assertEqual(drafts.load(), [])
            self.assertIn("GIT_PUSH", result["git"])

    def test_an_edit_with_an_invented_result_is_not_published(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            found = drafts.update(draft["id"], "観戦ガイド", "快勝", "要約です", "導入",
                                  [], [{"heading": "結果", "body": ["Y.S.C.C.は2-1で勝利した。"]}])
            self.assertTrue(found)
            with self.assertRaises(drafts.DraftError):
                drafts.publish(draft["id"])
            self.assertEqual(posts_in(root), [])
            self.assertFalse(export.exists())
            self.assertEqual(len(drafts.load()), 1)  # 下書きは残る

    def test_edits_are_what_gets_published(self):
        with sandbox() as (root, _):
            draft = drafts.create_for("2026-11-29")
            drafts.update(draft["id"], "試合情報", "三ツ沢で会いましょう", "人が直した要約", "人が書いた導入",
                          ["わかること", ""],
                          [{"heading": "見出し", "body": ["人が書いた一段落目。", "", "二段落目。"], "items": []},
                           {"heading": "", "body": [], "items": []}])
            drafts.publish(draft["id"])
            post = posts_in(root)[0]
            self.assertEqual(post["category"], "試合情報")
            self.assertTrue(post["title"].endswith("三ツ沢で会いましょう"))
            self.assertEqual(post["lead"], "人が書いた導入")
            self.assertEqual(post["points"], ["わかること"])
            # 空の章と空の段落は捨てる。
            self.assertEqual(post["sections"], [{"heading": "見出し", "body": ["人が書いた一段落目。", "二段落目。"], "items": []}])
            page = (root / "blog" / (post["id"] + ".html")).read_text(encoding="utf-8")
            self.assertIn("人が書いた導入", page)
            self.assertIn('id="s1"', page)                           # 見出しに目次用の番号が付く
            # トップページのブログ欄とブログ一覧にも載る。
            self.assertIn("三ツ沢で会いましょう", (root / "index.html").read_text(encoding="utf-8"))
            self.assertIn("三ツ沢で会いましょう", (root / "blog" / "index.html").read_text(encoding="utf-8"))

    def test_saving_a_legacy_draft_converts_it_to_sections(self):
        # 旧形式（body だけ）の下書きを保存すると新形式になり、body は残さない。
        with sandbox(article=None) as (root, _):
            draft = drafts.create_for("2026-11-29")
            self.assertIn("body", drafts.get(draft["id"]))
            self.assertTrue(drafts.is_short_fallback(drafts.get(draft["id"])))
            drafts.update(draft["id"], "観戦ガイド", "見出し", "要約", "", [],
                          [{"heading": "", "body": ["段落"], "items": []}])
            saved = drafts.get(draft["id"])
            self.assertNotIn("body", saved)
            self.assertEqual(saved["sections"], [{"heading": "", "body": ["段落"], "items": []}])

    def test_the_photo_goes_public_only_when_published(self):
        with sandbox() as (root, export):
            with mock.patch.object(drive_photos, "download", lambda _s, _i: jpeg()), \
                 mock.patch.object(drive_photos, "build_service", lambda: None):
                draft = drafts.create_for("2026-11-29")
                drafts.set_photo(draft["id"], "drivefile0001", "yokohama.jpg")
            self.assertFalse((root / "assets").exists())            # 下書きの写真は公開側に無い
            self.assertFalse((root / "data" / "photos.json").exists())
            drafts.update(draft["id"], "観戦ガイド", LLM_ARTICLE["title"], LLM_ARTICLE["summary"],
                          LLM_ARTICLE["lead"], LLM_ARTICLE["points"], LLM_ARTICLE["sections"],
                          alt="三ツ沢のゴール裏", credit="撮影: 編集部")
            drafts.publish(draft["id"])
            hero = posts_in(root)[0]["hero"]
            self.assertEqual(hero["alt"], "三ツ沢のゴール裏")
            self.assertEqual(hero["credit"], "撮影: 編集部")
            self.assertTrue((export / hero["src"]).exists())
            ledger = json.loads((root / "data" / "photos.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["photos"][0]["fileId"], "drivefile0001")
            self.assertFalse(drafts.photo_path(draft["id"]).exists())


class PhotoFitTest(unittest.TestCase):
    """写真は記事に合うと確かめたものだけ付ける（2026-12-14。古い順に機械的に付けていた結果、
    沖縄のアウェイ戦の写真が横浜の会場の記事に付き、説明文はすべて別の告知画像のものだった）。"""

    def run_auto(self, verdicts, key="set"):
        answers = iter(verdicts)
        items = [{"fileId": f"drivefile000{i}", "driveName": f"{i}.jpg"} for i in range(1, 4)]
        with sandbox() as (root, _), \
             mock.patch.object(config, "drive_configured", lambda: True), \
             mock.patch.object(writer, "configured", lambda: key == "set"), \
             mock.patch.object(drive_photos, "candidates_for_draft", lambda _e, _l: items), \
             mock.patch.object(drive_photos, "fetch", lambda _i: jpeg()), \
             mock.patch.object(writer, "judge_photo", lambda _j, _a: next(answers)):
            return drafts.auto_photo("2026-11-29-daily-football", set(), {"headline": "会場への行き方"})

    def test_skips_photos_that_do_not_fit_the_article(self):
        photo = self.run_auto([{"alt": "試合中の選手", "fits": False, "reason": "会場の記事に試合写真"},
                               {"alt": "スタジアムの入口", "fits": True, "reason": ""}])
        self.assertEqual(photo["fileId"], "drivefile0002")
        self.assertEqual(photo["alt"], "スタジアムの入口")

    def test_no_photo_when_nothing_fits(self):
        no = {"alt": "試合中の選手", "fits": False, "reason": "合わない"}
        self.assertIsNone(self.run_auto([no, no, no]))

    def test_no_photo_when_the_fit_cannot_be_checked(self):
        self.assertIsNone(self.run_auto([], key="unset"))

    def test_a_photo_without_a_description_is_not_published(self):
        with sandbox() as (root, _):
            with mock.patch.object(drive_photos, "download", lambda _s, _i: jpeg()), \
                 mock.patch.object(drive_photos, "build_service", lambda: None), \
                 mock.patch.object(writer, "judge_photo", lambda _j, _a: None):
                draft = drafts.create_for("2026-11-29")
                drafts.set_photo(draft["id"], "drivefile0001", "yokohama.jpg")
            with self.assertRaises(drafts.DraftError):
                drafts.publish(draft["id"])
            self.assertEqual(posts_in(root), [])


class UnpublishTest(unittest.TestCase):
    def test_unpublish_removes_the_page_and_keeps_a_draft(self):
        with sandbox() as (root, export):
            seen = {"alt": "スタンドから見たピッチ", "fits": True, "reason": ""}
            with mock.patch.object(drive_photos, "download", lambda _s, _i: jpeg()), \
                 mock.patch.object(drive_photos, "build_service", lambda: None), \
                 mock.patch.object(writer, "judge_photo", lambda _j, _a: seen):
                draft = drafts.create_for("2026-11-29")
                drafts.set_photo(draft["id"], "drivefile0001", "yokohama.jpg")
            self.assertEqual(drafts.get(draft["id"])["photo"]["alt"], "スタンドから見たピッチ")  # 説明は写真ごと
            drafts.publish(draft["id"])
            src = posts_in(root)[0]["hero"]["src"]
            drafts.unpublish(draft["id"])
            self.assertEqual(posts_in(root), [])
            self.assertFalse((root / "blog" / "2026-11-29-daily-football.html").exists())
            self.assertFalse((export / "blog" / "2026-11-29-daily-football.html").exists())
            self.assertFalse((export / src).exists())
            back = drafts.get(draft["id"])
            self.assertEqual(back["status"], "unpublished")
            self.assertEqual(back["headline"], LLM_ARTICLE["title"])
            self.assertTrue(drafts.photo_path(draft["id"]).exists())
            ledger = json.loads((root / "data" / "photos.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["photos"], [])
            drafts.publish(draft["id"])                             # 直してもう一度公開できる
            self.assertEqual(posts_in(root)[0]["hero"]["src"], src)


class BuildTest(unittest.TestCase):
    def test_robots_keeps_the_admin_out_of_search(self):
        with sandbox(posts=[]) as (root, _):
            publisher.load_daily_blog().build()
            self.assertIn("Disallow: /admin/", (root / "robots.txt").read_text(encoding="utf-8"))

    def test_the_blog_index_survives_the_stale_page_cleanup(self):
        # build() は posts.json に無い記事ページを消す。ブログ一覧（index.html）まで消さない。
        with sandbox(posts=[]) as (root, _):
            publisher.load_daily_blog().build()
            publisher.load_daily_blog().build()
            self.assertTrue((root / "blog" / "index.html").exists())

    def test_an_article_cannot_take_the_blog_index_name(self):
        post = {"id": "index", "date": "2026-11-29", "category": "観戦ガイド", "title": "t", "summary": "s",
                "body": ["b"]}
        with sandbox(posts=[post]) as (root, _):
            with self.assertRaises(ValueError):
                publisher.load_daily_blog().build()

    def test_the_top_page_gets_the_shared_header_footer_and_latest_posts(self):
        post = {"id": "2026-11-28-daily-football", "date": "2026-11-28", "category": "横浜の街",
                "title": "2026年11月28日のYSCC観戦ノート｜横浜の週末", "summary": "要約", "body": ["本文"]}
        with sandbox(posts=[post]) as (root, _):
            publisher.load_daily_blog().build()
            top = (root / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="site-header"', top)
            self.assertIn('class="site-footer"', top)
            self.assertIn("横浜の週末", top)
            self.assertNotIn("YSCC観戦ノート｜", top)        # 日付の前置きは日付表示と重複するので出さない
            publisher.load_daily_blog().build()               # 2回目でも目印が残っていて差し替えられる
            self.assertEqual(top, (root / "index.html").read_text(encoding="utf-8"))

    def test_the_top_page_starts_with_the_newest_posts(self):
        older = {"id": "2026-11-27-daily-football", "date": "2026-11-27", "category": "観戦ガイド",
                 "title": "古い記事", "summary": "古い要約", "body": ["本文"]}
        newer = dict(older, id="2026-11-28-daily-football", date="2026-11-28", title="新しい記事", summary="新しい要約")
        with sandbox(posts=[newer, older]) as (root, _):
            publisher.load_daily_blog().build()
            top = (root / "index.html").read_text(encoding="utf-8")
        journal = top.split("<!-- build:journal -->")[1].split("<!-- /build:journal -->")[0]
        self.assertLess(journal.index("新しい記事"), journal.index("古い記事"))
        self.assertIn('class="story-grid"', journal)           # ヘッダーのすぐ下から記事の格子
        self.assertNotIn('class="hero', top)                   # 見出し写真を置かない（利用者の判断）
        self.assertNotIn("No.0", journal)                      # 一覧はタイトルと日付だけ（番号は記事ページに）

    def test_the_site_does_not_carry_a_fixture_list(self):
        # 日々更新するのはブログだけ。日程は公開後に古くなるので載せない（利用者の判断。docs/design.md「経緯」）。
        top = (Path(__file__).resolve().parents[2] / "index.html").read_text(encoding="utf-8")
        for marker in ("build:next", "build:fixtures", "build:ticker", "match-list", "data-until"):
            self.assertNotIn(marker, top)

    def test_build_writes_inside_the_sandbox_only(self):
        # load_daily_blog() が config のパスに向いていないと、本物の data/ と blog/ を書き換える。
        with sandbox(posts=[]) as (root, _):
            module = publisher.load_daily_blog()
            self.assertEqual(module.POSTS, root / "data" / "posts.json")
            self.assertEqual(module.ARTICLES, root / "blog")


# --- web ----------------------------------------------------------------------

def csrf_of(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


class AdminWebCase(unittest.TestCase):
    def setUp(self):
        self.box = sandbox()
        self.root, self.export = self.box.__enter__()
        self.addCleanup(self.box.__exit__, None, None, None)
        cookie = mock.patch.object(config, "ADMIN_COOKIE_SECURE", False)
        cookie.start()
        self.addCleanup(cookie.stop)
        from automation.admin import app as admin_app, auth
        self.auth = auth
        auth.set_password("editor", "correct horse battery")
        self.app = admin_app.create_app()
        self.client = self.app.test_client()

    def login(self, password="correct horse battery", name="editor"):
        page = self.client.get("/admin/login").get_data(as_text=True)
        return self.client.post("/admin/login", data={
            "csrf": csrf_of(page), "username": name, "password": password})

    def token(self, path="/admin/"):
        return csrf_of(self.client.get(path).get_data(as_text=True))


class LoginTest(AdminWebCase):
    def test_every_page_needs_a_login(self):
        for path in ("/admin/", "/admin/drafts/x", "/admin/drafts/x/preview"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/admin/login", response.headers["Location"])

    def test_the_right_password_logs_in(self):
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_a_wrong_password_does_not(self):
        self.assertEqual(self.login("wrong password!!").status_code, 401)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_repeated_failures_lock_out_even_the_right_password(self):
        for _ in range(5):
            self.login("wrong password!!")
        self.assertEqual(self.login().status_code, 429)

    def test_head_requests_are_not_counted_as_failed_logins(self):
        # 死活監視の HEAD で失敗回数が増えると、正しい利用者が締め出される。
        for _ in range(6):
            self.assertEqual(self.client.head("/admin/login").status_code, 200)
        self.assertEqual(self.login().status_code, 302)

    def test_a_post_without_the_form_token_is_refused(self):
        self.login()
        self.assertEqual(self.client.post("/admin/drafts/new").status_code, 400)

    def test_changing_the_password_ends_existing_logins(self):
        self.login()
        self.auth.set_password("editor", "another long password")
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_only_a_hash_is_stored(self):
        stored = (config.ADMIN_DATA_DIR / "users.json").read_text(encoding="utf-8")
        self.assertNotIn("correct horse battery", stored)

    def test_short_passwords_are_refused(self):
        with self.assertRaises(ValueError):
            self.auth.set_password("editor", "short")

    def test_pages_are_not_framed_cached_or_indexed(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("noindex", response.headers["X-Robots-Tag"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")


class PublishedListTest(AdminWebCase):
    def test_admin_css_urls_carry_a_version(self):
        # 管理画面も /site.css と admin.css を読む。版が無いと、CSS を変えても7日間古いまま崩れる。
        page = self.client.get("/admin/login").get_data(as_text=True)
        self.assertRegex(page, r'href="/site\.css\?v=[0-9a-f]{10}"')
        self.assertRegex(page, r'href="/admin/static/admin\.css\?v=[0-9a-f]{10}"')

    def test_the_published_list_reads_like_the_site(self):
        # 公開中の記事は日付・タイトル・「非公開にする」の行（.adm-post）。タイトルは公開サイトと同じで、旧記事の
        # 日付の前置きを外す（利用者の指定 2026-12-14「見づらい」）。下書きの行（.adm-row）を流用すると列がずれる。
        from automation.app import drafts
        drafts.save_posts([{"id": "2026-11-28-daily-football", "date": "2026-11-28", "category": "横浜の街",
                            "title": "2026年11月28日のYSCC観戦ノート｜横浜の街で過ごす週末", "summary": "要約",
                            "body": ["本文"]}])
        self.login()
        page = self.client.get("/admin/").get_data(as_text=True)
        posts = page.split('id="posts"')[1].split("</section>")[0]
        self.assertIn('<li class="adm-post">', posts)
        self.assertIn(">横浜の街で過ごす週末</a>", posts)
        self.assertNotIn("YSCC観戦ノート", posts)
        self.assertNotIn("adm-row", posts)


class PublishButtonTest(AdminWebCase):
    def test_draft_preview_publish_unpublish(self):
        self.login()
        draft = drafts.create_for("2026-11-29")
        page = self.client.get(f"/admin/drafts/{draft['id']}")
        self.assertEqual(page.status_code, 200)
        preview = self.client.get(f"/admin/drafts/{draft['id']}/preview").get_data(as_text=True)
        self.assertIn("プレビュー（未公開）", preview)
        self.assertEqual(posts_in(self.root), [])

        html = page.get_data(as_text=True)
        self.assertIn('name="heading6"', html)                   # 章の入力欄は6つ
        self.client.post(f"/admin/drafts/{draft['id']}", data={
            "csrf": csrf_of(html), "action": "publish",
            "category": "観戦ガイド", "headline": "編集した見出し", "summary": "編集した要約",
            "lead": "導入", "point1": "わかること", "point2": "", "point3": "",
            "heading1": "見出し", "body1": "一段落目。\r\n\r\n二段落目。", "items1": "持ち物\r\n\r\n時間",
            "heading2": "", "body2": "", "items2": ""})
        post = posts_in(self.root)[0]
        self.assertTrue(post["title"].endswith("編集した見出し"))
        self.assertEqual(post["sections"], [{"heading": "見出し", "body": ["一段落目。", "二段落目。"],
                                             "items": ["持ち物", "時間"]}])
        self.assertEqual(post["points"], ["わかること"])

        self.client.post(f"/admin/posts/{post['id']}/unpublish", data={"csrf": self.token()})
        self.assertEqual(posts_in(self.root), [])
        self.assertEqual(drafts.get(post["id"])["status"], "unpublished")

    def test_save_does_not_publish(self):
        self.login()
        draft = drafts.create_for("2026-11-29")
        self.client.post(f"/admin/drafts/{draft['id']}", data={
            "csrf": self.token(), "action": "save", "category": "観戦ガイド",
            "headline": "見出し", "summary": "要約", "lead": "導入", "heading1": "", "body1": "本文"})
        self.assertEqual(posts_in(self.root), [])
        self.assertEqual(drafts.get(draft["id"])["headline"], "見出し")

    def test_the_help_page_needs_a_login(self):
        self.assertEqual(self.client.get("/admin/help").status_code, 302)
        self.login()
        self.assertIn("管理画面の使い方", self.client.get("/admin/help").get_data(as_text=True))

    def test_scripts_are_limited_to_this_site(self):
        policy = self.client.get("/admin/login").headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", policy)
        self.assertNotIn("unsafe-inline' https://fonts.googleapis.com; script", policy)
        self.assertNotIn("script-src 'self' 'unsafe", policy)


if __name__ == "__main__":
    unittest.main()
