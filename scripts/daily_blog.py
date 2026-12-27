#!/usr/bin/env python3
"""HAMA: build the article pages, the blog index and the shared page parts.

公開中の記事は data/posts.json に入っているものだけ。build() がそこから
記事ページ・ブログ一覧・トップページの記事欄・ヘッダーとフッター・sitemap・robots を作り直す。
見た目の規範は docs/design.md、スタイルは site.css。

No unverified news, scores, attendance, availability or match results.
Standard library only.
"""
from __future__ import annotations
import html
import hashlib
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
# 公開URL。移すときは SITE_BASE_URL だけ変える（canonical・og:image・
# sitemap・記事ページのURLがすべてここから作られる）。末尾のスラッシュは必須。
BASE = os.environ.get("SITE_BASE_URL", "https://yscc.joeai.co.jp/")
if not BASE.endswith("/"):
    BASE += "/"
OFFICIAL = "https://www.yscc1986.net/"
TICKET = "https://ticket.yscc1986.net/"
JFL = "https://www.jfl.or.jp/jfl-pc/view/s.php?a=2591&f=2026A001_spc.html"
YSBASE = "https://ys-base.yscc1986.net/"
# 書体（docs/design.md「文字」）: 和文 Noto Sans JP、欧文の小さなラベル Archivo、ロゴだけ Bowlby One。
FONTS = ("https://fonts.googleapis.com/css2?family=Archivo:wght@400;500"
         "&family=Bowlby+One&family=Noto+Sans+JP:wght@400;500;700&display=swap")
# ロゴ「HAMA」（docs/design.md「ロゴ」）。白い面・墨の輪郭・右下への立体は CSS の .logo が描く。
# 読み上げは visually-hidden の「HAMA」だけ（立体の影の文字を読ませない）。
# このサイトで日々更新するのはブログだけ。試合日程は載せない（利用者の判断。docs/design.md「経緯」）。
SITE_NAME = "HAMA"
def logo(root: str) -> str:
    """ロゴ。利用者が用意した画像（ボールのキーホルダーが付いた立体の「HAMA探偵団」。2026-12-27）。
    背景は透明にしてあるので、白のヘッダーにも灰のフッターにも置ける。大きさは置き場所の font-size で決まる（site.css .logo）。
    nginx は画像も7日間キャッシュさせるので、URL に中身のハッシュを付ける（付けないと差し替えても古いロゴが出続ける）。"""
    return (f'<img class="logo" src="{asset(root, "assets/images/hama-logo.png")}" alt="{SITE_NAME}" '
            'width="1075" height="240" decoding="async">')
# 写真の無い記事の表紙。HAMA を表と裏に9枚ずつ重ねて厚みを作り、まるごと左へ回す（site.css「.logo-3d」）。
# 裏は180度返した同じ重ねなので、裏から見ても鏡文字にならない。枚数を減らすと斜めで隙間が見える。
# 飾りなので読み上げない。
LOGO_3D_LAYERS = 9
_LOGO_3D_SIDE = "".join(f'<span style="--i:{i}">HAMA</span>' for i in range(LOGO_3D_LAYERS))
LOGO_3D = ('<div class="logo-3d" aria-hidden="true"><div class="logo-3d-body">'
           f'<div class="logo-3d-side">{_LOGO_3D_SIDE}</div>'
           f'<div class="logo-3d-side back">{_LOGO_3D_SIDE}</div>'
           '</div></div>')
CATEGORIES = ("観戦ガイド", "試合情報", "横浜の街", "クラブを知る")
# 記事IDに使えない名前。blog/index.html はブログ一覧なので、記事が上書きしてはいけない。
RESERVED_IDS = {"index"}

CLOSING = ("次の週末に行ける試合がないか、JFL公式日程とY.S.C.C.公式チケットサイトをチェックしてみましょう。"
           "開催情報や販売条件は公式の最新情報が優先です。")
DISCLAIMER = ("HAMAはY.S.C.C.横浜を応援する独立したファンメディアで、クラブ・JFLの公式サイトではありません。"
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
            '<path d="M5 3h8v8M13 3 3 13" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>')
# ボタンと「記事を読む」の右の矢印。
ARROW = ('<svg class="arrow" viewBox="0 0 16 10" aria-hidden="true" focusable="false">'
         '<path d="M0 5h14.5M10.5 1l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>')


