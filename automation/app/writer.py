"""Write one day's article with the OpenAI API, or refuse to.

Why a writer at all: scripts/daily_blog.py rotates 24 hand-written tips, so the
same body text returns every 24 days. The LLM gives a different article daily.

Why it can refuse: this is a fan site, and the first rule of the project is that
no match result, attendance figure, ticket availability, player quote or
recruitment detail may be invented. A model cannot know those, so anything that
looks like one is treated as a defect and the article is thrown away — the
caller then falls back to the hand-written rotation. A plain blog that repeats
itself is a small problem; a fan site inventing a scoreline is not.
"""
from __future__ import annotations

import base64
import json
import os
import re

# 2026-11-23: Anthropicのアカウントはクレジット残高不足で呼び出せず、このVPSに
# 残高のあるOpenAIキーがあったため、呼び出し先をOpenAIに置き換えた。
# 事業者を戻す場合は、この呼び出し部分だけを差し替える（判定とフォールバックは
# 事業者に依存しない）。両方を並べて持たないのは、どちらが使われているか
# 分からなくなるのを避けるため。
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
# 構造化した長めの記事（2,000〜3,500字）を1回で返させるため、出力の上限を大きく取る。
# 2,000 では途中で切れて finish_reason が length になり、毎回予備の記事に落ちる。
MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "6000"))
CATEGORIES = ("観戦ガイド", "クラブを知る", "横浜の街")
# 人が選べるカテゴリー。ブログ一覧の絞り込み（scripts/daily_blog.py の CATEGORIES）と同じ並び。
# 「試合情報」はLLMには書かせない（試合の事実を知らないため）が、人が書いた記事には使う。
EDIT_CATEGORIES = ("観戦ガイド", "試合情報", "横浜の街", "クラブを知る")

# LLMが使ってよい事実はこれだけ。サイトに既に載っている内容と、クライアントから
# 説明を受けたクラブの概要に限る。ここに無い年号・人名・出来事・数字は書かせない
# （2026-11-27 の記事に、裏付けのない「設立の経緯」が書かれていた）。
FACTS = """- Y.S.C.C.（横浜スポーツ＆カルチャークラブ）は1986年に始まった、横浜市の本牧エリアを拠点とする総合型地域スポーツクラブ。
- サッカーのトップチーム「Y.S.C.C.横浜」は日本フットボールリーグ（JFL）に所属している。
- JFLは全国のクラブが参加する11人制サッカーのリーグ。日程・順位・結果はJFL公式サイトで確認できる。
- ホームゲームの会場は試合ごとに異なる。主な会場は次の2つ。
  - 神奈川県立保土ケ谷公園サッカー場（横浜市保土ケ谷区）。保土ケ谷駅からバスを使う行き方がある。屋外の天然芝。
  - ニッパツ三ツ沢球技場（横浜市神奈川区）。三ツ沢上町駅から徒歩約15分。横浜駅方面からのバスもある。
- HOMEはY.S.C.C.横浜が主催する試合、AWAYは相手クラブのホームで行う試合。
- チケットはY.S.C.C.公式チケットサイトで扱う。無料登録して試合を選び、購入後はスマートフォンに表示するQRコードで入場する。スクリーンショットでは入場できない。
- 料金・発売状況・開場時刻・持ち込みや応援のルールは試合ごとに公式が案内する。
- YS-BASEはクラブが運営する横浜市瀬谷区の天然芝スポーツパーク。利用条件や空き状況はYS-BASE公式の予約ページで確認する。"""

