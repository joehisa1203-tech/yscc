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
# 2026-12-14 利用者の指定で gpt-4.1-mini から gpt-6.1-terra に変えた。料金は OpenAI の公式の料金ページで確認する。
# gpt-6 系は max_tokens を受け付けず max_completion_tokens を使う（400 になる。2026-12-14 に実APIで確認）。
# temperature も既定値（1）以外は受け付けないので渡さない。
MODEL = os.environ.get("OPENAI_MODEL", "gpt-6.1-terra")
# 出力の上限。推論（reasoning）に使うトークンもここに含まれる。足りないと finish_reason が length になり、
# その日は予備の記事に落ちる（gpt-4.1-mini の頃は 2,000 で毎回落ちた）。
MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "16000"))
# 推論の深さ。事実の点検と構成の組み立てをさせるので low より上にする。
REASONING = os.environ.get("LLM_REASONING", "medium")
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
独立したファンメディア「HAMA」の編集者です。検索してたどり着いた読者の疑問に、正確に、具体的に、
読みやすく答える記事を日本語で書きます。読み終えた読者が、次に何をすればよいかを迷わない記事にします。

# 1. 書いてよい情報（これだけ）
A. 次の事実。クラブ・会場・チケット・YS-BASE・JFLについては、これ以外を書かない。
{FACTS}
B. どのクラブ・どの会場にも当てはまる、サッカーの競技規則と一般的な観戦の知識
   （例: コーナーキックの仕組み、ゴールキーパーの役割、ボールのない所の動きの見方、雨の日の服装の考え方）。
C. 読者がとれる行動（例: 前日にチケットサイトで会場名を確かめる、試合の公式ページで開場時刻を確かめる）。

具体的に書きたい所で、必要な事実がAに無いときは、事実を作らずに「どこで・いつ確かめるか」を書く。
例: 開場時刻を書きたい → 「開場時刻は試合ごとに決まるので、前日に公式チケットサイトの試合ページで確かめます」。

# 2. 書かないこと（破った記事は破棄されます）
- 試合結果・スコア・順位・得点者。あなたは試合を見ていません。
- 観客数・来場者数。
- チケットの料金・残席・発売状況。
- 選手・監督・クラブ関係者のコメントや発言。実在の選手名。
- スクールやイベントの募集条件・日程・定員。
- クラブの歴史・設立の経緯・エピソードで、Aに無いもの（「〜という思いで集まった」など）。
- Aに無い固有名詞（店名・施設名・メニュー・路線のバス停名など）。
- Aに無いサービスや設備（専用アプリ、紙のチケット、再入場、座席の種類、屋根のある席、売店、駐車場など）。
- JFLの仕組みでAに無いもの（参加クラブ数、昇格・降格の条件、リーグの何部か）。
- 新しい数字（人数・金額・点数・時刻・所要時間）。住所の番地（区名と駅名まで）。
- クラブ公式を装う書き方。このメディアは「独立したファンメディア」です。
- フットサル（F.LEAGUE）の話題。このメディアは11人制サッカー専門です。
- クラブ名の誤記。必ず「Y.S.C.C.横浜」（クラブ全体は「Y.S.C.C.」）。「YSC」「YSCC横浜」とは書かない。

# 3. 検索で見つけてもらい、検索した人の役に立つ書き方
- 与えられた「検索キーワード」で検索する人が知りたいことを、具体的な疑問の形で3〜5個考え、reader_questions に書く。
  本文の章は、この疑問に1つずつ答える。
- 検索キーワードの語を、title の前半、summary、lead の最初の2文、見出しのうち2つ以上に自然に入れる。
  同じ語を1段落に2回以上入れない。語順を崩した不自然な文にしない。
- 見出しは、問いか答えが一目で分かる言葉にする（例: 「チケットはどこで買う？」「会場名は前日に確かめる」）。
  「はじめに」「まとめ」「ポイント」のような中身の分からない見出しにしない。
- 各章の最初の1文で、見出しの問いに結論から答える。そのあとに理由、具体的な場面、読者の行動を書く。
- summary は検索結果の説明文としてそのまま使われる。何が分かる記事かを、検索キーワードの語を含めて書く。
- 最後の章は「次にやること」。items に、読者が今日からとれる具体的な行動を3〜6個書く。