def asset(root: str, name: str) -> str:
    """site.css・app.js・ロゴ画像の URL。中身のハッシュを ?v= に付ける。

    nginx は .css/.js と画像を7日間キャッシュさせる。URL が同じままだと、HTML だけ新しく CSS が古い組み合わせになり、
    新しい部品が素の文字で出る（2026-12-14 に回る看板の表紙が「HAMAHAMA…」と並んだ）。中身が変われば URL が変わる。"""
    digest = hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:10]
    return f"{root}{name}?v={digest}"


def ext_link(url: str, label: str, cls: str = "") -> str:
    klass = f' class="{cls}"' if cls else ""
    return (f'<a{klass} href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(label)}{EXT_ICON}'
            '<span class="visually-hidden">（新しいタブで開きます）</span></a>')


def nav_items(root: str, posts: list[dict] | None = None) -> list[tuple[str, str, str]]:
    """(表示名, リンク先, 現在地の印)。カテゴリーはブログ一覧を絞り込んで開く（app.js が ?cat= を読む）。

    公開中の記事が1本も無いカテゴリーは出さない（開いても空の一覧になる。利用者の指定 2026-12-14）。
    posts が None のとき（管理画面の下書きプレビュー）だけ全カテゴリーを出す。"""
    blog = root + "blog/"
    top = "./" if root == "./" else root
    present = None if posts is None else {p.get("category") for p in posts}
    cats = [c for c in CATEGORIES if present is None or c in present]
    return [("すべての記事", blog, "blog")] + [
        (c, f"{blog}?cat={quote(c)}", c) for c in cats
    ] + [("はじめての方へ", top + "#guide", "guide")]


def header(root: str, current: str = "", posts: list[dict] | None = None) -> str:
    """root は公開サイトの最上位への相対パス（トップは "./"、記事は "../"）。
    1段目の中央にロゴ、右に公式チケット。2段目の中央にメニュー（Cult Kits。docs/design.md「部品」）。"""
    current_attr = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{current_attr if key == current else ""}>{label}</a>'
        for label, href, key in nav_items(root, posts)
    )
    mobile = "".join(f'<a href="{href}">{label}{ARROW}</a>' for label, href, _ in nav_items(root, posts))
    return (
        '<a class="skip-link" href="#main">本文へ移動</a>'
        '<header class="site-header"><div class="bar header-top">'
        '<button class="menu-button" id="menu-button" type="button" aria-controls="mobile-nav" '
        'aria-expanded="false" aria-label="メニューを開く"><span></span><span></span></button>'
        f'<a class="brand" href="{root}">{logo(root)}</a>'
        f'<div class="header-end">{ext_link(TICKET, "公式チケット", "ticket")}</div>'
        '</div>'
        f'<nav class="global-nav bar" aria-label="メインメニュー">{links}</nav>'
        f'<nav class="mobile-nav" id="mobile-nav" aria-label="メニュー" hidden>{mobile}'
        f'{ext_link(TICKET, "公式チケット")}</nav>'
        '</header>'
    )


def footer(root: str, posts: list[dict] | None = None) -> str:
    nav = "".join(f'<a href="{href}">{label}</a>' for label, href, _ in nav_items(root, posts))
    official = ext_link(TICKET, "公式チケット") + ext_link(OFFICIAL, "クラブ公式サイト") + ext_link(JFL, "JFL公式サイト")
    return (
        '<footer class="site-footer">'
        '<div class="bar footer-grid">'
        f'<div class="footer-about"><a class="footer-logo" href="{root}">{logo(root)}</a>'
        '<p class="footer-lede">JFL・Y.S.C.C.横浜のサッカーを応援する独立メディア。</p>'
        f'<p class="footer-note">※ {SITE_NAME}はY.S.C.C.横浜・JFLの公式サイトではありません。'
        '試合・料金・募集条件は必ず公式でご確認ください。</p></div>'
        f'<nav class="footer-nav" aria-label="記事"><p class="latin">Stories</p>{nav}</nav>'
        f'<nav class="footer-nav" aria-label="公式情報"><p class="latin">Official</p>{official}</nav>'
        '</div>'
        f'<div class="bar"><div class="footer-base latin"><p>© 2026 {SITE_NAME}</p><a href="#">Back to top ↑</a></div></div>'
        '</footer>'
    )