SYSTEM = f"""あなたはY.S.C.C.横浜（日本フットボールリーグ=JFLに所属するサッカークラブ）を応援する
独立したファンメディア「HAMA」の編集者です。企業のオウンドメディアとして恥ずかしくない品質で、
読者が「次の週末にスタジアムへ行ってみよう」と思える、読みごたえのある記事を日本語で書きます。

使ってよい事実（これ以外の事実・年号・人名・出来事・数字は書かない）:
{FACTS}

絶対に守ること（破った記事は破棄されます）:
- 試合結果・スコア・順位・得点者を書かない。あなたは試合を見ていません。
- 観客数・来場者数を書かない。
- チケットの料金・残席・発売状況を書かない。「公式サイトで確認」と案内する。
- 選手・監督・クラブ関係者のコメントや発言を作らない。実在の選手名を書かない。
- スクールやイベントの募集条件・日程・定員を作らない。
- クラブの歴史・設立の経緯・エピソードを、上の事実以上に作らない（「〜という思いで集まった」など）。
- 店名・施設名・メニューなど、上にない固有名詞を作らない。
- 上にないサービスや手順（専用アプリ、紙のチケット、再入場、座席の種類、売店など）を書かない。
- クラブ公式を装わない。「独立したファンメディア」として書く。
- フットサル（F.LEAGUE）の話題を混ぜない。このメディアは11人制サッカー専門です。
- 具体的な数字（人数・金額・点数・時刻）を新しく作らない。住所の番地は書かない（区名と駅名まで）。
- クラブ名は必ず「Y.S.C.C.横浜」（クラブ全体を指すときは「Y.S.C.C.」）と書く。「YSC」「YSCC横浜」とは書かない。

文体:
- です・ます調。落ち着いた、信頼できる企業メディアの文章。
- 感嘆符（！）、絵文字、顔文字を使わない。煽らない。誇張しない。
- 「いかがでしたか」「〜してみてはいかがでしょうか」の多用、「魅力満載」「必見」などの決まり文句を使わない。
- 専門用語には短い説明を添える。断定できないことは断定しない。
- 事実確認が必要なところは「公式サイトの最新情報を確認してください」と書く。ただし記事全体で2回まで。
- 導入は読者の状況や気持ちから書き始める。「この記事では」「お伝えします」のような説明は1回まで。
- 1つの話題（チケットの買い方、会場への行き方など）は1つの章でだけ扱う。章をまたいで同じことを書かない。
- 抽象的な励まし（「気負わず楽しみましょう」等）で段落を埋めない。具体的な場面・見る場所・行動を書く。

構成（この順で、すべて埋める）:
- title: 記事の見出し。18〜36文字。読者が得られることが分かる具体的な言葉にする。日付は入れない。
- summary: 一覧とSNSに出る要約。60〜100文字。
- lead: 導入。200〜300文字。誰に向けた、何が分かる記事かを最初に示す。
- points: 「この記事でわかること」。ちょうど3つ。各20〜45文字の体言止めか短い文。
- sections: 本文の章。必ず5つ。
  - heading: 章の見出し。10〜28文字。
  - body: 必ず3段落。各段落は200〜260文字（4〜5文）。理由・具体的な場面・読者がとる行動を書き、
    1〜2文で終わる短い段落は書かない。
  - items: 箇条書きが役立つ章（持ち物・手順・確認事項）だけ3〜6項目（各10〜40文字）。不要なら空の配列。
- 本文全体（lead・sections）で3,000〜3,800文字。短い記事は破棄されます。同じ内容を章をまたいで繰り返さない。"""

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "title": {"type": "string", "description": "記事の見出し。18〜36文字。日付は含めない"},
        "summary": {"type": "string", "description": "一覧に出る要約。60〜100文字"},
        "lead": {"type": "string", "description": "導入。180〜280文字"},
        # minItems/maxItems はOpenAIのstrictモードが受け付けないため書かない。数は check() が判定する。
        "points": {"type": "array", "description": "この記事でわかること。ちょうど3つ",
                   "items": {"type": "string"}},
        "sections": {
            "type": "array",
            "description": "本文の章。必ず5つ",
            "items": {
                "type": "object",
                "properties": {
                    "heading": {"type": "string", "description": "章の見出し。10〜28文字"},
                    "body": {"type": "array", "description": "必ず3段落。各200〜260文字",
                             "items": {"type": "string"}},
                    "items": {"type": "array", "description": "箇条書き。不要なら空の配列",
                              "items": {"type": "string"}},
                },
                "required": ["heading", "body", "items"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["category", "title", "summary", "lead", "points", "sections"],
    "additionalProperties": False,
}

# 検出したら記事を捨てる表現。右側はログに出す理由。人が管理画面で直した本文にも使う。
BANNED = [
    (r"\d+\s*[-−–―ー]\s*\d+", "スコアのような数字の並び"),
    (r"\d+\s*点", "得点の記述"),
    (r"\d+\s*人(?!制)", "人数（観客数）の記述"),  # 「11人制」は除く
    (r"\d+\s*円", "料金の記述"),
    (r"観客数|来場者数|入場者数", "観客数の記述"),
    (r"残席|完売|売り切れ|売切|即完", "チケット在庫の記述"),
    (r"勝利し|勝っ|敗れ|敗戦|引き分け|黒星|白星", "試合結果の記述"),
    (r"語った|話した|述べた|とコメント|の談話", "関係者コメントの捏造"),
    (r"募集中|募集し|定員|申込締切", "募集条件の記述"),
    (r"優勝|昇格が決|降格が決", "順位の確定情報"),
    (r"フットサル|F\.LEAGUE|ysccfutsal", "フットサルの混入"),
    (r"公式(サイト|メディア|アカウント)です", "公式を装う表現"),
    # クラブ名の誤記。正しくは「Y.S.C.C.横浜」（クラブ全体は「Y.S.C.C.」）。2026-12-13 利用者の指摘。
    (r"(?<![A-Za-z.])YSC(?![A-Za-z])", "クラブ名の誤記（YSC → Y.S.C.C.）"),
    (r"Y\.S\.C\.(?!C)", "クラブ名の誤記（Y.S.C. → Y.S.C.C.）"),
    (r"YSCC横浜", "クラブ名の表記（「Y.S.C.C.横浜」と書く）"),
]

# AIの文章だけに課す文体の検査（人の編集には課さない）。
STYLE_NG = [
    (r"[!！]", "感嘆符"),
    (r"いかがでしたか", "決まり文句（いかがでしたか）"),
    (r"魅力満載|必見|見逃せない", "煽る決まり文句"),
]


def configured() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY", "").strip())


def status() -> str:
    """Why the writer is off, without printing any key material."""
    if not configured():
        return "OPENAI_API_KEY is not set"
    return f"configured (model {MODEL})"


def article_text(article: dict) -> list[str]:
    """LLM が書いた記事の文字をすべて並べる（禁止表現の検査と文字数に使う）。"""
    parts = [str(article.get("title", "")), str(article.get("summary", "")), str(article.get("lead", ""))]
    parts += [str(p) for p in article.get("points") or []]
    for section in article.get("sections") or []:
        parts.append(str(section.get("heading", "")))
        parts += [str(p) for p in section.get("body") or []]
        parts += [str(i) for i in section.get("items") or []]
    return [p for p in parts if p.strip()]


def check(article: dict, recent_titles: list[str]) -> list[str]:
    """Return every reason this article must not be published. Empty = publishable."""
    problems: list[str] = []
    category = article.get("category")
    if category not in CATEGORIES:
        problems.append(f"カテゴリーが規定外: {category!r}")
    title = str(article.get("title", ""))
    summary = str(article.get("summary", ""))
    lead = str(article.get("lead", ""))
    points = article.get("points") or []
    sections = article.get("sections") or []
    if not 12 <= len(title) <= 48:
        problems.append(f"タイトルの長さが範囲外: {len(title)}文字")
    if not 40 <= len(summary) <= 140:
        problems.append(f"要約の長さが範囲外: {len(summary)}文字")
    if not 120 <= len(lead) <= 400:
        problems.append(f"導入の長さが範囲外: {len(lead)}文字")
    if not isinstance(points, list) or len(points) != 3 or not all(8 <= len(str(p)) <= 80 for p in points):
        problems.append("「この記事でわかること」が3つでない、または長さが範囲外")
    if not isinstance(sections, list) or not 4 <= len(sections) <= 6:
        problems.append(f"章の数が範囲外: {len(sections) if isinstance(sections, list) else type(sections)}")
    else:
        for index, section in enumerate(sections, 1):
            heading = str(section.get("heading", ""))
            body = section.get("body") or []
            items = section.get("items") or []
            if not 4 <= len(heading) <= 40:
                problems.append(f"{index}章の見出しの長さが範囲外")
            if not 2 <= len(body) <= 4:
                problems.append(f"{index}章の段落数が範囲外: {len(body)}")
            if any(not isinstance(p, str) or not 80 <= len(p) <= 400 for p in body):
                problems.append(f"{index}章に短すぎる／長すぎる段落がある")
            if items and (len(items) > 8 or any(not 4 <= len(str(i)) <= 80 for i in items)):
                problems.append(f"{index}章の箇条書きが範囲外")
        total = len(lead) + sum(len(str(p)) for s in sections for p in (s.get("body") or []))
        if total < 1800:
            problems.append(f"本文が短すぎる: {total}文字（1,800文字以上）")
    if title in recent_titles or any(title and title in t for t in recent_titles):
        problems.append("最近の記事と同じタイトル")
    text = article_text(article)
    problems.extend(banned_problems(text))
    joined = "\n".join(text)
    for pattern, reason in STYLE_NG:
        found = re.search(pattern, joined)
        if found:
            problems.append(f"文体: {reason}（該当: {found.group(0)!r}）")
    return problems


def banned_problems(parts: list[str]) -> list[str]:
    """BANNED に当たる表現をすべて返す。LLMの出力にも管理者の編集にも同じ判定を使う。"""
    text = "\n".join(parts)
    problems = []
    for pattern, reason in BANNED:
        found = re.search(pattern, text)
        if found:
            problems.append(f"{reason}（該当: {found.group(0)!r}）")
    return problems


def edit_problems(article: dict) -> list[str]:
    """管理画面で人が直した記事を公開してよいか。空なら公開できる。

    article は {"category", "title", "summary", "texts"}。texts は本文ブロックの文字を並べたもの
    （drafts.content() が daily_blog.block_texts で作る。画像の説明文と注記も入る）。
    段落の長さや題材の重なりは LLM の品質管理なので、人の編集には課さない。
    **禁止表現は人が書いても公開しない。** 架空の試合結果・観客数を載せないという
    方針は、書き手がAIでも人でも同じだから（docs/admin.md）。
    """
    problems: list[str] = []
    if article.get("category") not in EDIT_CATEGORIES:
        problems.append(f"カテゴリーが規定外: {article.get('category')!r}")
    title = str(article.get("title", "")).strip()
    summary = str(article.get("summary", "")).strip()
    body = [str(p) for p in article.get("texts") or [] if str(p).strip()]
    if not title:
        problems.append("タイトルが空です")
    if not summary:
        problems.append("要約が空です")
    if not body:
        problems.append("本文が空です")
    problems.extend(banned_problems([title, summary, *body]))
    return problems


# 読者像。記事ごとに1人に絞って書かせる（誰にでも向けた文章は誰にも届かない）。
# 記事ページの「こんな方へ」に表示する。
READERS = {
    "first": "はじめてスタジアムへ行く、横浜・神奈川に住む社会人",
    "family": "子どもと一緒に週末の過ごし方を探している家族",
    "player": "サッカー経験があり、地元のクラブをもっと知りたい人",
    "town": "横浜の街歩きやお出かけが好きな人",
    "local": "地域のスポーツ活動に関心がある、横浜で暮らす人",
}

# 題材と読者を日付で回す。空のプロンプトだと「スタジアム周辺の街歩き」のような無難な
# 題材に寄り、3回続けてほぼ同じ記事になった（2026-11-23の実測）。
THEMES = (
    ("初観戦の準備（持ち物・服装・到着時刻の考え方）", "first"),
    ("スタジアムへの行き方と、2つの会場の見分け方", "first"),
    ("サッカーの見どころ（ボールのない場所の動き）", "player"),
    ("電子チケットの買い方と当日の入場の流れ", "first"),
    ("家族や子どもと行くサッカー観戦の準備と楽しみ方", "family"),
    ("一人で行く観戦の楽しみ方", "first"),
    ("友人をサッカー観戦に誘うときの伝え方", "first"),
    ("セットプレー（コーナーキック・フリーキック）の見方", "player"),
    ("守備から攻撃に変わる瞬間の面白さ", "player"),
    ("ゴールキーパーの仕事を見る", "player"),
    ("JFLというリーグの位置づけと、地域クラブを応援する意味", "local"),
    ("総合型地域スポーツクラブとしてのY.S.C.C.と、本牧・横浜とのつながり", "local"),
    ("横浜の街とスポーツ観戦のある週末の組み立て方", "town"),
    ("観戦後に次の試合を探す習慣", "first"),
    ("選手の名前を覚えていく楽しみ", "first"),
    ("スタジアムでの撮影とまわりへの配慮", "family"),
    ("ホームとアウェーの違いと、それぞれの楽しみ方", "player"),
    ("天然芝のYS-BASEで、観るだけでなく自分でもボールを蹴る楽しみ", "family"),
)


def theme_for(date: str) -> tuple[str, str]:
    """(題材, 読者像) を返す。"""
    from datetime import datetime
    ordinal = datetime.strptime(date, "%Y-%m-%d").date().toordinal()
    theme, reader = THEMES[ordinal % len(THEMES)]
    return theme, READERS[reader]


def build_prompt(date: str, recent_titles: list[str], retry_reasons: list[str] | None = None) -> str:
    recent = "\n".join("- " + t for t in recent_titles[:20]) or "- （まだありません）"
    theme, reader = theme_for(date)
    return f"""{date}（日本時間）に公開する記事を1本書いてください。

今日の題材: {theme}
想定する読者: {reader}
この読者が実際に抱く疑問や不安から書き始め、読み終えたときに次の行動（試合日程を見る、
チケットサイトを確認する、会場への行き方を調べる等）が具体的に分かる記事にしてください。
題材から外れた無難な内容にしないでください。

直近に公開した記事のタイトル（内容と切り口が重ならないようにしてください）:
{recent}

出力はスキーマどおりのJSONのみ。タイトルに日付は入れないでください。""" + (
        "\n\n前回の原稿は次の理由で使えませんでした。直して書き直してください:\n"
        + "\n".join("- " + r for r in retry_reasons) if retry_reasons else "")


# 1回目が検査で落ちたら、理由を添えてもう1回だけ書かせる。gpt-4.1-mini は文字数の
# 指示より短く書くことが多く（2026-12-13 の試行で 1,300字前後）、理由を返すと直る。
# 回数を増やさないのは、禁止表現で落ちた記事を何度も書き直させて通すことを避けるため。
ATTEMPTS = 2


def write_article(date: str, recent_titles: list[str], client=None) -> dict | None:
    """OpenAI API calls (at most ATTEMPTS). Returns a checked article, or None (caller falls back)."""
    if not configured():
        print(f"[LLM] skipped: {status()}")
        return None
    if client is None:
        import openai  # imported here so the container runs without a key
        client = openai.OpenAI()
    reasons: list[str] = []
    for attempt in range(1, ATTEMPTS + 1):
        article = _call(client, date, recent_titles, reasons)
        if article is None:
            return None
        problems = check(article, recent_titles)
        if not problems:
            article["audience"] = theme_for(date)[1]
            print(f"[LLM] wrote: {article['title']}")
            return article
        for problem in problems:
            print(f"[LLM] rejected (attempt {attempt}): {problem}")
        # 禁止表現（架空の結果・数字・コメント等）を含んだ原稿は書き直させない。
        # 書き直しで表現だけ消えても、同じ思い込みが別の形で残りうるため。
        if banned_problems(article_text(article)):
            return None
        reasons = problems
    return None


def _call(client, date: str, recent_titles: list[str], reasons: list[str]) -> dict | None:
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": build_prompt(date, recent_titles, reasons or None)},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "blue_court_article", "strict": True, "schema": SCHEMA},
            },
        )
    except Exception as error:  # an API outage must not stop the blog
        print(f"[LLM] call failed, falling back to the written rotation: {error}")
        return None
    choice = response.choices[0]
    if choice.finish_reason != "stop":
        # length なら本文が途中で切れている。refusal なら拒否された。
        print(f"[LLM] unusable finish_reason={choice.finish_reason!r}")
        return None
    try:
        return json.loads(choice.message.content)
    except (TypeError, ValueError) as error:
        print(f"[LLM] could not read the response: {error}")
        return None