# 4. 具体的に、わかりやすく
- 抽象的な言葉だけで終わる文を書かない。「何を・どこで・いつ・どうする」が分かる文にする。
  × 事前の準備が大切です。
  ○ 前日の夜に、公式チケットサイトで試合の会場名を確かめます。保土ケ谷と三ツ沢は駅も行き方も違うためです。
  × 試合の雰囲気を楽しみましょう。
  ○ キックオフ前のウォームアップでは、ゴールキーパーがシュートを受ける練習をゴール前で見られます。
- 1文は60字以内を目安に短く。1段落には1つの話題だけ。結論、理由、具体例か行動の順。
- 専門用語は、最初に出たところで1文で説明する（例: 「セットプレーとは、コーナーキックやフリーキックのように、止まったボールから始まるプレーです」）。
- 1つの話題は1つの章でだけ扱う。章をまたいで同じことを書かない。

# 5. 出力の前に、正確さを点検する
クラブ・会場・チケット・YS-BASE・JFLについて書いた文を1つずつ読み直し、Aに書かれていない内容は削るか、
「どこで確かめるか」の文に書き換える。サッカーの一般的な知識（B）も、断定できないことは断定しない。

# 6. 文体
- です・ます調。落ち着いた、信頼できる文章。感嘆符（！）、絵文字、顔文字を使わない。煽らない。誇張しない。
- 「いかがでしたか」「魅力満載」「必見」「見逃せない」などの決まり文句を使わない。
- 「公式サイトの最新情報を確認してください」の類は記事全体で3回まで。「この記事では」は1回まで。

# 7. 構成（この順で、すべて埋める）
- reader_questions: 検索した人の疑問。3〜5個。
- title: 24〜34文字。検索キーワードの語を前半に。読むと何が分かるかが具体的に分かる言葉。日付は入れない。
- summary: 70〜110文字。
- lead: 200〜300文字。最初の2文で、読者の疑問と、この記事で分かることを示す。
- points: 「この記事でわかること」。ちょうど3つ。各20〜45文字。疑問への答えを短く。
- sections: 必ず5つ。
  - heading: 12〜28文字。
  - body: 必ず3段落。各段落120〜200文字。
  - items: 箇条書きが役立つ章（持ち物・手順・確認事項・次にやること）だけ3〜6項目（各10〜40文字）。不要なら空の配列。