def head(title: str, description: str, canonical: str, root: str, extra: str = "") -> str:
    return (
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="theme-color" content="#FFFFFF">'
        f'<title>{escape(title)}</title><meta name="description" content="{escape(description)}">'
        f'<link rel="canonical" href="{escape(canonical)}">'
        f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">'
        f'<meta property="og:url" content="{escape(canonical)}">{extra}'
        # ファビコンは利用者が用意した画像（ボールのキーホルダー付きの H。2026-12-14）。iPhone のホーム画面用は白地
        f'<link rel="icon" href="{root}assets/images/favicon-32.png" sizes="32x32" type="image/png">'
        f'<link rel="icon" href="{root}assets/images/favicon-192.png" sizes="192x192" type="image/png">'
        f'<link rel="apple-touch-icon" href="{root}assets/images/apple-touch-icon.png">'
        '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        f'<link rel="stylesheet" href="{FONTS}"><link rel="stylesheet" href="{asset(root, "site.css")}">'
    )


TITLE_PREFIX = re.compile(r"^\d{4}年\d{2}月\d{2}日のYSCC観戦ノート｜")


def display_title(post: dict) -> str:
    """画面に出すタイトル。旧記事の日付の前置きは、日付の表示と重複するので外す。"""
    return TITLE_PREFIX.sub("", str(post.get("title", ""))) or str(post.get("title", ""))


def display_date(date: str) -> str:
    return str(date).replace("-", ".")


def article_url(post: dict) -> str:
    return "blog/" + post["id"] + ".html"


def text_parts(post: dict) -> list[str]:
    """記事の本文を平らにした一覧（読了目安に使う）。"""
    return [p for p in block_texts(post.get("blocks") or []) if p]


def reading_minutes(post: dict) -> int:
    return max(1, round(sum(len(p) for p in text_parts(post)) / 500))


def has_photo(post: dict) -> bool:
    return str((post.get("hero") or {}).get("src", "")).startswith("assets/")


def media(post: dict, root: str, eager: bool = False, cls: str = "media") -> str:
    """記事の写真。写真が無い記事は何も出さない（空の代替画像や関係の無い写真で埋めない。docs/design.md）。"""
    if not has_photo(post):
        return ""
    hero = post["hero"]
    loading = "eager" if eager else "lazy"
    return (f'<div class="{cls}"><img src="{root}{escape(hero["src"])}" alt="{escape(hero.get("alt", ""))}" '
            f'width="1600" height="900" loading="{loading}" decoding="async"></div>')


def numbers(posts: list[dict]) -> dict[str, int]:
    """記事の通し番号（古い順に 1 から）。一覧と記事に「No.」として出す。"""
    ordered = sorted(posts, key=lambda x: (x["date"], x["id"]))
    return {p["id"]: i for i, p in enumerate(ordered, start=1)}


def meta(post: dict, no: int | None = None, category: bool = True) -> str:
    """等幅のメタの並び（No.020 — カテゴリー — 2026.11.28）。区切りの「—」は CSS が足す。"""
    number = f'<span class="no">No.{no:03d}</span>' if no else ""
    cat = f'<span class="cat">{escape(post.get("category", ""))}</span>' if category else ""
    return (f'{number}{cat}'
            f'<time datetime="{escape(post["date"])}">{escape(display_date(post["date"]))}</time>')


def story_card(post: dict, root: str, no: int | None, heading: str = "h3") -> str:
    """記事の1枠（Venice Beach FC の一覧）。上に正方形の表紙、下にタイトル（最大2行）と日付だけ。

    写真がある記事は写真が表紙（.story.has-media）。写真の無い記事は白い枠の中央で HAMA のロゴが
    立体のまま左へ回り続ける（.tile.placeholder。利用者の指定 2026-12-14）。ロゴ以外の文字は置かない。"""
    href = f'{root}{escape(article_url(post))}'
    title = escape(display_title(post))
    date = f'<p class="meta"><time datetime="{escape(post["date"])}">{display_date(post["date"])}</time></p>'
    if has_photo(post):
        cover, cls = media(post, root, cls="tile media"), "story has-media"
    else:
        cover, cls = f'<div class="tile placeholder">{LOGO_3D}</div>', "story"
    return f'<a class="{cls}" href="{href}">{cover}<{heading}>{title}</{heading}>{date}</a>'


def journal_block(posts: list[dict]) -> str:
    """トップページの記事欄。ヘッダーのすぐ下から、新しい順に12本を4段の格子で（Cult Kits）。"""
    if not posts:
        return '<p class="bar empty">公開中の記事はまだありません。</p>'
    nos = numbers(posts)
    cards = "".join(f'<li>{story_card(p, "./", nos[p["id"]])}</li>' for p in posts[:12])
    return ('<section class="latest" aria-labelledby="latest-title">'
            '<div class="bar section-bar"><h2 id="latest-title">新着記事</h2>'
            f'<a class="more-link" href="blog/">すべての記事（{len(posts)}本）</a></div>'
            f'<div class="bar"><ul class="story-grid">{cards}</ul></div></section>')