# --- 写真の確認 ---------------------------------------------------------------
# Drive の写真は記事と無関係に並んでいる。記事に付ける前に、同じモデルに写真を見せて
# 「写真の説明（代替テキスト）」と「この記事の写真として誤解を生まないか」を答えさせる
# （2026-12-14。それまでは固定の説明文で、古い順に機械的に付けていた。沖縄のアウェイ戦の写真が
# 横浜の会場の記事に付き、説明文はすべて別の告知画像のものだった）。

PHOTO_SYSTEM = """あなたはサッカーのファンメディアの写真編集者です。写真を見て、JSONだけで答えます。
- alt: 目の見えない読者のための写真の説明。日本語で20〜60文字。写っているものだけを書く。
  選手名・背番号から推測した名前・チーム名・会場名・日付・スコア・勝敗・観客数は書かない（写真からは確かめられない）。
- fits: この写真を記事の一番上に置いたとき、読者が記事の内容について誤解しないなら true。
  例: 会場・アクセス・横浜の街の記事に、別の場所とわかる写真や試合中の選手のアップは false。
  観戦の楽しみ方・プレーの見どころの記事に、試合中の写真は true。
  ゴールキーパーの記事に、ゴールキーパーが写っていない写真は false。
  クラブの歴史の記事に、特定の試合の写真は false。
  文字や告知のデザインが主の画像、人物の顔だけが大きく写った写真、ぼけて何かわからない写真は false。
- reason: fits の理由を日本語で40文字以内。"""

