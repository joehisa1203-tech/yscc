#!/usr/bin/env python3
"""BLUE COURT: build the article pages, the blog index and the shared page parts.

公開中の記事は data/posts.json に入っているものだけ。build() がそこから
記事ページ・ブログ一覧・トップページの記事欄・ヘッダーとフッター・sitemap・robots を作り直す。
見た目の規範は docs/design.md、スタイルは site.css。

No unverified news, scores, attendance, availability or match results.
Standard library only.
"""
from __future__ import annotations
import html
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT
POSTS = SITE / "data" / "posts.json"
ARTICLES = SITE / "blog"
MATCHES = SITE / "data" / "matches.json"
# 公開URL。移すときは SITE_BASE_URL だけ変える（canonical・og:image・
# sitemap・記事ページのURLがすべてここから作られる）。末尾のスラッシュは必須。
BASE = os.environ.get("SITE_BASE_URL", "https://yscc.joeai.co.jp/")
if not BASE.endswith("/"):
    BASE += "/"
OFFICIAL = "https://www.yscc1986.net/"
TICKET = "https://ticket.yscc1986.net/"
JFL = "https://www.jfl.or.jp/jfl-pc/view/s.php?a=2591&f=2026A001_spc.html"
YSBASE = "https://ys-base.yscc1986.net/"
FONTS = ("https://fonts.googleapis.com/css2?family=Barlow+Condensed:ital,wght@1,900"
         "&family=Big+Shoulders+Display:wght@800;900"
         "&family=Zen+Kaku+Gothic+New:wght@500;700;900&display=swap")
# ロゴ。O をボール（assets/images/ball.svg。scripts/glyphs.py が書く）に替える。書体はロゴだけ
# Barlow Condensed の斜体（docs/design.md「ロゴ」）。読み上げは visually-hidden の「BLUE COURT」。
BALL = '<span class="ball" aria-hidden="true"></span>'
WORDMARK = f'<span class="visually-hidden">BLUE COURT</span><span class="wordmark" aria-hidden="true">BLUE C{BALL}URT</span>'
CATEGORIES = ("観戦ガイド", "試合情報", "横浜の街", "クラブを知る")
# 記事IDに使えない名前。blog/index.html はブログ一覧なので、記事が上書きしてはいけない。
RESERVED_IDS = {"index"}

CLOSING = ("次の週末に行ける試合がないか、JFL公式日程とY.S.C.C.公式チケットサイトをチェックしてみましょう。"
           "開催情報や販売条件は公式の最新情報が優先です。")
DISCLAIMER = ("BLUE COURTはY.S.C.C.横浜を応援する独立したファンメディアで、クラブ・JFLの公式サイトではありません。"
              "試合日程・料金・募集内容は公式サイトで最新情報をご確認ください。")

