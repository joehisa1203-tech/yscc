"""Tests for the blog automation container.

They stub Google Drive, so they run with no credentials and no network.
Break one on purpose (e.g. remove the EXIF stripping in
drive_photos.to_hero_jpeg) and the matching test must fail.
"""
from __future__ import annotations

import io
import json
import unittest
from urllib.parse import quote
from pathlib import Path
from unittest import mock

from PIL import Image

from automation.app import config, drive_photos, publisher

FOLDER = drive_photos.FOLDER_MIME


class FakeFiles:
    """Minimal stand-in for service.files() with paging and subfolders."""

    def __init__(self, pages: dict[str, list[list[dict]]]):
        self.pages = pages
        self.queries: list[str] = []

    def list(self, q, pageToken=None, **kwargs):
        self.queries.append(q)
        folder_id = q.split("'")[1]
        batches = self.pages.get(folder_id, [[]])
        index = int(pageToken or 0)
        files = batches[index]
        response = {"files": files}
        if index + 1 < len(batches):
            response["nextPageToken"] = str(index + 1)
        return mock.Mock(execute=lambda: response)


class FakeService:
    def __init__(self, pages):
        self._files = FakeFiles(pages)

    def files(self):
        return self._files


def photo(file_id, name, created):
    return {"id": file_id, "name": name, "mimeType": "image/jpeg", "createdTime": created}


class ListImagesTest(unittest.TestCase):
    def test_walks_subfolders_and_follows_page_tokens(self):
        service = FakeService({
            "root": [
                [photo("a", "a.jpg", "2026-01-02T00:00:00Z"),
                 {"id": "sub", "name": "2026", "mimeType": FOLDER}],
                [photo("b", "b.png", "2026-01-01T00:00:00Z")],
            ],
            "sub": [[photo("c", "c.jpg", "2026-01-03T00:00:00Z"),
                     {"id": "doc", "name": "note.txt", "mimeType": "text/plain"}]],
        })
        images = drive_photos.list_images(service, "root")
        self.assertEqual([i["id"] for i in images], ["b", "a", "c"])  # oldest first
        self.assertNotIn("doc", [i["id"] for i in images])

    def test_ignores_non_image_mime_types(self):
        service = FakeService({"root": [[{"id": "x", "name": "sheet",
                                          "mimeType": "application/vnd.google-apps.spreadsheet"}]]})
        self.assertEqual(drive_photos.list_images(service, "root"), [])


class ChooseTest(unittest.TestCase):
    def test_prefers_a_photo_that_was_never_published(self):
        images = [photo("a", "a.jpg", "1"), photo("b", "b.jpg", "2")]
        ledger = {"photos": [{"fileId": "a", "date": "2026-11-20"}]}
        self.assertEqual(drive_photos.candidates(images, ledger)[0]["id"], "b")

    # PHOTO_REUSE は必ず明示する。既定値に頼ると、運用中の `.env` が PHOTO_REUSE=0 の
    # ときにこのテストだけが落ちる（2026-11-27に実際に起きた）。テストは環境変数で
    # 結果が変わってはいけない。
    def test_reuses_the_oldest_when_everything_was_published(self):
        images = [photo("a", "a.jpg", "1"), photo("b", "b.jpg", "2")]
        ledger = {"photos": [{"fileId": "a", "date": "2026-11-20"},
                             {"fileId": "b", "date": "2026-11-21"}]}
        with mock.patch.object(config, "PHOTO_REUSE", True):
            self.assertEqual(drive_photos.candidates(images, ledger)[0]["id"], "a")

    def test_returns_nothing_when_reuse_is_disabled(self):
        images = [photo("a", "a.jpg", "1")]
        ledger = {"photos": [{"fileId": "a", "date": "2026-11-20"}]}
        with mock.patch.object(config, "PHOTO_REUSE", False):
            self.assertEqual(drive_photos.candidates(images, ledger), [])