# --- article page -------------------------------------------------------------

# 記事の本文は「ブロック」の並び（2026-12-14 にブロック型エディタへ移行。docs/admin.md「本文のブロック」）。
# 旧形式（lead / points / sections、さらに古い body）は移行で消した。並べて持たない
# （両方あると、どちらが公開されるのか分からなくなる）。
#   {"type": "paragraph", "text": "..."}            段落
#   {"type": "heading",   "text": "..."}            章の見出し（h2。目次用に s1, s2… の id）
#   {"type": "list",      "items": ["...", ...]}    箇条書き（持ち物・手順）
#   {"type": "points",    "items": ["...", ...]}    「この記事でわかること」
#   {"type": "image", "src": "assets/photos/...jpg", "alt": "...", "caption": "...", "w": 1600, "h": 1067}
BLOCK_TYPES = ("paragraph", "heading", "list", "points", "image")


def blocks_from(lead: str, points: list[str], sections: list[dict]) -> list[dict]:
    """AI の出力（導入・わかること・章）をブロックの並びにする。"""
    blocks: list[dict] = [{"type": "paragraph", "text": p.strip()} for p in str(lead).split("\n") if p.strip()]
    points = [str(p).strip() for p in points if str(p).strip()]
    if points:
        blocks.append({"type": "points", "items": points})
    for section in sections:
        heading = str(section.get("heading", "")).strip()
        if heading:
            blocks.append({"type": "heading", "text": heading})
        blocks += [{"type": "paragraph", "text": str(p).strip()} for p in section.get("body", []) if str(p).strip()]
        items = [str(i).strip() for i in section.get("items", []) if str(i).strip()]
        if items:
            blocks.append({"type": "list", "items": items})
    return blocks


def block_texts(blocks: list[dict]) -> list[str]:
    """ブロックの文字をすべて並べる（読了目安・禁止表現の検査）。画像は説明文と注記も含める。"""
    parts: list[str] = []
    for block in blocks:
        if block.get("type") in ("paragraph", "heading"):
            parts.append(str(block.get("text", "")))
        elif block.get("type") in ("list", "points"):
            parts += [str(i) for i in block.get("items", [])]
        elif block.get("type") == "image":
            parts += [str(block.get("alt", "")), str(block.get("caption", ""))]
    return [p for p in parts if p.strip()]


def image_block(block: dict, root: str = "../") -> str:
    src = str(block.get("src", ""))
    if not src.startswith("assets/"):
        return ""
    w, h = int(block.get("w") or 1600), int(block.get("h") or 1067)
    caption = f'<figcaption>{escape(block["caption"])}</figcaption>' if str(block.get("caption", "")).strip() else ""
    return (f'<figure class="article-figure"><img src="{root}{escape(src)}" alt="{escape(block.get("alt", ""))}" '
            f'width="{w}" height="{h}" loading="lazy" decoding="async">{caption}</figure>')


def article_body(post: dict) -> str:
    """本文HTML。装飾を足さず、ブロックを順に置くだけ（MUNDIAL・Cult Kits の記事ページ。docs/design.md「記事」）。"""
    out = []
    number = 0
    for block in post.get("blocks") or []:
        kind = block.get("type")
        if kind == "paragraph" and str(block.get("text", "")).strip():
            out.append("<p>" + escape(block["text"]) + "</p>")
        elif kind == "heading" and str(block.get("text", "")).strip():
            number += 1
            out.append(f'<h2 id="s{number}">{escape(block["text"])}</h2>')
        elif kind in ("list", "points"):
            items = "".join("<li>" + escape(i) + "</li>" for i in block.get("items", []) if str(i).strip())
            if not items:
                continue
            if kind == "points":
                out.append('<aside class="points" aria-label="この記事でわかること"><p>この記事でわかること</p>'
                           f'<ul>{items}</ul></aside>')
            else:
                out.append(f'<ul class="checklist">{items}</ul>')
        elif kind == "image":
            out.append(image_block(block))
    return "".join(out)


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
    # 締めの一文（CLOSING）はここで全記事に付ける。本文のブロックには入れない。
    closing = f"<p>{escape(CLOSING)}</p>"
    return (f'<aside class="sources"><h2>公式情報で確認する</h2><ul>{"".join(links)}</ul>'
            f'{closing}<p class="note">※ {escape(DISCLAIMER)}</p></aside>')