# Rotating reader-first editorial calendar. Never invent scores, lineup, prices or breaking news.
# AIが書けなかった日の予備（短い）。管理画面は「予備の記事」と表示し、書き直しを促す。
TIPS = [
    ("観戦ガイド", "最初に会場名をチェックしよう", "横浜開催でもスタジアムは一つではありません。", "Y.S.C.C.横浜のホームゲームには保土ケ谷公園サッカー場やニッパツ三ツ沢球技場の開催があります。日程表の対戦相手だけではなく、会場名と所在地まで確認して、移動先を間違えないようにしましょう。"),
    ("観戦ガイド", "キックオフより少し前に到着する理由", "スタジアムでの時間を楽しむ準備も観戦の一部。", "初めての場所では、駅からの移動や入場の列に予想以上の時間がかかることがあります。開場時間は試合ごとに公式発表を確認し、座席を探す時間や飲み物を準備する時間も含めて予定を立てましょう。"),
    ("観戦ガイド", "スマホのQRチケットを準備する", "入場直前に慌てないための小さな習慣。", "Y.S.C.C.公式チケットサイトで購入した電子チケットはQRコードを画面に出して入場する方式です。スクリーンショットでの入場は利用規約上できないため、通信環境とバッテリーを確認し、公式案内どおりに表示しましょう。"),
    ("観戦ガイド", "親子で初めてのサッカー観戦", "子どもと行くならチケット条件の確認から。", "小中高生の料金区分や未就学児の扱いは試合の公式販売ページで確認しましょう。天気や気温に合わせた服装、飲み物、移動経路を準備しておけば、試合前の時間も家族で楽しみやすくなります。"),
    ("観戦ガイド", "ホームとアウェーを見分けよう", "試合日が同じでも観戦できる場所は異なります。", "HOMEはY.S.C.C.横浜が主催する試合、AWAYは相手クラブのホームで行う試合です。旅先でのアウェー観戦も楽しいですが、初めてなら横浜開催のホームゲームからチェックするのがおすすめです。"),
    ("観戦ガイド", "ゴール前の攻防を見てみよう", "サッカーの見どころは得点の瞬間だけではありません。", "シュートに至る直前の動き、味方へのパス、相手のブロック、ゴールキーパーの判断。ほんの数秒に多くのプレーが詰まっています。初観戦ではボールのある場所だけ追っても十分楽しめます。"),
    ("観戦ガイド", "ボールのない場所にも注目", "ピッチ全体を見るとチャンスが生まれる理由が見える。", "サッカーは11人制。ボールを持つ選手以外も、走り込んでパスの道をつくったり、守備の位置を調整したりしています。少し余裕が出てきたら、ボールから離れた選手の動きを追ってみましょう。"),
    ("観戦ガイド", "守備が攻撃に変わる瞬間", "ボールを奪った直後は一気に動きます。", "守備で粘り強くボールを奪ってから、前方の味方へパスを送る数秒間は見どころのひとつです。スタジアムではピッチ全体が見えるので、ボールを奪う前の選手の立ち位置にも目を向けてみてください。"),
    ("観戦ガイド", "初観戦の服装と持ち物", "屋外スタジアムだからこそ準備しておきたいこと。", "天気予報、体感温度、座席の位置を考えて服装を選びましょう。スマートフォン、チケット、モバイルバッテリー、飲み物などを出発前にチェック。持ち込みや応援ルールは必ず開催試合の公式案内を優先してください。"),
    ("観戦ガイド", "一人観戦にもチャレンジしてみる", "サッカーは一人でも自分のペースで楽しめます。", "気になった試合を決め、行き方とチケットを確認してスタジアムへ。周囲に合わせて無理に大きな声を出す必要はありません。プレーに集中して拍手を送るだけでも、地元クラブの応援の一歩になります。"),
    ("観戦ガイド", "友人を誘うための３つの情報", "サッカーに詳しくない友人も誘いやすく。", "試合の日付と開始時刻、会場までの行き方、チケットの購入先。この３つをメッセージに書くだけで、誘われた相手も予定を判断しやすくなります。集合場所は駅なのか会場入口なのかを決めておくと安心です。"),
    ("観戦ガイド", "週末の予定にサッカーを入れる", "遠くの旅行でなくても非日常は近所にあります。", "横浜市内で開催されるホームゲームなら、午前中に街で過ごしてからスタジアムへ向かう計画も立てられます。キックオフ時刻と最寄りの交通機関を先に確認して、無理のない一日にしましょう。"),
    ("横浜の街", "保土ケ谷のサッカー場を知ろう", "11月にホームゲームがある保土ケ谷公園。", "県立保土ケ谷公園サッカー場は横浜市保土ケ谷区花見台にあります。スタジアムは屋外の天然芝。バス停から公園内を移動する時間も考え、アクセス方法は保土ケ谷公園公式の最新情報を確認しておきましょう。"),
    ("横浜の街", "三ツ沢でサッカーを観る一日", "横浜駅から行きやすいニッパツ三ツ沢球技場。", "ニッパツ三ツ沢球技場は横浜市神奈川区三ツ沢西町にある球技場です。横浜駅方面からのバス、三ツ沢上町駅からの徒歩などのアクセスがあります。試合前にスタジアム名と交通ルートをチェックしておきましょう。"),
    ("観戦ガイド", "試合前に知りたいJFLのこと", "Y.S.C.C.横浜は日本フットボールリーグで戦っています。", "JFLは全国のクラブが参加する11人制サッカーのリーグです。チームごとにホームタウンと特色があり、地域を背負った対戦が続きます。試合日程や順位・結果の確認は日本フットボールリーグ公式サイトから。"),
    ("クラブを知る", "横浜のクラブを応援する楽しさ", "身近な街に、応援できるサッカーチームがある。", "Y.S.C.C.横浜は横浜に根ざすサッカークラブ。名前やエンブレムだけでなく、選手の取り組み、地域活動に少しずつ目を向けてみましょう。クラブの最新情報や活動の詳細は公式サイトで知ることができます。"),
    ("クラブを知る", "1986年から続くY.S.C.C.の歩み", "クラブの歴史を知ると応援が少し深まります。", "Y.S.C.C.は1986年に始まった横浜のスポーツクラブです。サッカーのトップチームはJFLで戦いながら、横浜のスポーツ文化とつながっています。過去の歩みや現在の選手たちについて、クラブ公式の紹介を読んでみませんか。"),
    ("クラブを知る", "YS-BASEというもう一つの入口", "自分でボールを蹴る楽しさにも出会える。", "Y.S.C.C.が運営するYS-BASEは、横浜市瀬谷区の天然芝サッカー施設です。試合を観る楽しさと、実際にサッカーを楽しむ時間はつながっています。利用条件や空き状況はYS-BASE公式の予約ページで確かめてください。"),
    ("観戦ガイド", "注目したいサイドからの攻撃", "タッチライン沿いの動きにもチャンスがある。", "サイドの選手が前へ運び、味方にパスを通すことでゴール前にチャンスが生まれることがあります。スタジアムでピッチ全体を見渡しながら、ボールがどこからゴールに近づいていくか追ってみましょう。"),
    ("観戦ガイド", "セットプレーの楽しみ方", "コーナーキックやフリーキックにも注目。", "プレーが一度止まり、選手たちが立ち位置を工夫するセットプレー。キッカーが助走を始める前に、ゴール前で選手がどう動いているか観察してみると、違った面白さが見えてきます。"),
    ("観戦ガイド", "観戦後は次の試合を探そう", "１試合の経験が次の週末を楽しみにしてくれます。", "初めて観戦したら、次に行けそうなホームゲームを公式日程で探してみましょう。同じ相手との対戦でも、試合の展開は毎回違います。友人や家族を誘ってみるのもひとつの楽しみ方です。"),
    ("観戦ガイド", "選手名を知らなくても大丈夫", "好きなプレーから選手を覚えてみましょう。", "最初から全選手を覚えていなくても問題ありません。ゴールキーパーのセーブ、パスの出し手、守備で粘る選手など、心に残ったプレーから気になる選手を見つけ、公式の選手紹介で名前を確認してみてください。"),
    ("観戦ガイド", "写真を撮る前に確認したいこと", "思い出を残すときも周りへの配慮を。", "観戦中の撮影は、主催者が発表する撮影ルールに従う必要があります。隣の席の人の視界を遮ったり、通路をふさいだりしないようにしましょう。選手や周りの観客のプライバシーにも配慮して楽しみたいですね。"),
    ("横浜の街", "横浜の近場でスポーツ観戦", "身近な場所で新しい週末の楽しみを探そう。", "サッカー観戦は、特別な旅行をしなくても楽しめる週末のイベントです。日程とアクセスを調べ、前後の食事や街歩きも含めて予定を立ててみてください。ホームゲームの正式な会場は日程ごとに異なるため公式情報を確認しましょう。")
]


