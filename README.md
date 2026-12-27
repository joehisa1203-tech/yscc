# HAMA | Y.S.C.C.横浜 JFLサッカー応援メディア

目的は、Y.S.C.C.横浜の **サッカートップチーム（JFL）** のホームゲーム観客増加と、公式のクラブ情報・スポーツ参加への導線づくりです。横浜エクセレンス向けサイトの「試合 → 観戦ガイド → チケット → 毎日ブログ」という情報設計を参考にしています。

公開サイト: https://yscc.joeai.co.jp/

GitHub: https://github.com/joehisa1203-tech/yscc （push先はここだけ。`softrenzu/ycss` へは push しない）

公式情報:

- JFL日程・結果: https://www.jfl.or.jp/jfl-pc/view/s.php?a=2591&f=2026A001_spc.html
- Y.S.C.C.横浜: https://www.yscc1986.net/
- Y.S.C.C.公式チケット: https://ticket.yscc1986.net/
- YS-BASE: https://ys-base.yscc1986.net/

## 毎日のブログ投稿（半自動）

**毎日の記事は自動で「下書き」になり、管理者が管理画面で「公開」を押したときだけ公開されます**（2026-11-28〜）。

1. VPSの `scheduler` コンテナが毎日 `PUBLISH_AT`（既定 10:10 JST）に、その日の下書きを1本作ります。
   本文はOpenAIが書き、Google Driveの共有ドライブから、記事に合うとAIが確かめた未使用の写真を1枚付けます（合うものが無ければ付けない）。
2. 管理者が https://yscc.joeai.co.jp/admin/ にログインし、内容を確認・編集・写真を差し替えます。
3. 「保存して公開する」で、サイト（このVPSのnginx）に掲載し、GitHubへpushします。
   押さなければ公開されず、日が過ぎても下書きのまま残ります。公開済みの記事は非公開にも戻せます。

管理画面の設計・ログインの守り・管理者アカウントの作り方は `docs/admin.md`、
下書きを作る側（AI執筆・Drive写真・環境変数）は `docs/automation.md`。
GitHub Actions は検証専用で、記事を作らず push もしません。

記事は、はじめて観戦する人・地元の家族・サッカー経験者などの読者像を決めて、観戦ガイド・試合情報・横浜の街・クラブを知るの4分類で書きます（導入・この記事でわかること・章立て・チェックリスト）。AIが書けなかった日は手書き24本の短い予備から選びます。架空の試合結果、観客数、チケット残席、選手のコメントや募集状況は作りません。ニュース記事の自動要約や無断転載も行いません。

写真はDriveフォルダに入れたものだけを使い、書き出し時にEXIF（GPS座標や端末情報）を取り除きます。
**フォルダに入れた写真はそのまま公開記事に載るため、権利を確認したものだけを入れてください。**

## サイト構成

- `index.html`: トップ（ヘッダーのすぐ下から新着記事12本の格子・はじめての方へ〔スタジアム・FAQ・クラブ〕）。
  ヘッダー・フッター・ブログ欄は `build()` が生成する。
- `blog/index.html`: ブログ一覧（生成物）。
- `site.css`: 公開サイトのCSS（1枚）。規範は `docs/design.md`。
- `app.js`: メニュー開閉、ブログのカテゴリー絞り込み（`?cat=`）。
- `assets/images/`: サイト共通の画像（出典とライセンスは `docs/design.md`「画像」）。
  ロゴは `hama-logo.png`（利用者が用意した「HAMA探偵団」の画像。2026-12-27）。旧ロゴのボール `ball.svg` と `scripts/glyphs.py` は
  使っていない（削除は利用者の合意待ち。`docs/status.md`）。
- `data/matches.json`: 2026年11月13日に公式情報から確認したJFL日程。**2026-12-14 からサイトでは使っていない**（日程はサイトに載せない方針。削除は利用者の合意待ち。`docs/status.md`）。
- `data/posts.json`: ブログの記事・出典・日付。
- `blog/*.html`: SEOと共有に対応した独立記事ページ。
- `scripts/daily_blog.py`: 記事ページ・sitemap・robotsの再構築（`build`）と手書き記事のローテーション（`TIPS`）。
- `scripts/migrate_blocks.py`: 記事・下書きの本文を旧形式からブロック（`blocks`）に移す一度きりの移行（`docs/admin.md`「本文のブロック」）。
- `scripts/draw_stadiums.py`: トップ「はじめての方へ」のスタジアムの線画（`assets/images/stadium-*.svg`）を描き直す。
- `automation/app/`: 下書き作成（AI執筆・Drive写真）・公開・書き出し・push・スケジューラ。
- `automation/admin/`: 管理画面（ログイン・下書きの確認と公開・非公開化）。
- `automation/tests/`: テスト。
- `docker-compose.yml`: `scheduler`（毎日下書き） / `admin`（管理画面） / `publish`（下書きを今すぐ1本） / `preview`（ローカル表示確認）。
- `data/photos.json`: 使用済みDrive写真の台帳。`assets/photos/`: 書き出した写真。
- `.github/workflows/site-smoke-test.yml`: 公開先へのHTTPアクセス検証。

## 重要な運用上の注意

クラブ公式運営を装う表現は使わず、独立ファンメディアとして制作しています。写真の無い記事の表紙は HAMA のロゴが回る立体（利用者の指定）。クラブの公式写真・動画は権利確認まで転載しません。スクールの募集枠や参加条件、広告・アクセス解析連携は未設定です。

**試合日程はサイトに載せません。** 日々更新するのはブログだけで、日程は公開後に古くなるためです。日程・チケットは公式サイト（フッターのリンク）で確認してもらいます。

クラブの広報担当から提供される写真・募集情報・イベント告知を反映するには、提供データと使用許諾の確認が必要です。アクセス解析（GA4）や観客数実績の測定は別途設計します。

## 開発時の動作確認

Docker（推奨）:

```bash
cp .env.example .env
docker compose run --rm publish   # 今日の下書きを作る（公開は管理画面から）
docker compose up -d preview
```

`http://localhost:8099/` を開きます。テストは

```bash
docker compose run --rm --entrypoint python publish -m unittest discover -s automation/tests -t .
```

Dockerを使わず記事生成だけ確認する場合は `python3 scripts/daily_blog.py`（写真機能は動きません）。