class HeroImageTest(unittest.TestCase):
    def source_jpeg(self) -> bytes:
        image = Image.new("RGB", (4000, 1000), (12, 45, 85))
        exif = Image.Exif()
        exif[0x010F] = "TestCamera"          # Make
        exif[0x8825] = {1: "N", 2: (35, 0, 0)}  # GPS block
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", exif=exif.tobytes())
        return buffer.getvalue()

    def test_crops_to_the_hero_aspect_ratio(self):
        out = Image.open(io.BytesIO(drive_photos.to_hero_jpeg(self.source_jpeg())))
        self.assertEqual(out.size, (config.PHOTO_WIDTH, config.PHOTO_HEIGHT))

    def test_drops_camera_and_gps_metadata(self):
        # Camera files carry GPS coordinates, and this repository is public.
        source = Image.open(io.BytesIO(self.source_jpeg()))
        self.assertTrue(dict(source.getexif()))
        out = Image.open(io.BytesIO(drive_photos.to_hero_jpeg(self.source_jpeg())))
        self.assertEqual(dict(out.getexif()), {})


class StageTest(unittest.TestCase):
    def test_writes_the_hero_jpeg_without_touching_the_ledger(self):
        # 台帳は「公開した写真」の記録。下書きに付けただけで使用済みにすると、
        # 公開しなかった写真が二度と選ばれなくなる。
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = Image.new("RGB", (1200, 800))
            buffer = io.BytesIO()
            raw.save(buffer, format="JPEG")
            with mock.patch.object(config, "PHOTO_LEDGER", root / "data" / "photos.json"), \
                 mock.patch.object(drive_photos, "build_service", lambda: None), \
                 mock.patch.object(drive_photos, "download", lambda _s, _i: buffer.getvalue()):
                size = drive_photos.stage("a", root / "staged" / "x.jpg")
            self.assertGreater(size, 0)
            self.assertEqual(Image.open(root / "staged" / "x.jpg").size,
                             (config.PHOTO_WIDTH, config.PHOTO_HEIGHT))
            self.assertFalse((root / "data" / "photos.json").exists())


class FolderAccessTest(unittest.TestCase):
    def test_reports_an_unreachable_folder_instead_of_zero_images(self):
        # 共有されていないフォルダは list が空を返すだけなので、0枚と区別できないと
        # 「写真が1枚も無い」と誤読する（2026-11-23に実際に誤読した）。
        class Boom:
            def get(self, **kwargs):
                raise RuntimeError("HttpError 404 File not found")

        service = mock.Mock(files=lambda: Boom())
        with mock.patch.object(config, "GDRIVE_FOLDER_ID", "x" * 20), \
             mock.patch.object(drive_photos, "build_service", lambda: service), \
             mock.patch.object(drive_photos, "extract_folder_id", lambda _v: "nope"):
            self.assertIsNone(drive_photos.folder_images())
            self.assertIsNone(drive_photos.candidates_for_draft(set()))


class PickForDraftTest(unittest.TestCase):
    def test_skips_a_photo_that_another_draft_already_has(self):
        images = [photo("a", "a.jpg", "1"), photo("b", "b.jpg", "2")]
        with mock.patch.object(drive_photos, "folder_images", lambda: images), \
             mock.patch.object(drive_photos, "load_ledger", lambda: {"photos": []}):
            self.assertEqual(drive_photos.candidates_for_draft({"a"})[0]["fileId"], "b")