def escape(value: object) -> str:
    return html.escape(str(value), quote=True)

def now_jst() -> str:
    override = os.environ.get("BLOG_DATE")
    if override:
        return datetime.strptime(override, "%Y-%m-%d").date().isoformat()
    return datetime.now(ZoneInfo("Asia/Tokyo")).date().isoformat()


# --- shared parts -------------------------------------------------------------
# ヘッダー・フッターはここだけで作る。index.html にも build() が同じものを差し込む
# （手で2か所に書くと片方だけ直って食い違う）。

EXT_ICON = ('<svg class="ext" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
            '<path d="M5 3h8v8M13 3 3 13" fill="none" stroke="currentColor" stroke-width="2"/></svg>')


def ext_link(url: str, label: str, cls: str = "") -> str:
    klass = f' class="{cls}"' if cls else ""
    return (f'<a{klass} href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(label)}{EXT_ICON}'
            '<span class="visually-hidden">（新しいタブで開きます）</span></a>')


def nav_items(root: str) -> list[tuple[str, str, str]]:
    top = "./" if root == "./" else root
    return [
        ("試合日程", top + "#schedule", "schedule"),
        ("はじめての観戦", top + "#first", "first"),
        ("スタジアム", top + "#venues", "venues"),
        ("ブログ", root + "blog/", "blog"),
        ("クラブ", top + "#club", "club"),
    ]


def header(root: str, current: str = "") -> str:
    """root は公開サイトの最上位への相対パス（トップは "./"、記事は "../"）。"""
    current_attr = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{current_attr if key == current else ""}>{label}</a>'
        for label, href, key in nav_items(root)
    )
    mobile = "".join(f'<a href="{href}">{label}</a>' for label, href, _ in nav_items(root))
    return (
        '<a class="skip-link" href="#main">本文へ移動</a>'
        '<header class="site-header"><div class="wrap">'
        f'<a class="brand" href="{root}"><b>{WORDMARK}</b><small>Y.S.C.C.横浜 観戦ガイド</small></a>'
        f'<nav class="global-nav" aria-label="メインメニュー">{links}</nav>'
        f'{ext_link(TICKET, "公式チケット", "btn btn-primary btn-sm header-cta")}'
        '<button class="menu-button" id="menu-button" type="button" aria-controls="mobile-nav" '
        'aria-expanded="false" aria-label="メニューを開く"><span></span><span></span></button>'
        '</div>'
        f'<nav class="mobile-nav" id="mobile-nav" aria-label="メニュー" hidden>{mobile}'
        f'{ext_link(TICKET, "公式チケット", "btn btn-primary")}</nav>'
        '</header>'
    )


def footer(root: str) -> str:
    nav = "".join(f'<a href="{href}">{label}</a>' for label, href, _ in nav_items(root))
    nav += ext_link(TICKET, "公式チケット") + ext_link(OFFICIAL, "クラブ公式サイト") + ext_link(JFL, "JFL公式 試合日程")
    return (
        '<footer class="site-footer"><div class="wrap">'
        f'<p class="footer-word wordmark" aria-hidden="true">BLUE C{BALL}URT</p>'
        '<div class="footer-cols"><p>JFL・Y.S.C.C.横浜のサッカーを応援する独立メディア。</p>'
        f'<nav class="footer-nav" aria-label="フッターメニュー">{nav}</nav></div>'
        '<div class="footer-bottom">'
        '<p>※ BLUE COURTはY.S.C.C.横浜・JFLの公式サイトではありません。クラブのロゴ・公式写真・記事は転載していません。'
        '試合・料金・募集条件は必ず公式でご確認ください。</p>'
        '<p class="num">© 2026 BLUE COURT</p>'
        '</div></div></footer>'
    )