PHOTO_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["alt", "fits", "reason"],
    "properties": {"alt": {"type": "string"}, "fits": {"type": "boolean"}, "reason": {"type": "string"}},
}


def judge_photo(jpeg: bytes, article: dict, client=None) -> dict | None:
    """{"alt", "fits", "reason"}。API が使えない・答えが読めないときは None（写真を付けない側に倒す）。

    article は category / headline（または title）/ summary を持つ記事か下書き。
    説明文に禁止表現（スコア・結果など）が入ったら、その写真は使わない（fits=False）。"""
    if client is None:
        if not configured():
            return None
        import openai
        client = openai.OpenAI()
    headline = article.get("headline") or article.get("title") or ""
    text = (f"カテゴリー: {article.get('category', '')}\nタイトル: {headline}\n"
            f"要約: {article.get('summary', '')}\nこの記事の写真として使えるか判断してください。")
    image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=400,
            messages=[
                {"role": "system", "content": PHOTO_SYSTEM},
                {"role": "user", "content": [{"type": "text", "text": text},
                                             {"type": "image_url", "image_url": {"url": image, "detail": "low"}}]},
            ],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "photo_check", "strict": True, "schema": PHOTO_SCHEMA}},
        )
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            print(f"[PHOTO] check unusable finish_reason={choice.finish_reason!r}")
            return None
        verdict = json.loads(choice.message.content)
    except Exception as error:  # 写真の確認が落ちても記事の下書きは止めない
        print(f"[PHOTO] check failed: {error}")
        return None
    alt = str(verdict.get("alt", "")).strip()
    fits = bool(verdict.get("fits"))
    reason = str(verdict.get("reason", "")).strip()
    if not alt or len(alt) > 80 or banned_problems([alt]):
        fits, reason = False, f"説明文が使えない: {alt[:40]}"
    return {"alt": alt, "fits": fits, "reason": reason}
