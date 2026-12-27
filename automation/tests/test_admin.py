"""Tests for the semi-automatic flow: drafts, the 公開 button and the admin login.

Everything runs in a temporary copy of the site. sandbox() points **every** path that
can be written — including SITE_EXPORT_DIR (the live /var/www/yscc inside the
container) — at the temporary directory, and checks it did. See CLAUDE.md:
a test that wrote to the export dir once replaced the live site.

Break one on purpose and the matching test must fail, e.g.:
- make drafts.create_for() also call publisher.rebuild_and_ship()  -> DraftIsNotPublicTest
- drop the problems() check from drafts.publish()                   -> PublishTest
- remove limiter.blocked() from the login view                      -> LoginTest
- let drafts.publish() skip the image-alt check in problems()       -> BodyImageTest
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
        # ページは CSS・JS・ロゴ画像の中身のハッシュを URL に付ける（asset()）
        (root / "assets" / "images").mkdir(parents=True)
        for name in ("site.css", "app.js", "assets/images/hama-logo.png"):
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


def photo_with_gps() -> bytes:
    """スマートフォンの写真のように撮影場所（GPS）の入った、大きな縦長の JPEG。"""
    image = Image.new("RGB", (3000, 4000), (200, 30, 30))
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (35.0, 28.0, 0.0)}   # GPSInfo
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def paragraph(text: str) -> dict:
    return {"type": "paragraph", "text": text}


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
            # AI の導入・わかること・章は、本文ブロックの並びになって公開される。
            kinds = [b["type"] for b in post["blocks"]]
            self.assertEqual(kinds[:2], ["paragraph", "points"])
            self.assertEqual(kinds.count("heading"), 4)
            self.assertEqual(kinds.count("list"), 1)
            self.assertEqual(post["blocks"][0]["text"], LLM_ARTICLE["lead"])
            self.assertEqual(post["audience"], LLM_ARTICLE["audience"])
            for old in ("body", "lead", "points", "sections", "status"):
                self.assertNotIn(old, post)
            self.assertTrue((export / "blog" / "2026-11-29-daily-football.html").exists())
            self.assertEqual(drafts.load(), [])
            self.assertIn("GIT_PUSH", result["git"])

    def test_an_edit_with_an_invented_result_is_not_published(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            found = drafts.update(draft["id"], "観戦ガイド", "快勝", "要約です",
                                  [{"type": "heading", "text": "結果"}, paragraph("Y.S.C.C.は2-1で勝利した。")])
            self.assertTrue(found)
            with self.assertRaises(drafts.DraftError):
                drafts.publish(draft["id"])
            self.assertEqual(posts_in(root), [])
            self.assertFalse(export.exists())
            self.assertEqual(len(drafts.load()), 1)  # 下書きは残る

    def test_a_scoreline_inside_a_list_is_caught_too(self):
        with sandbox() as _:
            draft = drafts.create_for("2026-11-29")
            found = drafts.update(draft["id"], "観戦ガイド", "見出し", "要約",
                                  [{"type": "list", "items": ["Y.S.C.C.は2-1で勝利した。"]}])
            self.assertTrue(any("スコア" in p for p in found))

    def test_edits_are_what_gets_published(self):
        with sandbox() as (root, _):
            draft = drafts.create_for("2026-11-29")
            drafts.update(draft["id"], "試合情報", "三ツ沢で会いましょう", "人が直した要約",
                          [paragraph("人が書いた導入"), paragraph("   "),
                           {"type": "points", "items": ["わかること", ""]},
                           {"type": "heading", "text": "見出し"},
                           paragraph("人が書いた一段落目。"), {"type": "list", "items": ["持ち物", " "]},
                           {"type": "script", "text": "<script>"}, "not a block"])
            drafts.publish(draft["id"])
            post = posts_in(root)[0]
            self.assertEqual(post["category"], "試合情報")
            self.assertTrue(post["title"].endswith("三ツ沢で会いましょう"))
            # 空のブロック・空の項目・知らない種類は捨てる。
            self.assertEqual(post["blocks"], [paragraph("人が書いた導入"), {"type": "points", "items": ["わかること"]},
                                              {"type": "heading", "text": "見出し"},
                                              paragraph("人が書いた一段落目。"), {"type": "list", "items": ["持ち物"]}])
            page = (root / "blog" / (post["id"] + ".html")).read_text(encoding="utf-8")
            self.assertIn("人が書いた導入", page)
            self.assertIn('<h2 id="s1">見出し</h2>', page)          # 見出しに目次用の番号が付く
            self.assertIn('<ul class="checklist"><li>持ち物</li></ul>', page)
            self.assertIn("この記事でわかること", page)
            self.assertNotIn("<script>", page.split("</article>")[0].split("<article>")[1])
            # トップページのブログ欄とブログ一覧にも載る。
            self.assertIn("三ツ沢で会いましょう", (root / "index.html").read_text(encoding="utf-8"))
            self.assertIn("三ツ沢で会いましょう", (root / "blog" / "index.html").read_text(encoding="utf-8"))

    def test_the_fallback_article_is_blocks_too(self):
        with sandbox(article=None) as _:
            draft = drafts.create_for("2026-11-29")
            self.assertTrue(drafts.is_short_fallback(draft))
            self.assertTrue(draft["blocks"])
            self.assertEqual({b["type"] for b in draft["blocks"]}, {"paragraph"})
            self.assertNotIn("body", draft)

    def test_the_photo_goes_public_only_when_published(self):
        with sandbox() as (root, export):
            with mock.patch.object(drive_photos, "download", lambda _s, _i: jpeg()), \
                 mock.patch.object(drive_photos, "build_service", lambda: None):
                draft = drafts.create_for("2026-11-29")
                drafts.set_photo(draft["id"], "drivefile0001", "yokohama.jpg")
            self.assertFalse((root / "assets" / "photos").exists())            # 下書きの写真は公開側に無い
            self.assertFalse((root / "data" / "photos.json").exists())
            drafts.update(draft["id"], "観戦ガイド", LLM_ARTICLE["title"], LLM_ARTICLE["summary"],
                          drafts.get(draft["id"])["blocks"], alt="三ツ沢のゴール裏", credit="撮影: 編集部")
            drafts.publish(draft["id"])
            hero = posts_in(root)[0]["hero"]
            self.assertEqual(hero["alt"], "三ツ沢のゴール裏")
            self.assertEqual(hero["credit"], "撮影: 編集部")
            self.assertTrue((export / hero["src"]).exists())
            ledger = json.loads((root / "data" / "photos.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["photos"][0]["fileId"], "drivefile0001")
            self.assertFalse(drafts.photo_path(draft["id"]).exists())


class BodyImageTest(unittest.TestCase):
    """本文の途中に入れる画像（ブロック型エディタ。2026-12-14）。"""

    def test_an_uploaded_image_is_cleaned_and_stays_private_until_published(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            info = drafts.add_image(draft["id"], photo_with_gps())
            staged = drafts.image_path(draft["id"], info["key"])
            self.assertTrue(staged.is_relative_to(config.ADMIN_DATA_DIR))   # 公開前は admin-data/ だけ
            self.assertFalse((root / "assets" / "photos").exists())
            with Image.open(staged) as image:
                self.assertEqual(image.format, "JPEG")
                self.assertEqual(max(image.size), drafts.IMAGE_MAX)          # 長辺を縮める（切り抜かない）
                self.assertEqual((info["w"], info["h"]), (1200, 1600))
                self.assertNotIn(0x8825, image.getexif())                    # 撮影場所を落とす
            blocks = drafts.get(draft["id"])["blocks"]
            blocks.insert(2, {"type": "image", "key": info["key"], "alt": "三ツ沢のスタンド",
                              "caption": "撮影: 編集部", "w": 1, "h": 1})
            self.assertEqual(drafts.update(draft["id"], "観戦ガイド", "見出し", "要約", blocks), [])
            self.assertEqual(drafts.get(draft["id"])["blocks"][2]["w"], 1200)  # 大きさは送られた値を信じない
            drafts.publish(draft["id"])
            post = posts_in(root)[0]
            image = post["blocks"][2]
            self.assertEqual(image["src"], f"assets/photos/{draft['id']}-{info['key']}.jpg")
            self.assertNotIn("key", image)
            self.assertTrue((export / image["src"]).exists())
            self.assertFalse(drafts.image_dir(draft["id"]).exists())          # 置き場は片づける
            page = (root / "blog" / (post["id"] + ".html")).read_text(encoding="utf-8")
            self.assertIn(f'<figure class="article-figure"><img src="../{image["src"]}" alt="三ツ沢のスタンド" '
                          'width="1200" height="1600"', page)
            self.assertIn("<figcaption>撮影: 編集部</figcaption>", page)

    def test_an_image_without_a_description_is_not_published(self):
        with sandbox() as (root, _):
            draft = drafts.create_for("2026-11-29")
            info = drafts.add_image(draft["id"], jpeg())
            found = drafts.update(draft["id"], "観戦ガイド", "見出し", "要約",
                                  [paragraph("本文"), {"type": "image", "key": info["key"], "alt": " "}])
            self.assertIn("本文の画像1枚目の説明（代替テキスト）が空です", found)
            with self.assertRaises(drafts.DraftError):
                drafts.publish(draft["id"])
            self.assertEqual(posts_in(root), [])

    def test_the_image_description_is_checked_for_banned_claims(self):
        with sandbox() as _:
            draft = drafts.create_for("2026-11-29")
            info = drafts.add_image(draft["id"], jpeg())
            found = drafts.update(draft["id"], "観戦ガイド", "見出し", "要約",
                                  [paragraph("本文"), {"type": "image", "key": info["key"],
                                                       "alt": "Y.S.C.C.が2-1で勝利した瞬間"}])
            self.assertTrue(any("スコア" in p for p in found))

    def test_only_this_drafts_own_images_are_kept(self):
        with sandbox() as _:
            one = drafts.create_for("2026-11-29")
            two = drafts.create_for("2026-11-30")
            theirs = drafts.add_image(two["id"], jpeg())
            drafts.update(one["id"], "観戦ガイド", "見出し", "要約",
                          [paragraph("本文"), {"type": "image", "key": theirs["key"], "alt": "a"},
                           {"type": "image", "key": "../../etc/x", "alt": "a"}])
            self.assertEqual(drafts.get(one["id"])["blocks"], [paragraph("本文")])

    def test_unreadable_files_are_refused(self):
        with sandbox() as _:
            draft = drafts.create_for("2026-11-29")
            with self.assertRaises(drafts.DraftError):
                drafts.add_image(draft["id"], b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")

    def test_unpublish_takes_the_image_back(self):
        with sandbox() as (root, export):
            draft = drafts.create_for("2026-11-29")
            info = drafts.add_image(draft["id"], jpeg())
            drafts.update(draft["id"], "観戦ガイド", "見出し", "要約",
                          [paragraph("本文"), {"type": "image", "key": info["key"], "alt": "説明"}])
            drafts.publish(draft["id"])
            src = posts_in(root)[0]["blocks"][1]["src"]
            drafts.unpublish(draft["id"])
            self.assertFalse((root / src).exists())
            self.assertFalse((export / src).exists())
            back = drafts.get(draft["id"])["blocks"][1]
            self.assertEqual((back["key"], back["alt"]), (info["key"], "説明"))
            self.assertTrue(drafts.image_path(draft["id"], info["key"]).exists())
            drafts.publish(draft["id"])                              # もう一度公開できる
            self.assertEqual(posts_in(root)[0]["blocks"][1]["src"], src)

    def test_ai_rewrite_keeps_the_images(self):
        with sandbox() as _:
            draft = drafts.create_for("2026-11-29")
            info = drafts.add_image(draft["id"], jpeg())
            drafts.update(draft["id"], "観戦ガイド", "見出し", "要約",
                          [paragraph("本文"), {"type": "image", "key": info["key"], "alt": "説明"}])
            drafts.regenerate(draft["id"])
            blocks = drafts.get(draft["id"])["blocks"]
            self.assertEqual(blocks[-1]["key"], info["key"])
            self.assertEqual(blocks[0]["text"], LLM_ARTICLE["lead"])


class MigrationTest(unittest.TestCase):
    """旧形式（段落だけの body、lead / points / sections）を blocks に移す scripts/migrate_blocks.py。"""

    def migrate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("migrate_blocks", REPO / "scripts" / "migrate_blocks.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_old_articles_and_drafts_become_blocks(self):
        closing = publisher.load_daily_blog().CLOSING
        old_post = {"id": "2026-11-20-daily-football", "date": "2026-11-20", "category": "観戦ガイド",
                    "title": "t", "summary": "s", "body": ["一段落目", " ", "二段落目", closing]}
        with sandbox(posts=[old_post]) as (root, _):
            drafts.save([{"id": "2026-12-01-daily-football", "date": "2026-12-01", "status": "draft",
                          "headline": "h", "lead": "導入", "points": ["要点"],
                          "sections": [{"heading": "章", "body": ["段落"], "items": ["項目"]}]}])
            module = self.migrate()
            module.main()
            module.main()                                           # 2回目は何も変えない
            post = posts_in(root)[0]
            self.assertEqual(post["blocks"], [paragraph("一段落目"), paragraph("二段落目")])  # 締めの一文は外す
            self.assertNotIn("body", post)
            draft = drafts.load()[0]
            self.assertEqual(draft["blocks"], [paragraph("導入"), {"type": "points", "items": ["要点"]},
                                               {"type": "heading", "text": "章"}, paragraph("段落"),
                                               {"type": "list", "items": ["項目"]}])
            for old in ("lead", "points", "sections"):
                self.assertNotIn(old, draft)
            publisher.load_daily_blog().build()
            page = (root / "blog" / "2026-11-20-daily-football.html").read_text(encoding="utf-8")
            self.assertEqual(page.count(closing), 1)                 # 締めの一文は公式情報の欄に1回だけ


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
                "blocks": [paragraph("b")]}
        with sandbox(posts=[post]) as (root, _):
            with self.assertRaises(ValueError):
                publisher.load_daily_blog().build()

    def test_the_top_page_gets_the_shared_header_footer_and_latest_posts(self):
        post = {"id": "2026-11-28-daily-football", "date": "2026-11-28", "category": "横浜の街",
                "title": "2026年11月28日のYSCC観戦ノート｜横浜の週末", "summary": "要約",
                "blocks": [paragraph("本文")]}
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
                 "title": "古い記事", "summary": "古い要約", "blocks": [paragraph("本文")]}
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
                            "blocks": [paragraph("本文")]}])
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
        self.assertRegex(html, r'src="/admin/static/editor\.js\?v=[0-9a-f]{10}"')   # 本文はブロック型エディタ
        self.assertIn('id="blocks-data"', html)
        blocks = [paragraph("一段落目。"), {"type": "heading", "text": "見出し"},
                  {"type": "list", "items": ["持ち物", "時間"]}]
        self.client.post(f"/admin/drafts/{draft['id']}", data={
            "csrf": csrf_of(html), "action": "publish",
            "category": "観戦ガイド", "headline": "編集した見出し", "summary": "編集した要約",
            "blocks": json.dumps(blocks, ensure_ascii=False)})
        post = posts_in(self.root)[0]
        self.assertTrue(post["title"].endswith("編集した見出し"))
        self.assertEqual(post["blocks"], blocks)

        self.client.post(f"/admin/posts/{post['id']}/unpublish", data={"csrf": self.token()})
        self.assertEqual(posts_in(self.root), [])
        self.assertEqual(drafts.get(post["id"])["status"], "unpublished")

    def test_save_does_not_publish(self):
        self.login()
        draft = drafts.create_for("2026-11-29")
        self.client.post(f"/admin/drafts/{draft['id']}", data={
            "csrf": self.token(), "action": "save", "category": "観戦ガイド",
            "headline": "見出し", "summary": "要約", "blocks": json.dumps([paragraph("本文")])})
        self.assertEqual(posts_in(self.root), [])
        self.assertEqual(drafts.get(draft["id"])["headline"], "見出し")

    def test_autosave_saves_reports_problems_and_publishes_nothing(self):
        self.login()
        draft = drafts.create_for("2026-11-29")
        answer = self.client.post(f"/admin/drafts/{draft['id']}/autosave", data={
            "csrf": self.token(), "category": "観戦ガイド", "headline": "見出し", "summary": "要約",
            "blocks": json.dumps([paragraph("Y.S.C.C.は2-1で勝利した。")])}).get_json()
        self.assertTrue(any("スコア" in p for p in answer["problems"]))
        self.assertEqual(drafts.get(draft["id"])["blocks"], [paragraph("Y.S.C.C.は2-1で勝利した。")])
        self.assertEqual(posts_in(self.root), [])
        self.assertFalse(self.export.exists())

    def test_autosave_needs_the_form_token(self):
        self.login()
        draft = drafts.create_for("2026-11-29")
        answer = self.client.post(f"/admin/drafts/{draft['id']}/autosave", data={
            "headline": "書き換え", "blocks": "[]"})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(drafts.get(draft["id"])["headline"], LLM_ARTICLE["title"])

    def test_body_images_upload_preview_and_stay_off_the_site(self):
        draft = drafts.create_for("2026-11-29")
        url = f"/admin/drafts/{draft['id']}/images"
        self.assertIn(self.client.post(url).status_code, (302, 400))          # ログイン前は受け取らない
        self.assertFalse(drafts.image_dir(draft["id"]).exists())
        self.login()
        token = self.token()
        self.assertEqual(self.client.post(url, data={"image": (io.BytesIO(jpeg()), "a.jpg")},
                                          content_type="multipart/form-data").status_code, 400)  # 合言葉が要る
        answer = self.client.post(url, data={"csrf": token, "image": (io.BytesIO(jpeg()), "a.jpg")},
                                  content_type="multipart/form-data").get_json()
        self.assertEqual(answer["url"], f"{url}/{answer['key']}")
        self.assertEqual(self.client.get(answer["url"]).mimetype, "image/jpeg")
        self.assertEqual(self.client.get(f"{url}/../../users").status_code, 404)
        bad = self.client.post(url, data={"csrf": token, "image": (io.BytesIO(b"not an image"), "a.jpg")},
                               content_type="multipart/form-data")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("読めません", bad.get_json()["error"])
        self.client.post(f"/admin/drafts/{draft['id']}/autosave", data={
            "csrf": token, "category": "観戦ガイド", "headline": "見出し", "summary": "要約",
            "blocks": json.dumps([paragraph("本文"), {"type": "image", "key": answer["key"], "alt": "スタンド"}])})
        preview = self.client.get(f"/admin/drafts/{draft['id']}/preview").get_data(as_text=True)
        self.assertIn(f'<img src="{answer["url"]}" alt="スタンド"', preview)
        self.assertFalse((self.root / "assets" / "photos").exists())                     # 公開側には何も置かない
        self.assertFalse(self.export.exists())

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