def head(title: str, description: str, canonical: str, root: str, extra: str = "") -> str:
    return (
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="theme-color" content="#0B4EA2">'
        f'<title>{escape(title)}</title><meta name="description" content="{escape(description)}">'
        f'<link rel="canonical" href="{escape(canonical)}">'
        f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">'
        f'<meta property="og:url" content="{escape(canonical)}">{extra}'
        f'<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">'
        '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        f'<link rel="stylesheet" href="{FONTS}"><link rel="stylesheet" href="{root}site.css">'
    )


TITLE_PREFIX = re.compile(r"^\d{4}年\d{2}月\d{2}日のYSCC観戦ノート｜")


def display_title(post: dict) -> str:
    """画面に出すタイトル。旧記事の日付の前置きは、日付の表示と重複するので外す。"""
    return TITLE_PREFIX.sub("", str(post.get("title", ""))) or str(post.get("title", ""))


def display_date(date: str) -> str:
    return str(date).replace("-", ".")


def month_day(date: str) -> str:
    """"2026-12-19" -> "12<span class="dot">.</span>19"（日付を大きく見せる部品）。"""
    _, month, day = str(date).split("-")
    return f'{month}<span class="dot">.</span>{day}'


def article_url(post: dict) -> str:
    return "blog/" + post["id"] + ".html"


def text_parts(post: dict) -> list[str]:
    """記事の本文を平らにした一覧（読了目安と検査に使う）。"""
    parts: list[str] = []
    if post.get("sections"):
        parts.append(str(post.get("lead", "")))
        parts += [str(p) for p in post.get("points", [])]
        for section in post["sections"]:
            parts.append(str(section.get("heading", "")))
            parts += [str(p) for p in section.get("body", [])]
            parts += [str(i) for i in section.get("items", [])]
    else:
        parts += [str(p) for p in post.get("body", [])]
    return [p for p in parts if p]


def reading_minutes(post: dict) -> int:
    return max(1, round(sum(len(p) for p in text_parts(post)) / 500))


def has_photo(post: dict) -> bool:
    return str((post.get("hero") or {}).get("src", "")).startswith("assets/")


def media(post: dict, root: str, eager: bool = False) -> str:
    """記事の写真。写真が無い記事は何も出さない（空の代替画像や色の面で埋めない。docs/design.md）。"""
    if not has_photo(post):
        return ""
    hero = post["hero"]
    loading = "eager" if eager else "lazy"
    return (f'<div class="media"><img src="{root}{escape(hero["src"])}" alt="{escape(hero.get("alt", ""))}" '
            f'width="1600" height="900" loading="{loading}" decoding="async"></div>')


def big_date(post: dict) -> str:
    """写真の無い記事の代わりに置く、特大の日付。"""
    return f'<p class="big-date" aria-hidden="true"><span class="num">{month_day(post["date"])}</span></p>'


def meta(post: dict) -> str:
    return (f'<span class="cat">{escape(post.get("category", ""))}</span>'
            f'<time class="num" datetime="{escape(post["date"])}">{escape(display_date(post["date"]))}</time>')


def post_row(post: dict, root: str, heading: str = "h2") -> str:
    """ブログ一覧の行（日付／本文／写真があれば写真）。"""
    _, month, day = str(post["date"]).split("-")
    klass = "post-row" + (" has-media" if has_photo(post) else "")
    return (f'<a class="{klass}" href="{root}{escape(article_url(post))}">'
            f'<p class="date num">{month}.{day}<small>{escape(post["date"][:4])}</small></p>'
            f'<div><span class="cat">{escape(post.get("category", ""))}</span>'
            f'<{heading}>{escape(display_title(post))}</{heading}><p>{escape(post.get("summary", ""))}</p></div>'
            f'{media(post, root)}</a>')


def journal_block(posts: list[dict]) -> str:
    """トップページ「ブログ」欄の中身（最新1本を大きく＋3本を番号付きで）。"""
    if not posts:
        return '<p class="empty">公開中の記事はまだありません。</p>'
    first = posts[0]
    feature = (f'<a class="feature" href="./{escape(article_url(first))}">{media(first, "./") or big_date(first)}'
               f'<p class="feature-meta">{meta(first)}</p><h3>{escape(display_title(first))}</h3>'
               f'<p>{escape(first.get("summary", ""))}</p></a>')
    items = "".join(
        f'<li><a href="./{escape(article_url(p))}"><span class="n" aria-hidden="true">{i:02d}</span>'
        f'<div><p class="meta">{meta(p)}</p><h3>{escape(display_title(p))}</h3></div></a></li>'
        for i, p in enumerate(posts[1:4], start=1))
    return (f'<div class="journal">{feature}<div><ol class="numbered">{items}</ol>'
            '<p class="journal-more"><a class="btn btn-dark" href="blog/">すべての記事を見る</a></p></div></div>')


