# HAMA（Y.S.C.C.横浜 JFL応援メディア。2026-12-14 に BLUE COURT から改名）

静的サイト + 毎日ブログの半自動公開（自動で下書き → 管理画面の公開ボタン）。公開URLは **https://yscc.joeai.co.jp/**
（このVPSのnginxが `/var/www/yscc` を配信。vhostは `yscc.joeai.co.jp`、TLSはLet's Encrypt）。
旧URL `joeai.co.jp/yscc/` は**設定ごと削除した（404）**。`hp` vhostに `/yscc` を戻さない。

**push先は `joehisa1203-tech/yscc`（remote `origin`）だけ。** 旧 `softrenzu/ycss` は remote
`softrenzu` として参照用に残し、push URLを無効化してある。公開はVPSのnginxで、
GitHubへのpushは記録用（Renderは使っていない。`docs/status.md` 参照）。

## 目次

| 文書 | 内容 |
|---|---|
| `README.md` | サイトの目的・構成・公式情報リンク |
| `docs/status.md` | **現在地・決まっている方針・残課題**（まずここを読む） |
| `docs/automation.md` | 下書きを作る側（AI執筆・Drive写真・環境変数・nginx構成） |
| `docs/admin.md` | **管理画面と公開ボタン**（流れ・ログインの守り・管理者アカウント・本番nginx） |
| `docs/design.md` | **デザインの規範**（色・文字・余白・部品・ページ構成・画像の条件と出典） |

## このリポジトリ固有の地雷

- **記事を公開するのは管理画面の公開ボタンだけ。** scheduler は下書きを作るだけで、
  `posts.json` に入れない。自動公開の経路を戻さない（利用者が2026-11-28に半自動を選んだ）。
  Actionsは検証専用。`.github/workflows/publish.yml` に `schedule:` やコミット処理を戻さない。
  publisherが2つあると、片方のpushが拒否され続ける状態に必ず行き着く（2026-11-23に実際に発生）。
  `DraftIsNotPublicTest` が「下書き作成で何も公開しない」ことを確認する。
- **`admin-data/`（下書き・管理者のパスワードハッシュ）を git にも公開ディレクトリにも入れない。**
  リポジトリは公開なので、未確認の下書きがGitHubで読めてしまう。`.gitignore` と
  `export_site()` の許可リストで止めている。
- **コードを変えたら scheduler と admin を `--force-recreate` する。** scheduler は起動時に読んだ
  モジュールのまま動くので、作り直さないと古い挙動（2026-11-28以前なら自動公開）が続く。
- **管理画面の gunicorn を2プロセス以上にしない。** ログイン失敗の回数をメモリで数えているので、
  プロセスごとに分かれて回数制限が効かなくなる。
- **Webサーバーにリポジトリのディレクトリを向けない。** `.env` が公開される。
  公開は `site/`（`publisher.export_site()` の許可リスト）だけ。
- **LLMが書いた本文は禁止表現チェックで捨てられる。人が管理画面で直した本文も同じ `BANNED` で
  公開を止める**（`writer.edit_problems`）。判定は `automation/app/writer.py` の
  `BANNED`。パターンを消すとテストが落ちる（`automation/tests/test_writer.py`）。
  執筆は OpenAI（`gpt-6.1-terra`。`max_tokens` ではなく `max_completion_tokens`）。**事業者の呼び出しを2つ並べて持たない**（どちらが
  使われているか分からなくなる）。戻すなら置き換える。
- **架空の情報を書かない。** 試合結果、観客数、チケット残席、選手コメント、募集状況は生成しない。
  記事テンプレートは `scripts/daily_blog.py` の `TIPS`（`grep -n "^TIPS" scripts/daily_blog.py`）。
- **試合日程をサイトに載せない。** 日々更新するのはブログだけで、日程は公開後に古くなる
  （利用者が2026-12-14に決めた）。トップに日程表・次の試合の告知・流れる帯を戻さない。
  `test_the_site_does_not_carry_a_fixture_list` が落ちる。日程は公式サイトへのリンクで案内する。