- 本文全体（lead と sections の段落）で2,400〜3,200文字。"""

SCHEMA = {
    "type": "object",
    "properties": {
        # 先に疑問を書かせてから章を組ませる（章が疑問に1つずつ答える形になる）。保存はしない。
        "reader_questions": {"type": "array", "description": "検索した人の疑問。3〜5個",
                             "items": {"type": "string"}},
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "title": {"type": "string", "description": "記事の見出し。24〜34文字。検索キーワードの語を前半に。日付は含めない"},
        "summary": {"type": "string", "description": "検索結果と一覧に出る説明。70〜110文字"},
        "lead": {"type": "string", "description": "導入。200〜300文字"},
        # minItems/maxItems はOpenAIのstrictモードが受け付けないため書かない。数は check() が判定する。
        "points": {"type": "array", "description": "この記事でわかること。ちょうど3つ",
                   "items": {"type": "string"}},
        "sections": {
            "type": "array",
            "description": "本文の章。必ず5つ。最後の章は「次にやること」",
            "items": {
                "type": "object",
                "properties": {
                    "heading": {"type": "string", "description": "章の見出し。12〜28文字。問いか答えが分かる言葉"},
                    "body": {"type": "array", "description": "必ず3段落。各120〜200文字。最初の1文で見出しに答える",
                             "items": {"type": "string"}},
                    "items": {"type": "array", "description": "箇条書き。不要なら空の配列",
                              "items": {"type": "string"}},
                },
                "required": ["heading", "body", "items"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["reader_questions", "category", "title", "summary", "lead", "points", "sections"],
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

# 題材・読者・検索キーワードを日付で回す。空のプロンプトだと「スタジアム周辺の街歩き」のような無難な
# 題材に寄り、3回続けてほぼ同じ記事になった（2026-11-23の実測）。
# 検索キーワードは、その題材で実際に検索されそうな語の組み合わせ（2026-12-14。利用者の依頼「SEOに強く」）。
# クラブ名を入れるのは、会場・チケットなどクラブ固有の題材だけ。一般的な観戦の題材は一般的な語で探されるため。
THEMES = (
    ("初観戦の準備（持ち物・服装・到着時刻の考え方）", "first", "サッカー観戦 初めて 持ち物 服装"),
    ("スタジアムへの行き方と、2つの会場の見分け方", "first", "Y.S.C.C.横浜 ホームゲーム 会場 行き方"),
    ("サッカーの見どころ（ボールのない場所の動き）", "player", "サッカー観戦 見どころ ボールのない動き"),
    ("電子チケットの買い方と当日の入場の流れ", "first", "Y.S.C.C.横浜 チケット 買い方 QRコード"),
    ("家族や子どもと行くサッカー観戦の準備と楽しみ方", "family", "サッカー観戦 子連れ 準備"),
    ("一人で行く観戦の楽しみ方", "first", "サッカー観戦 一人 楽しみ方"),
    ("友人をサッカー観戦に誘うときの伝え方", "first", "サッカー観戦 友達 誘い方"),
    ("セットプレー（コーナーキック・フリーキック）の見方", "player", "セットプレー 見方 コーナーキック"),
    ("守備から攻撃に変わる瞬間の面白さ", "player", "サッカー 攻守の切り替え 見どころ"),
    ("ゴールキーパーの仕事を見る", "player", "ゴールキーパー 見どころ 観戦"),
    ("JFLというリーグの位置づけと、地域クラブを応援する意味", "local", "JFL どんなリーグ 地域クラブ 応援"),
    ("総合型地域スポーツクラブとしてのY.S.C.C.と、本牧・横浜とのつながり", "local", "Y.S.C.C. 総合型地域スポーツクラブ 横浜 本牧"),
    ("横浜の街とスポーツ観戦のある週末の組み立て方", "town", "横浜 週末 サッカー観戦"),
    ("観戦後に次の試合を探す習慣", "first", "JFL 試合日程 調べ方"),
    ("選手の名前を覚えていく楽しみ", "first", "サッカー観戦 選手 覚え方"),
    ("スタジアムでの撮影とまわりへの配慮", "family", "サッカー観戦 写真 マナー"),
    ("ホームとアウェーの違いと、それぞれの楽しみ方", "player", "サッカー ホーム アウェー 違い"),
    ("天然芝のYS-BASEで、観るだけでなく自分でもボールを蹴る楽しみ", "family", "YS-BASE 瀬谷 天然芝 サッカー"),
)


def theme_for(date: str) -> tuple[str, str, str]:
    """(題材, 読者像, 検索キーワード) を返す。"""
    from datetime import datetime
    ordinal = datetime.strptime(date, "%Y-%m-%d").date().toordinal()
    theme, reader, keyword = THEMES[ordinal % len(THEMES)]
    return theme, READERS[reader], keyword


def build_prompt(date: str, recent_titles: list[str], retry_reasons: list[str] | None = None) -> str:
    recent = "\n".join("- " + t for t in recent_titles[:20]) or "- （まだありません）"
    theme, reader, keyword = theme_for(date)
    return f"""{date}（日本時間）に公開する記事を1本書いてください。

今日の題材: {theme}
想定する読者: {reader}
検索キーワード: {keyword}
この読者が「{keyword}」で検索したときに知りたいことに、記事の前半で答えてください。
読み終えたときに次の行動（試合日程を見る、チケットサイトを確かめる、会場への行き方を調べる等）が
具体的に分かる記事にしてください。題材から外れた無難な内容にしないでください。

直近に公開した記事のタイトル（内容と切り口が重ならないようにしてください）:
{recent}

出力はスキーマどおりのJSONのみ。タイトルに日付は入れないでください。""" + (
        "\n\n前回の原稿は次の理由で使えませんでした。直して書き直してください:\n"
        + "\n".join("- " + r for r in retry_reasons) if retry_reasons else "")


# 1回目が検査で落ちたら、理由を添えてもう1回だけ書かせる。gpt-4.1-mini の頃は文字数の
# 指示より短く書くことが多く（2026-12-13 の試行で 1,300字前後）、理由を返すと直った。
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
            article.pop("reader_questions", None)   # 章を組むための下書き。保存しない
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
            max_completion_tokens=MAX_TOKENS,
            reasoning_effort=REASONING,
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
            # 推論のトークンもこの上限に含まれる。400 では推論だけで尽きることがあるので余裕を取る。
            max_completion_tokens=2000,
            reasoning_effort="low",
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