# --- article page -------------------------------------------------------------

def article_body(post: dict) -> tuple[str, str, str]:
    """(本文HTML, PC用目次, スマホ用目次)。旧形式（段落だけ）は目次なし。"""
    sections = post.get("sections") or []
    if not sections:
        body = "".join("<p>" + escape(p) + "</p>" for p in post.get("body", []))
        return body, "", ""
    out = []
    lead = str(post.get("lead", "")).strip()
    if lead:
        out.append('<div class="intro">' + "".join("<p>" + escape(p) + "</p>" for p in lead.split("\n") if p.strip()) + "</div>")
    points = [p for p in post.get("points", []) if str(p).strip()]
    if points:
        out.append('<aside class="points" aria-label="この記事でわかること"><span class="label">この記事でわかること</span><ol>'
                   + "".join("<li>" + escape(p) + "</li>" for p in points) + "</ol></aside>")
    toc = []
    number = 0
    for section in sections:
        heading = str(section.get("heading", "")).strip()
        if heading:
            number += 1
            anchor = f"s{number}"
            toc.append((anchor, number, heading))
            out.append(f'<h2 id="{anchor}"><span class="n" aria-hidden="true">{number:02d}</span><span>{escape(heading)}</span></h2>')
        out.extend("<p>" + escape(p) + "</p>" for p in section.get("body", []) if str(p).strip())
        items = [i for i in section.get("items", []) if str(i).strip()]
        if items:
            out.append('<ul class="checklist">' + "".join("<li>" + escape(i) + "</li>" for i in items) + "</ul>")
    if not toc:
        return "".join(out), "", ""
    links = "".join(f'<li><a href="#{a}"><span class="num">{n:02d}</span><span>{escape(h)}</span></a></li>' for a, n, h in toc)
    side = f'<nav class="toc" aria-label="目次"><span class="label">CONTENTS</span><ol>{links}</ol></nav>'
    mobile_links = "".join(f'<li><a href="#{a}">{n:02d}　{escape(h)}</a></li>' for a, n, h in toc)
    mobile = f'<details class="toc-mobile"><summary>目次</summary><ol>{mobile_links}</ol></details>'
    return "".join(out), side, mobile


def sources_box(post: dict) -> str:
    links = []
    for source in post.get("sources", []):
        source_url = str(source.get("url", ""))
        if source_url.startswith("https://"):
            links.append("<li>" + ext_link(source_url, source.get("label", "公式情報")) + "</li>")
    if not links:
        links = ["<li>" + ext_link(OFFICIAL, "Y.S.C.C.横浜 公式サイト") + "</li>",
                 "<li>" + ext_link(JFL, "JFL公式 試合日程") + "</li>",
                 "<li>" + ext_link(TICKET, "Y.S.C.C.公式チケット") + "</li>"]
    # 旧形式の記事は本文の最後の段落にすでに CLOSING が入っている。
    closing = f"<p>{escape(CLOSING)}</p>" if post.get("sections") else ""
    return (f'<aside class="sources"><h2>公式情報で確認する</h2><ul>{"".join(links)}</ul>'
            f'{closing}<p>※ {escape(DISCLAIMER)}</p></aside>')


def neighbours(post: dict, posts: list[dict]) -> tuple[dict | None, dict | None, list[dict]]:
    ordered = sorted(posts, key=lambda x: (x["date"], x["id"]), reverse=True)
    ids = [p["id"] for p in ordered]
    if post["id"] not in ids:
        return None, None, []
    i = ids.index(post["id"])
    newer = ordered[i - 1] if i > 0 else None
    older = ordered[i + 1] if i + 1 < len(ordered) else None
    others = [p for p in ordered if p["id"] != post["id"]]
    related = [p for p in others if p.get("category") == post.get("category")][:3]
    related += [p for p in others if p not in related][: 3 - len(related)]
    return older, newer, related