- **フットサル（F.LEAGUE）の内容を混ぜない。** `.github/workflows/publish.yml` の検証ステップが
  `ysccfutsal` / `fleague.jp` / `F.LEAGUE` を検出して失敗する。
- **写真は権利を確認したものだけ。** Driveフォルダに入れた写真はそのまま公開記事に載る。
  クラブ公式写真・第三者の写真を無確認で入れない。
- **秘密情報を書かない。** `.env` と `secrets/` はgit管理外。鍵の値を画面やコミットに出さない。
  `grep -r` は `.gitignore` 対象を外すので、秘密情報の点検には `command grep -r` を使う。
- **コンテナはリポジトリに直接書き込む。** `.env` の `HOST_UID` / `HOST_GID` をホストの
  `id -u` / `id -g` に合わせないと、生成ファイルがroot所有になって以降の操作が失敗する。
- **テストを公開ディレクトリに書かせない。** `export_site()` のテストは `SITE_ROOT` だけでなく
  **`SITE_EXPORT_DIR` も差し替える**。差し替え忘れると publish コンテナの `/public`
  （= `/var/www/yscc`）へ偽のファイルを書き出し、**公開中のサイトを壊す**。2026-11-23に実際に
  起き、`index.html` が13バイトの `<html></html>`、`blog/` が `a.html` 1本だけになった。
  しかも検査対象が公開先になるため**テストは緑のまま通る**。
  `automation/tests/test_writer.py` の `ExportSiteTest` は書き出し先が一時ディレクトリで
  あること自体を検査する（`assertEqual(target, export)`）。ここを外すと落ちる。
- **見た目の規範は `docs/design.md`。** CSSは公開サイトの `site.css` 1枚（管理画面は
  それに `automation/admin/static/admin.css` を重ねる）。**新しい色・角丸・影・グラデーションを
  発明しない。** `site.css` の `:root` の変数を使う。規範に無い値を足すなら先に `docs/design.md` を直す。
  **公開サイトに青の面を置かない**（利用者の判断）。管理画面も白基調で青は使わない。
  **サイト名は利用者が4案から選んだ「HAMA」、ロゴは利用者が用意した画像 `assets/images/hama-logo.png`**（2026-12-14。画像は 2026-12-27 に「HAMA探偵団」へ差し替え）。勝手に変えない。
- **CSS・JS・ロゴ画像の URL には中身のハッシュ（`?v=`）を付ける。** nginx が `.css`/`.js`/画像を7日間キャッシュさせるので、
  付けないと新しい HTML と古い CSS が組み合わさり、新しい部品が素の文字で出る（2026-12-14 に回る看板の表紙が
  「HAMAHAMA…」と並んだ）。公開サイトは `daily_blog.asset()`、管理画面はテンプレートの `asset()`。
  `<link href="/site.css">` のように直接書かない。テストが落ちる。
- **`index.html` のヘッダー・記事欄・フッターは生成物。**
  `<!-- build:header -->` 等の目印の間は `scripts/daily_blog.py` の `build()` が毎回書き換える。
  手で直すと次の公開で消える。
- **本番コンテナはメインのチェックアウト（`/home/ubuntu/BLOG/ycss`）をそのまま使う。**
  admin・scheduler は `./:/app` をマウントし、公開ボタンで `git commit` と `push HEAD:main` をする。
  そこでブランチを切り替えたり作業中のファイルを置いたりすると、**作業中のコードが公開・pushされる。**
  開発は `git worktree add ../ycss-<名前> <ブランチ>` の別ディレクトリで行う（2026-12-13 に一度
  メインで編集しかけて気づいた）。

## 確認コマンド

```bash
docker compose up -d --force-recreate scheduler admin  # .env を変えたとき（restartでは反映されない）
docker compose up -d --force-recreate scheduler admin  # コードを変えたとき（build の後）
docker compose run --rm publish                  # 今日の下書きを作る（公開はしない）
docker compose run --rm --entrypoint python publish -m unittest discover -s automation/tests -t .
docker compose up -d preview                     # http://localhost:8099/
```
