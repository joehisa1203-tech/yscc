"""Tests for the Claude-written article path.

They stub the API client, so they run with no key and no network.
Break a guardrail on purpose (remove a pattern from writer.BANNED) and the
matching test must fail.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from automation.app import config, publisher, writer


PARAGRAPH = ("初めてのスタジアムでは、席を探す時間や飲み物を買う時間が思ったよりかかります。開場時刻は試合ごとに"
             "違うので、公式の案内を見てから家を出る時間を決めましょう。席に着いたら、ピッチ全体を一度見渡して"
             "みてください。ゴールの位置やベンチの場所が分かると、試合が始まってから目で追いやすくなります。"
             "ウォームアップの時間は選手を近くで見られる機会で、パスの速さやボールを蹴る音など、映像では"
             "分かりにくい部分を感じられます。")


def good_article(**overrides) -> dict:
    article = {
        "category": "観戦ガイド",
        "title": "スタジアムに着いてから試合開始までの過ごし方",
        "summary": "開場からキックオフまでの時間も観戦の一部です。初めてでも落ち着いて楽しむための順番を整えました。",
        "lead": "はじめてY.S.C.C.横浜の試合を観に行く方に向けて、スタジアムに着いてからキックオフまでの過ごし方を"
                "まとめました。席の探し方、ピッチの見方、ウォームアップの楽しみ方を順番に紹介します。"
                "開場時刻や持ち込みのルールは試合ごとに違うため、出発前に公式サイトの最新情報を確認してください。",
        "points": ["到着してから席に着くまでの流れ", "ピッチ全体を見渡すときのポイント", "ウォームアップを見る楽しみ"],
        "sections": [
            {"heading": "まずは席を探す時間を見込む", "body": [PARAGRAPH, PARAGRAPH, PARAGRAPH], "items": []},
            {"heading": "ピッチ全体を一度見渡してみる", "body": [PARAGRAPH, PARAGRAPH], "items": []},
            {"heading": "ウォームアップは近くで見られる時間", "body": [PARAGRAPH, PARAGRAPH], "items": []},
            {"heading": "出発前に確かめておきたいこと", "body": [PARAGRAPH, PARAGRAPH],
             "items": ["試合の会場名", "キックオフの時刻", "チケットの表示方法"]},
        ],
    }
    article.update(overrides)
    return article


def with_text(article: dict, text: str) -> dict:
    """最初の章の最初の段落の頭に text を足した記事。"""
    article["sections"][0]["body"][0] = text + article["sections"][0]["body"][0]
    return article


class FakeResponse:
    """openai の chat.completions.create が返す形の最小版。"""

    def __init__(self, payload, finish_reason="stop"):
        message = mock.Mock(content=json.dumps(payload, ensure_ascii=False))
        self.choices = [mock.Mock(finish_reason=finish_reason, message=message)]


class FakeClient:
    def __init__(self, payload, finish_reason="stop"):
        self.payload = payload
        self.finish_reason = finish_reason
        self.calls: list[dict] = []

    class _Completions:
        def __init__(self, outer):
            self.outer = outer

        def create(self, **kwargs):
            self.outer.calls.append(kwargs)
            payload = self.outer.payload
            if isinstance(payload, list):           # 呼ばれるたびに次の答えを返す
                payload = payload[min(len(self.outer.calls), len(payload)) - 1]
            if isinstance(payload, Exception):
                raise payload
            return FakeResponse(payload, self.outer.finish_reason)

    @property
    def chat(self):
        return mock.Mock(completions=self._Completions(self))


class GuardrailTest(unittest.TestCase):
    def test_a_clean_article_passes(self):
        self.assertEqual(writer.check(good_article(), []), [])

    def test_rejects_an_invented_scoreline(self):
        article = with_text(good_article(), "前節は2-1で勝利しました。")
        self.assertTrue(any("スコア" in p for p in writer.check(article, [])))

    def test_rejects_an_invented_attendance(self):
        article = with_text(good_article(), "この日は3200人が集まりました。")
        self.assertTrue(writer.check(article, []))

    def test_rejects_an_invented_price(self):
        article = with_text(good_article(), "当日券は2000円です。")
        self.assertTrue(any("料金" in p for p in writer.check(article, [])))

    def test_rejects_a_fabricated_quote(self):
        article = with_text(good_article(), "監督は『次も勝ちます』と語った。")
        self.assertTrue(writer.check(article, []))

    def test_rejects_futsal_content(self):
        # .github/workflows/publish.yml fails the build on these words.
        article = with_text(good_article(), "フットサルの試合も見に行きましょう。")
        self.assertTrue(any("フットサル" in p for p in writer.check(article, [])))

    def test_rejects_an_off_list_category(self):
        self.assertTrue(writer.check(good_article(category="お知らせ"), []))

    def test_rejects_a_repeated_title(self):
        article = good_article()
        self.assertTrue(writer.check(article, ["2026年11月22日のYSCC観戦ノート｜" + article["title"]]))

    def test_rejects_too_few_sections(self):
        article = good_article()
        article["sections"] = article["sections"][:2]
        self.assertTrue(writer.check(article, []))

    def test_rejects_a_thin_article(self):
        # 短く中身のない記事を出さない（2026-12-13 利用者の指摘）。各段落を短くすると本文の合計が足りない。
        article = good_article()
        for section in article["sections"]:
            section["body"] = [PARAGRAPH[:90], PARAGRAPH[:90]]
        self.assertTrue(any("短すぎる" in p for p in writer.check(article, [])))

    def test_rejects_a_wrong_club_name(self):
        # 正しくは「Y.S.C.C.横浜」。YSC・Y.S.C.・YSCC横浜 は人が書いても公開しない。
        for wrong in ("YSCの試合", "Y.S.C.横浜", "YSCC横浜の試合"):
            article = with_text(good_article(), wrong + "を観に行こう。")
            self.assertTrue(any("クラブ名" in p for p in writer.check(article, [])), wrong)
        self.assertEqual(writer.banned_problems(["Y.S.C.C.横浜とY.S.C.C.、YSCCの記事"]), [])

    def test_eleven_a_side_is_not_an_attendance_figure(self):
        self.assertEqual(writer.banned_problems(["JFLは11人制サッカーのリーグです。"]), [])

    def test_rejects_exclamation_marks_from_the_model(self):
        article = with_text(good_article(), "スタジアムへ行こう！")
        self.assertTrue(any("感嘆符" in p for p in writer.check(article, [])))

    def test_the_prompt_names_a_reader_and_the_allowed_facts(self):
        prompt = writer.build_prompt("2026-12-13", [])
        self.assertIn("想定する読者", prompt)
        # 検索キーワード（SEO。2026-12-14）を題材ごとに渡し、読者の疑問から章を組ませる。
        self.assertIn("検索キーワード: " + writer.theme_for("2026-12-13")[2], prompt)
        self.assertIn("reader_questions", writer.SYSTEM)
        self.assertEqual(writer.SCHEMA["required"][0], "reader_questions")
        self.assertTrue(all(len(t) == 3 and t[2] for t in writer.THEMES))
        self.assertIn("1986年", writer.SYSTEM)
        self.assertIn("本牧", writer.SYSTEM)


class WriteArticleTest(unittest.TestCase):
    def test_returns_the_article_and_sends_the_schema(self):
        client = FakeClient(good_article())
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            article = writer.write_article("2026-11-24", ["前の記事"], client=client)
        self.assertEqual(article["category"], "観戦ガイド")
        self.assertTrue(article["audience"])                  # 読者像は題材の割り当てから付く
        sent = client.calls[0]
        self.assertEqual(sent["response_format"]["type"], "json_schema")
        self.assertTrue(sent["response_format"]["json_schema"]["strict"])
        # gpt-6 系は max_tokens と temperature を受け付けない（400）。2026-12-14 に実APIで確認。
        self.assertIn("max_completion_tokens", sent)
        self.assertNotIn("max_tokens", sent)
        self.assertNotIn("temperature", sent)
        self.assertNotIn("reader_questions", article)       # 章を組むための下書きは残さない
        system, user = sent["messages"]
        self.assertIn("スコア", system["content"])        # prohibitions are sent
        self.assertIn("前の記事", user["content"])        # avoids repeats

    def test_returns_none_without_a_key(self):
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            self.assertIsNone(writer.write_article("2026-11-24", []))

    def test_returns_none_when_the_api_fails(self):
        client = FakeClient(RuntimeError("503 overloaded"))
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            self.assertIsNone(writer.write_article("2026-11-24", [], client=client))

    def test_returns_none_on_a_truncated_or_refused_answer(self):
        client = FakeClient(good_article(), finish_reason="length")
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            self.assertIsNone(writer.write_article("2026-11-24", [], client=client))

    def test_returns_none_when_a_guardrail_trips(self):
        bad = with_text(good_article(), "前節は3-0で勝利しました。")
        client = FakeClient([bad, good_article()])
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            self.assertIsNone(writer.write_article("2026-11-24", [], client=client))
        # 架空のスコアを書いた原稿は書き直させない（表現だけ消して通るのを防ぐ）
        self.assertEqual(len(client.calls), 1)

    def test_a_short_article_is_rewritten_once_with_the_reason(self):
        short = good_article()
        short["sections"] = short["sections"][:2]
        client = FakeClient([short, good_article()])
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            article = writer.write_article("2026-11-24", [], client=client)
        self.assertIsNotNone(article)
        self.assertEqual(len(client.calls), 2)
        retry_prompt = client.calls[1]["messages"][1]["content"]
        self.assertIn("前回の原稿は次の理由で使えませんでした", retry_prompt)
        self.assertIn("章", retry_prompt)

    def test_gives_up_after_the_second_short_article(self):
        short = good_article()
        short["sections"] = short["sections"][:2]
        client = FakeClient(short)
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key-not-real"}):
            self.assertIsNone(writer.write_article("2026-11-24", [], client=client))
        self.assertEqual(len(client.calls), writer.ATTEMPTS)


class EditProblemsTest(unittest.TestCase):
    """管理画面で人が直した記事の判定。"""

    def test_a_short_human_edit_is_publishable(self):
        # 段落の長さはLLMの品質管理なので、人の編集には課さない。
        article = {"category": "試合情報", "title": "次のホーム戦", "summary": "三ツ沢へ行こう。",
                   "texts": ["短い段落でもよい。"]}
        self.assertEqual(writer.edit_problems(article), [])

    def test_a_human_cannot_publish_an_invented_scoreline_either(self):
        article = {"category": "観戦ガイド", "title": "快勝", "summary": "要約",
                   "texts": ["Y.S.C.C.は2-1で勝利した。"]}
        found = writer.edit_problems(article)
        self.assertTrue(any("スコア" in p for p in found))
        self.assertTrue(any("試合結果" in p for p in found))

    def test_rejects_an_empty_body(self):
        self.assertTrue(writer.edit_problems({"category": "観戦ガイド", "title": "a",
                                              "summary": "b", "texts": ["  "]}))


class ExportSiteTest(unittest.TestCase):
    # SITE_EXPORT_DIR も必ず差し替える。SITE_ROOT だけ差し替えると、公開先の既定値
    # （コンテナでは /public = /var/www/yscc）へ偽のファイルを書き出し、**公開中のサイトを
    # 壊す**。2026-11-23に実際に起き、index.html が 13バイトの "<html></html>" に、
    # blog/ が a.html 1本だけになった。しかも検査対象が公開先だったため、テストは緑のまま
    # 通っていた（偽のファイルが「コピーされた」ので assert が満たされてしまう）。
    def test_copies_public_files_and_leaves_secrets_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            export = Path(tmp) / "public"
            (root / "index.html").write_text("<html></html>", encoding="utf-8")
            (root / ".env").write_text("OPENAI_API_KEY=must-not-be-published", encoding="utf-8")
            (root / "secrets").mkdir()
            (root / "secrets" / "key.json").write_text("{}", encoding="utf-8")
            (root / "blog").mkdir()
            (root / "blog" / "a.html").write_text("a", encoding="utf-8")
            (root / "admin-data").mkdir()
            (root / "admin-data" / "drafts.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(config, "SITE_ROOT", root), \
                 mock.patch.object(config, "SITE_EXPORT_DIR", export):
                target = publisher.export_site()
            # 書き出し先が差し替えた一時ディレクトリであること自体を検査する。
            # ここを見ていないと、公開先へ書いていても気づけない。
            self.assertEqual(target, export)
            self.assertTrue((target / "index.html").exists())
            self.assertTrue((target / "blog" / "a.html").exists())
            self.assertFalse((target / ".env").exists())
            self.assertFalse((target / "secrets").exists())
            # 下書きと管理者のパスワードハッシュは公開しない。
            self.assertFalse((target / "admin-data").exists())



class JudgePhotoTest(unittest.TestCase):
    ARTICLE = {"category": "観戦ガイド", "headline": "ゴールキーパーに注目", "summary": "要約"}

    def test_returns_the_alt_and_the_fit(self):
        client = FakeClient({"alt": "ゴール前でボールを止めるゴールキーパー", "fits": True, "reason": "主題と一致"})
        verdict = writer.judge_photo(b"jpeg", self.ARTICLE, client=client)
        self.assertEqual(verdict, {"alt": "ゴール前でボールを止めるゴールキーパー", "fits": True, "reason": "主題と一致"})
        sent = client.calls[0]["messages"][1]["content"]
        self.assertEqual(sent[1]["type"], "image_url")              # 写真そのものを見せている
        self.assertIn("ゴールキーパーに注目", sent[0]["text"])       # 記事と照らしている

    def test_a_description_with_banned_content_makes_the_photo_unusable(self):
        client = FakeClient({"alt": "3-0で勝利して喜ぶ選手たち", "fits": True, "reason": ""})
        self.assertFalse(writer.judge_photo(b"jpeg", self.ARTICLE, client=client)["fits"])

    def test_an_api_failure_returns_none(self):
        self.assertIsNone(writer.judge_photo(b"jpeg", self.ARTICLE, client=FakeClient(RuntimeError("503"))))


if __name__ == "__main__":
    unittest.main()