def page(post: dict, posts: list[dict] | None = None) -> str:
    title = display_title(post)
    summary = str(post.get("summary", ""))
    url = BASE + quote(article_url(post))
    hero = post.get("hero") or {}
    hero_src = str(hero.get("src", ""))
    hero_html = ""
    extra = '<meta property="og:type" content="article">'
    if hero_src.startswith("assets/"):
        caption = f'<figcaption>{escape(hero["credit"])}</figcaption>' if hero.get("credit") else ""
        hero_html = (f'<div class="wrap"><figure class="article-hero"><img src="../{escape(hero_src)}" alt="{escape(hero.get("alt", ""))}" '
                     f'width="1600" height="900" loading="eager" decoding="async">{caption}</figure></div>')
        extra += f'<meta property="og:image" content="{escape(BASE + hero_src)}">'
    body, toc, toc_mobile = article_body(post)
    audience = ""
    if post.get("audience"):
        audience = f'<p class="article-audience"><b>こんな方へ</b><span>{escape(post["audience"])}</span></p>'
    nav_html = related_html = ""
    if posts:
        older, newer, related = neighbours(post, posts)
        prev_link = (f'<a class="prev" href="../{escape(article_url(older))}"><small>PREV</small>{escape(display_title(older))}</a>'
                     if older else "")
        next_link = (f'<a class="next" href="../{escape(article_url(newer))}"><small>NEXT</small>{escape(display_title(newer))}</a>'
                     if newer else "")
        if prev_link or next_link:
            nav_html = f'<nav class="article-nav" aria-label="前後の記事">{prev_link}{next_link}</nav>'
        if related:
            cards = "".join(
                f'<li><a href="../{escape(article_url(p))}">{media(p, "../") or big_date(p)}<p class="meta">{meta(p)}</p>'
                f'<h3>{escape(display_title(p))}</h3></a></li>' for p in related)
            related_html = ('<section class="related" aria-labelledby="related-title"><div class="wrap">'
                            '<span class="eyebrow">MORE</span><h2 id="related-title">あわせて読みたい</h2>'
                            f'<ul class="related-grid">{cards}</ul></div></section>')
    ld = json.dumps({"@context": "https://schema.org", "@type": "BlogPosting", "headline": title,
                     "datePublished": post["date"], "description": summary, "mainEntityOfPage": url,
                     "inLanguage": "ja", "publisher": {"@type": "Organization", "name": "BLUE COURT"}},
                    ensure_ascii=False).replace("</", "<\\/")
    layout_class = "article-layout" + ("" if toc else " no-toc")
    head_class = "article-head" + (" has-hero" if hero_html else "")
    return f'''<!doctype html>
<html lang="ja"><head>{head(title + " | BLUE COURT", summary, url, "../", extra)}
<script type="application/ld+json">{ld}</script>
</head><body>{header("../", "blog")}
<main id="main"><article>
<header class="{head_class}"><div class="wrap">
<ol class="breadcrumb"><li><a href="../">トップ</a></li><li><a href="./">ブログ</a></li><li>{escape(post.get("category", ""))}</li></ol>
<div class="article-kicker"><span class="cat">{escape(post.get("category", ""))}</span><time datetime="{escape(post["date"])}">{escape(display_date(post["date"]))}</time><span>読了目安 約{reading_minutes(post)}分</span></div>
<h1>{escape(title)}</h1><p class="article-lead">{escape(summary)}</p>{audience}
</div></header>
{hero_html}
<div class="{layout_class}"><div class="prose">{toc_mobile}{body}{sources_box(post)}{nav_html}</div>{toc}</div>
</article>{related_html}</main>
{footer("../")}
<script defer src="../app.js"></script>
</body></html>
'''


# --- blog index ---------------------------------------------------------------

def blog_index(posts: list[dict]) -> str:
    url = BASE + "blog/"
    description = "観戦のヒント、試合、アクセス、横浜とクラブのこと。Y.S.C.C.横浜をもっと楽しむためのオリジナル記事。"
    tabs = '<button type="button" data-cat="all" aria-pressed="true">すべて</button>' + "".join(
        f'<button type="button" data-cat="{escape(c)}" aria-pressed="false">{escape(c)}</button>' for c in CATEGORIES)
    items = []
    for i, p in enumerate(posts):
        cat = escape(p.get("category", ""))
        if i == 0:
            items.append(f'<li data-cat="{cat}"><a class="post-feature" href="../{escape(article_url(p))}">'
                         f'{media(p, "../", eager=True) or big_date(p)}<div><p class="meta">{meta(p)}</p>'
                         f'<h2>{escape(display_title(p))}</h2><p>{escape(p.get("summary", ""))}</p>'
                         '<span class="more">記事を読む</span></div></a></li>')
        else:
            items.append(f'<li data-cat="{cat}">{post_row(p, "../")}</li>')
    listing = "".join(items) or '<li><p class="empty">公開中の記事はまだありません。</p></li>'
    return f'''<!doctype html>
<html lang="ja"><head>{head("ブログ | BLUE COURT", description, url, "../", '<meta property="og:type" content="website">')}
</head><body>{header("../", "blog")}
<main id="main">
<header class="page-head"><div class="wrap">
<ol class="breadcrumb"><li><a href="../">トップ</a></li><li>ブログ</li></ol>
<span class="eyebrow">JOURNAL</span><h1>ブログ</h1><p>{escape(description)}</p>
<div class="cat-tabs" role="group" aria-label="カテゴリーで絞り込む" id="cat-tabs">{tabs}</div>
</div></header>
<section class="section section-paper" style="padding-top:48px"><div class="wrap">
<p class="post-count" id="post-count" aria-live="polite">{len(posts)}件の記事</p>
<ul class="post-list" id="post-grid">{listing}</ul>
</div></section>
</main>
{footer("../")}
<script defer src="../app.js"></script>
</body></html>
'''