def read_more(post: dict, posts: list[dict], count: int = 8) -> list[dict]:
    """右の「あわせて読む」。この記事を除いた新しい順（MUNDIAL の READ MORE）。"""
    ordered = sorted(posts, key=lambda x: (x["date"], x["id"]), reverse=True)
    return [p for p in ordered if p["id"] != post["id"]][:count]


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
        hero_html = (f'<figure class="article-hero"><img src="../{escape(hero_src)}" alt="{escape(hero.get("alt", ""))}" '
                     f'width="1600" height="900" loading="eager" decoding="async">{caption}</figure>')
        extra += f'<meta property="og:image" content="{escape(BASE + hero_src)}">'
    audience = f'<p class="article-audience">こんな方へ — {escape(post["audience"])}</p>' if post.get("audience") else ""
    side = ""
    if posts:
        items = "".join(f'<li><a href="../{escape(article_url(p))}">{escape(display_title(p))}</a></li>'
                        for p in read_more(post, posts))
        if items:
            side = (f'<aside class="read-more" aria-labelledby="read-more-title"><h2 id="read-more-title">あわせて読む</h2>'
                    f'<ul>{items}</ul><a class="link" href="./">すべての記事</a></aside>')
    ld = json.dumps({"@context": "https://schema.org", "@type": "BlogPosting", "headline": title,
                     "datePublished": post["date"], "description": summary, "mainEntityOfPage": url,
                     "inLanguage": "ja", "publisher": {"@type": "Organization", "name": SITE_NAME}},
                    ensure_ascii=False).replace("</", "<\\/")
    no = numbers(posts).get(post["id"]) if posts else None
    return f'''<!doctype html>
<html lang="ja"><head>{head(title + " | " + SITE_NAME, summary, url, "../", extra)}
<script type="application/ld+json">{ld}</script>
</head><body>{header("../", "blog", posts)}
<main id="main" class="article-wrap">{hero_html}
<div class="article-layout{"" if side else " solo"}"><article>
<h1>{escape(title)}</h1>
<p class="meta article-meta">{meta(post, no)}<span>読了 約{reading_minutes(post)}分</span></p>
<div class="prose"><p class="article-lead">{escape(summary)}</p>{audience}{article_body(post)}{sources_box(post)}</div>
</article>{side}</div></main>
{footer("../", posts)}
<script defer src="{asset("../", "app.js")}"></script>
</body></html>
'''


# --- blog index ---------------------------------------------------------------

def blog_index(posts: list[dict]) -> str:
    url = BASE + "blog/"
    description = "観戦のヒント、試合、アクセス、横浜とクラブのこと。Y.S.C.C.横浜をもっと楽しむためのオリジナル記事。"
    nos = numbers(posts)
    items = "".join(f'<li data-cat="{escape(p.get("category", ""))}">{story_card(p, "../", nos[p["id"]], "h2")}</li>'
                    for p in posts) or '<li><p class="empty">公開中の記事はまだありません。</p></li>'
    return f'''<!doctype html>
<html lang="ja"><head>{head("すべての記事 | " + SITE_NAME, description, url, "../", '<meta property="og:type" content="website">')}
</head><body>{header("../", "blog", posts)}
<main id="main">
<h1 class="visually-hidden">すべての記事</h1>
<section class="listing" aria-label="記事の一覧"><div class="bar">
<ul class="story-grid" id="post-grid">{items}</ul>
</div></section>
</main>
{footer("../", posts)}
<script defer src="{asset("../", "app.js")}"></script>
</body></html>
'''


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
    # index.html の <head> は手書きなので、CSS・JS の版はここで書き換える（asset() と同じ理由）
    text = re.sub(r'href="\./site\.css(\?v=\w+)?"', lambda m: f'href="{asset("./", "site.css")}"', text)
    text = re.sub(r'src="\./app\.js(\?v=\w+)?"', lambda m: f'src="{asset("./", "app.js")}"', text)
    text = fill(text, "header", header("./", posts=posts))
    text = fill(text, "footer", footer("./", posts))
    text = fill(text, "journal", journal_block(posts))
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
        "blocks": [{"type": "paragraph", "text": t} for t in (summary, tip)],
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
    print(SITE_NAME + ": " + str(len(posts)) + " articles built; latest " + (posts[0]["date"] if posts else "-"))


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