class ArticlePageTest(unittest.TestCase):
    def post(self, hero=None):
        data = {"id": "2026-11-23-daily-football", "date": "2026-11-23", "category": "観戦ガイド",
                "title": "テスト記事", "summary": "概要", "body": ["本文"], "sources": []}
        if hero:
            data["hero"] = hero
        return data

    def test_renders_the_photo_and_the_og_image(self):
        daily_blog = publisher.load_daily_blog()
        html = daily_blog.page(self.post({"src": "assets/photos/2026-11-23-hero.jpg",
                                          "alt": "横浜の写真", "credit": "撮影: 編集部"}))
        self.assertIn('src="../assets/photos/2026-11-23-hero.jpg"', html)
        self.assertIn('alt="横浜の写真"', html)
        self.assertIn("撮影: 編集部", html)
        self.assertIn('og:image', html)

    def test_article_without_a_photo_is_unchanged(self):
        daily_blog = publisher.load_daily_blog()
        html = daily_blog.page(self.post())
        self.assertNotIn('class="article-hero"', html)
        self.assertNotIn("has-hero", html)                     # 写真を重ねる余白を取らない
        self.assertNotIn("og:image", html)

    def test_rejects_a_hero_path_outside_the_assets_folder(self):
        daily_blog = publisher.load_daily_blog()
        html = daily_blog.page(self.post({"src": "https://example.com/x.jpg", "alt": "x"}))
        self.assertNotIn('class="article-hero"', html)
        self.assertNotIn("example.com", html)

    def test_the_logo_reads_as_hama(self):
        # ロゴは利用者が用意した画像（2026-12-27 に「HAMA探偵団」へ差し替え）。読み上げは alt の「HAMA」（docs/design.md「ロゴ」）。
        # URL には中身のハッシュを付ける。nginx が画像を7日間キャッシュさせるので、付けないと差し替えても古いロゴが出続ける。
        daily_blog = publisher.load_daily_blog()
        html = daily_blog.page(self.post())
        self.assertRegex(html, r'<img class="logo" src="\.\./assets/images/hama-logo\.png\?v=[0-9a-f]{10}" alt="HAMA" width="1075" height="240"')
        self.assertNotIn("BLUE COURT", html)                   # 旧名を残さない（利用者が作り直しを依頼）
        self.assertIn('<link rel="icon" href="../assets/images/favicon-32.png"', html)   # 利用者が用意したファビコン
        self.assertNotIn("favicon.svg", html)

    def test_the_article_page_stays_simple(self):
        # 記事ページは「写真 → タイトル → メタ → 本文」と右の記事名の一覧だけ（利用者が MUNDIAL・Cult Kits の
        # 記事ページを指定。docs/design.md「記事」）。目次・前後の記事・関連記事の格子を戻さない。
        daily_blog = publisher.load_daily_blog()
        post = self.post()
        older = dict(post, id="2026-11-22-daily-football", date="2026-11-22", title="前の記事")
        html = daily_blog.page(post, [post, older])
        self.assertIn('class="read-more"', html)
        self.assertIn("前の記事", html)
        for removed in ('class="toc', 'class="article-nav"', 'class="related"', 'class="breadcrumb"'):
            self.assertNotIn(removed, html)

    def test_listings_show_the_spinning_logo_when_a_post_has_no_photo(self):
        # 写真の無い記事の表紙は白い枠に HAMA の立体ロゴ（利用者の指定 2026-12-14）。読み上げない飾りで、
        # 表と裏の両方に重ねる（裏が無いと、回ったときに鏡文字が見える）。
        # 枠の下はタイトルと日付だけ（Venice Beach FC の一覧。docs/design.md「部品」）。
        daily_blog = publisher.load_daily_blog()
        plain = self.post()
        older = dict(self.post(), id="2026-11-22-daily-football", date="2026-11-22")
        index = daily_blog.blog_index([plain, older])
        self.assertIn('class="tile placeholder"><div class="logo-3d" aria-hidden="true">', index)
        self.assertIn('class="logo-3d-side back"', index)
        self.assertNotIn("yscc-emblem.png", index)
        self.assertNotIn('class="summary"', index)
        self.assertNotIn('class="tile-top"', index)
        with_photo = dict(older, hero={"src": "assets/photos/x.jpg", "alt": "写真"})
        index = daily_blog.blog_index([plain, with_photo])
        self.assertIn('class="story has-media"', index)
        self.assertIn('src="../assets/photos/x.jpg"', index)

    def test_the_top_page_goes_straight_from_the_header_to_the_posts(self):
        # ヘッダーのすぐ下が新着記事。キャッチコピー・紹介文・更新日の一言を戻さない（利用者の指定 2026-12-14）。
        top = (Path(__file__).resolve().parents[2] / "index.html").read_text(encoding="utf-8")
        between = top.split("<!-- /build:header -->")[1].split("<!-- build:journal -->")[0]
        for removed in ("intro-strip", "build:updated", "週末は、横浜でサッカーを。</p>", "独立ファンメディア ·"):
            self.assertNotIn(removed, between)

    def test_the_guide_is_ruled_panels_aligned_with_the_posts(self):
        # 「はじめての方へ」は罫で区切った面（MUNDIAL。利用者の指定 2026-12-14）。端は新着記事の格子と同じ --grid。
        top = (Path(__file__).resolve().parents[2] / "index.html").read_text(encoding="utf-8")
        guide = top.split('id="guide"')[1].split("</main>")[0]
        for part in ('class="guide-frame"', 'class="guide-top"', 'class="panel panel-lead"', 'class="panel-stack"',
                     'class="panel guide-faq"'):
            self.assertIn(part, guide)
        self.assertNotIn("panel-label", guide)    # 面の見出しの上に英語のラベルを付けない（利用者の指定）
        self.assertNotIn("top-club.jpg", guide)   # 「Y.S.C.C.横浜を知ろう」に写真を置かない（利用者の指定）
        arts = {"stadium-hodogaya.svg": "venue-art", "stadium-mitsuzawa.svg": "venue-art", "stadium-ysbase.svg": "panel-art"}
        for art, cls in arts.items():   # 会場ごとのスタジアムと YS-BASE の線画（scripts/draw_stadiums.py）
            self.assertIn(f'<figure class="{cls}"><img src="./assets/images/{art}"', guide)
            self.assertTrue((Path(__file__).resolve().parents[2] / "assets" / "images" / art).exists())
        css = (Path(__file__).resolve().parents[2] / "site.css").read_text(encoding="utf-8")
        self.assertIn(".guide-frame{max-width:var(--grid)", css)
        self.assertIn(".panel-title{font-size:18px;font-weight:700", css)   # 段の見出しと同じ大きさ
        self.assertIn(".section-bar h2{font-size:18px;font-weight:700", css)
        self.assertIn("max-width:var(--grid);margin-inline:auto}", css.split(".story-grid{")[1].split("}")[0] + "}")

    def test_css_and_js_urls_change_when_the_files_change(self):
        # nginx は .css/.js を7日間キャッシュさせる。URL に中身のハッシュが無いと、新しい HTML と古い CSS が
        # 組み合わさって部品が素の文字で出る（2026-12-14 に回る看板が「HAMAHAMA…」と並んだ）。
        daily_blog = publisher.load_daily_blog()
        post = self.post()
        for html in (daily_blog.page(post, [post]), daily_blog.blog_index([post])):
            self.assertRegex(html, r'href="\.\./site\.css\?v=[0-9a-f]{10}"')
            self.assertRegex(html, r'src="\.\./app\.js\?v=[0-9a-f]{10}"')
        top = (Path(__file__).resolve().parents[2] / "index.html").read_text(encoding="utf-8")
        self.assertIn(daily_blog.asset("./", "site.css"), top)
        self.assertIn(daily_blog.asset("./", "app.js"), top)

    def test_the_menu_hides_categories_without_posts(self):
        # 記事の無いカテゴリーはヘッダーにもフッターにも出さない（開くと空の一覧になる。利用者の指定 2026-12-14）。
        daily_blog = publisher.load_daily_blog()
        guide = dict(self.post(), category="観戦ガイド")
        for html in (daily_blog.blog_index([guide]), daily_blog.page(guide, [guide]), daily_blog.header("./", posts=[guide])):
            self.assertIn("?cat=" + quote("観戦ガイド"), html)
            for empty in ("試合情報", "横浜の街", "クラブを知る"):
                self.assertNotIn("?cat=" + quote(empty), html)
        town = dict(guide, id="2026-11-22-daily-football", category="横浜の街")
        self.assertIn("?cat=" + quote("横浜の街"), daily_blog.footer("./", [guide, town]))


if __name__ == "__main__":
    unittest.main()