# --- matches（試合日程。表示は build() が書き、app.js は日付が過ぎた行を隠すだけ） --------

def load_matches(today: str) -> tuple[list[dict], str]:
    """(今日以降の試合を日付順, 確認日)。ファイルが無ければ空。"""
    if not MATCHES.exists():
        return [], ""
    data = json.loads(MATCHES.read_text(encoding="utf-8"))
    upcoming = sorted((m for m in data.get("matches", []) if str(m.get("date", "")) >= today),
                      key=lambda m: m["date"])
    return upcoming, str(data.get("lastVerified", ""))


def jp_date(date: str) -> str:
    if not date:
        return ""
    y, m, d = date.split("-")
    return f"{int(y)}年{int(m)}月{int(d)}日"


def next_block(matches: list[dict], verified: str) -> str:
    """ヒーロー。今後のホームゲームを最大3つ書き、1つ目だけ見せる。日付が過ぎたら app.js が次を見せる。"""
    homes = [m for m in matches if m.get("location") == "HOME"][:3]
    slots = []
    for i, m in enumerate(homes):
        status = ""
        if m.get("ticketStatus"):
            status = f'<p class="hero-status">チケット: {escape(m["ticketStatus"])}（{escape(jp_date(verified))}確認時点）</p>'
        slots.append(
            f'<div class="hero-slot" data-until="{escape(m["date"])}"{"" if i == 0 else " hidden"}>'
            f'<p class="kicker">NEXT HOME GAME ／ {escape(m.get("round", ""))}</p>'
            f'<p class="hero-date"><time datetime="{escape(m["date"])}">{month_day(m["date"])}</time></p>'
            f'<p class="hero-when">{escape(m.get("weekday", ""))} {escape(m.get("time", ""))}<small>キックオフ</small></p>'
            f'<p class="hero-vs"><small>VS</small>{escape(m.get("opponent", ""))}</p>'
            f'<p class="hero-venue">{escape(m.get("venue", ""))}（{escape(m.get("city", ""))}）</p>{status}'
            '<div class="hero-actions">'
            f'{ext_link(m.get("ticketUrl") or TICKET, "チケットを確認する", "btn btn-primary")}'
            '<a class="btn btn-dark" href="#first">はじめての観戦ガイド</a></div></div>')
    slots.append(
        f'<div class="hero-slot hero-fallback"{" hidden" if homes else ""}>'
        '<p class="kicker">JFL 2026–27 ／ Y.S.C.C. YOKOHAMA</p><p class="hero-big" aria-hidden="true">JFL</p>'
        '<p>掲載中の今後のホームゲームはありません。最新の日程はJFL公式でご確認ください。</p>'
        f'<div class="hero-actions">{ext_link(JFL, "JFL公式 試合日程", "btn btn-primary")}</div></div>')
    return "".join(slots)


def fixtures_block(matches: list[dict]) -> str:
    if not matches:
        return ('<p class="empty">掲載中の今後の試合はありません。'
                f'{ext_link(JFL, "JFL公式日程")}で最新情報をご確認ください。</p>')
    rows = []
    marked = False
    for m in matches:
        home = m.get("location") == "HOME"
        _, month, day = m["date"].split("-")
        mark = ""
        if home and not marked:
            mark, marked = " is-next", True
        side = f'<span class="ha {"ha-home" if home else "ha-away"}">{"HOME" if home else "AWAY"}</span>'
        if home:
            side += ext_link(m.get("ticketUrl") or TICKET, "チケット情報")
            if m.get("ticketStatus"):
                side += f'<small>チケット: {escape(m["ticketStatus"])}（確認日時点）</small>'
        rows.append(
            f'<li class="fx{mark}" data-until="{escape(m["date"])}" data-home="{"1" if home else "0"}">'
            f'<p class="fx-date">{month}.{day}<small>{escape(m.get("weekday", ""))} {escape(m.get("time", ""))}</small></p>'
            f'<p class="fx-main"><small>{escape(m.get("round", ""))}</small><b>{escape(m.get("opponent", ""))}</b></p>'
            f'<p class="fx-venue">{escape(m.get("venue", ""))}<br>{escape(m.get("city", ""))}</p>'
            f'<div class="fx-side">{side}</div></li>')
    return f'<ol class="fixtures" id="match-list">{"".join(rows)}</ol>'


def ticker_block(matches: list[dict]) -> str:
    """流れる帯。中身は今後の試合（スローガンを流さない）。2周分を並べて継ぎ目を隠す。"""
    items = "".join(
        f'<span class="ticker-item" data-until="{escape(m["date"])}">{escape(m["date"][5:].replace("-", "."))} '
        f'{escape(m.get("weekday", ""))}<i>{"HOME" if m.get("location") == "HOME" else "AWAY"}</i>'
        f'<b>vs {escape(m.get("opponent", ""))}</b></span>' for m in matches[:6])
    if not items:
        items = '<span class="ticker-item">JFL 2026–27<b>週末は、横浜でサッカーを。</b></span>'
    return f'<div class="ticker-track">{items}{items}</div>'


# --- top page parts -----------------------------------------------------------

def fill(html_text: str, name: str, content: str) -> str:
    """index.html の <!-- build:name --> 〜 <!-- /build:name --> を content で置き換える。"""
    pattern = re.compile(r"(<!-- build:" + name + r" -->).*?(<!-- /build:" + name + r" -->)", re.S)
    if not pattern.search(html_text):
        raise ValueError(f"index.html に build:{name} の目印がありません")
    return pattern.sub(lambda m: m.group(1) + content + m.group(2), html_text, count=1)


def build_index(posts: list[dict]) -> None:
    path = SITE / "index.html"
    text = path.read_text(encoding="utf-8")
    matches, verified = load_matches(now_jst())
    text = fill(text, "header", header("./"))
    text = fill(text, "footer", footer("./"))
    text = fill(text, "journal", journal_block(posts))
    text = fill(text, "next", next_block(matches, verified))
    text = fill(text, "ticker", ticker_block(matches))
    text = fill(text, "fixtures", fixtures_block(matches))
    text = fill(text, "verified", escape(jp_date(verified)))
    path.write_text(text, encoding="utf-8")


def rotation_post(date: str) -> dict:
    """The hand-written fallback article for `date` (used when the LLM declines)."""
    base = datetime.strptime(date, "%Y-%m-%d").date().toordinal()
    category, title, summary, tip = TIPS[base % len(TIPS)]
    return {
        "id": date + "-daily-football",
        "date": date,
        "category": category,
        "visual": "DAILY",
        "title": datetime.strptime(date, "%Y-%m-%d").strftime("%Y年%m月%d日") + "のYSCC観戦ノート｜" + title,
        "summary": summary,
        "body": [summary, tip, CLOSING],
        "sources": [
            {"label": "JFL公式 試合日程", "url": JFL},
            {"label": "Y.S.C.C.公式チケット", "url": TICKET}
        ],
        "autoGenerated": True
    }


def build() -> None:
    """Rebuild every article page, the blog index, the top page parts, sitemap and robots.

    Publishing nothing new: what is in posts.json is what is public. Drafts live in
    admin-data/ (automation/app/drafts.py) and only enter posts.json when published.
    """
    data = json.loads(POSTS.read_text(encoding="utf-8"))
    posts = data.get("posts", [])
    today = now_jst()
    ids = set()
    ARTICLES.mkdir(exist_ok=True)
    posts = sorted(posts, key=lambda x: (x["date"], x["id"]), reverse=True)
    for post in posts:
        name = post["id"]
        if not all(ch.isascii() and (ch.isalnum() or ch in "-_") for ch in name) or name in RESERVED_IDS:
            raise ValueError("invalid article id: " + name)
        if name in ids:
            raise ValueError("duplicate id: " + name)
        ids.add(name)
        post["url"] = article_url(post)
    for post in posts:
        (ARTICLES / (post["id"] + ".html")).write_text(page(post, posts), encoding="utf-8")
    (ARTICLES / "index.html").write_text(blog_index(posts), encoding="utf-8")
    # 非公開にした記事のページを残さない。残すと posts.json から消えても URL で読める。
    for stale in ARTICLES.glob("*.html"):
        if stale.stem not in ids and stale.stem not in RESERVED_IDS:
            stale.unlink()
    POSTS.write_text(json.dumps({"posts": posts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    build_index(posts)
    urls = [(BASE, today), (BASE + "blog/", posts[0]["date"] if posts else today)]
    urls += [(BASE + article_url(p), p["date"]) for p in posts]
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for url, changed in urls:
        xml += "<url><loc>" + escape(url) + "</loc><lastmod>" + changed + "</lastmod></url>\n"
    xml += "</urlset>\n"
    (SITE / "sitemap.xml").write_text(xml, encoding="utf-8")
    # robots.txt のSitemap行もBASEから作る。手書きのままだとドメインを移したときに
    # 古いURLを指し続ける（実際に onrender のURLが残っていた）。
    # /admin/ は管理画面。検索結果にログイン画面を出さない。
    (SITE / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nDisallow: /admin/\nSitemap: " + BASE + "sitemap.xml\n", encoding="utf-8"
    )
    print("BLUE COURT: " + str(len(posts)) + " articles built; latest " + (posts[0]["date"] if posts else "-"))


def generate() -> None:
    """Validation path for GitHub Actions: add today's rotation article if missing, rebuild.

    本番の公開はこの関数を使わない。VPSでは管理画面の「公開」ボタンだけが posts.json に
    記事を入れる（docs/admin.md）。ここで入れた記事は Actions のチェックアウト内で捨てられる。
    """
    data = json.loads(POSTS.read_text(encoding="utf-8"))
    posts = data.get("posts", [])
    today = now_jst()
    if not any(p.get("date") == today for p in posts):
        posts.insert(0, rotation_post(today))
        POSTS.write_text(json.dumps({"posts": posts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    build()


if __name__ == "__main__":
    generate()
