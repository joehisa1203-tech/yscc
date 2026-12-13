# ブログ自動化アプリ（Docker）

## これは何か

`automation/` は、HAMA の毎日ブログの **下書きを作り、管理画面の公開ボタンで公開する** アプリです
（2026-11-28 に自動公開から半自動へ変更。管理画面と公開の流れは `docs/admin.md`）。

scheduler が毎日 `PUBLISH_AT` に行うのは 1〜2 まで（`drafts.create_today()`）。3〜4 は公開ボタンを
押したとき（`drafts.publish()`）だけ行う。

1. その日（JST）の記事を1本、下書きとして用意する（`admin-data/drafts.json`）
   - `OPENAI_API_KEY` があれば **OpenAIが書く**（`automation/app/writer.py`）
   - 無い・失敗した・禁止表現が出た場合は `scripts/daily_blog.py` の手書き24本から選ぶ
2. Google Drive のフォルダから **まだ使っていない写真を1枚** 取り出し、下書きに付ける（`admin-data/photos/`）
3. 公開ボタンで `posts.json` に入れ、記事ページ・`sitemap.xml` を作り直して `/var/www/yscc` へ書き出す
4. （`GIT_PUSH=1` なら）git commit → push（GitHubは記録用。公開はnginx）

**DriveもOpenAIも未設定で動きます。** その場合は写真なし・手書きローテーションの下書きになる。
認証情報が1つ欠けただけでブログが止まらないようにするための設計です。

## 参考にした実装

| 参考 | 取り入れたところ |
|---|---|
| `softrenzu/wp-ai-bot` （`bot/image_featured.py`, `docker-compose.yml`, `bot/scheduler.py`） | サービスアカウントでのDrive認証、フォルダを再帰的に辿る走査、コンテナを用途別サービスに分ける構成 |
| `softrenzu/Rooomphotoskills` （`rooomphotos/drive.py`） | 共有ドライブ対応（`supportsAllDrives`）、`nextPageToken` のページング、フォルダURLからのID抽出 |

参考元と変えた点は3つあり、それぞれ理由があります。

- **写真をランダムに選ばない。** `data/photos.json` に使用済みファイルIDを残し、未使用の古い順に候補を出します。
  ランダムだと同じ写真が数日おきに出て、毎日更新しているように見えなくなります。
- **記事に合う写真だけを付ける（2026-12-14）。** 候補を最大8枚（`drafts.PHOTO_TRIES`）、1枚ずつ執筆と同じモデルに
  記事のカテゴリー・タイトル・要約と一緒に見せ（`writer.judge_photo`）、「写真の説明（alt）」と「記事の写真として
  誤解を生まないか」を答えさせる。合うと答えた最初の1枚を付け、無ければ写真なし（一覧の表紙は HAMA の回るロゴ）。
  API キーが無い・確認に失敗したときも付けない。説明文に禁止表現が入った写真は使わない。
  理由: 古い順に機械的に付けていた頃、沖縄のアウェイ戦の写真が横浜の会場の記事に付き、説明文は全写真共通の
  別の告知画像の文（`PHOTO_ALT`、廃止）だった。`PhotoFitTest` が、合わない写真を飛ばすことを確認する。
- **写真の説明が空なら公開できない。** 管理画面で人が選んだ写真も説明文は写真を見て書く（確認できなければ空）。
- 公開待ちの下書きの写真を照らし直すには `docker compose exec admin python -c "from automation.app import drafts; print(*drafts.recheck_photos(), sep='\n')"`。
- **EXIFを必ず落とす。** カメラやスマホの写真にはGPS座標や端末情報が入っています。このリポジトリは公開です。
  `automation/tests/test_automation.py::HeroImageTest::test_drops_camera_and_gps_metadata` が番をしています。
- **スケジューラは「JSTの時刻」を狙う。** 参考元は「24時間ごと」にスリープするため、再起動すると投稿時刻がずれていきます。

## 記事の執筆（LLM）

`automation/app/writer.py` が OpenAI の chat completions を **1日1回だけ** 呼びます。

**なぜOpenAIなのか。** 当初はClaudeで実装したが、Anthropicアカウントのクレジット残高が
不足していて呼び出せなかった（400）。このVPSに残高のあるOpenAIキーがあったため、
2026-11-23に呼び出し部分だけを置き換えた。判定・フォールバック・題材ローテーションは
事業者に依存しないので、戻すときも差し替えるのは数十行だけ。**両方の呼び出しを並べて
残していない**（どちらが使われているか分からなくなるため）。

- モデルは `gpt-6.1-terra`（`.env` の `OPENAI_MODEL`。2026-12-14 に利用者の指定で `gpt-4.1-mini` から変更）。
  - 呼び出し方が違う: `max_tokens` は 400 になるので `max_completion_tokens`、`temperature` は既定値以外を
    受け付けないので渡さない。`reasoning_effort` は `LLM_REASONING`（記事は `medium`、写真の確認は `low`）。
    推論のトークンも出力の上限に含まれるので `LLM_MAX_TOKENS` は 16000。
  - 料金（2026-12-14 に OpenAI の公式の料金ページで確認）: 入力 $1.00／出力 $5.00（100万トークンあたり）。
    試行の実測は1本あたり入力約3,300・出力約2,900トークン（うち推論約600）で、約 $0.018。所要は約45秒。
    料金は変わるので、判断のたびに公式ページを見ること
  - 2026-12-14 の試行（チケットの買い方・セットプレーの見方）: 2本とも1回目で検査を通過、本文は約2,150字。
    クラブ・会場・チケットの記述は `FACTS` の範囲内、サッカーの説明（コーナーキックの定義など）も正確だった。
    同じ章の中で同じ注意（QRコードの表示など）を繰り返す癖はあった
- **記事は構造化して書かせる（2026-12-13〜）。** 「短く中身のない記事を出さない」という
  利用者の指示による。JSON Schema で固定:
  `category` / `title` / `summary` / `lead`（導入）/ `points`（この記事でわかること、3つ）/
  `sections`（章。`heading`・`body`（段落）・`items`（チェックリスト））
  - これは AI に書かせる形。下書きにするときに本文ブロック（`blocks`）へ並べ替えて保存する
    （`drafts.structured` → `daily_blog.blocks_from`。`docs/admin.md`「本文のブロック」）
  - 指示は「5章×各3段落・本文3,000〜3,800字」。検査の下限は「4〜6章・各章2〜4段落・
    各段落80〜400字・本文の合計1,800字以上」。gpt-4.1-mini は指示より短く書く
    （試行で1,300字前後）ので、指示を高めに、検査を現実的な値にしている
- **使ってよい事実を `writer.FACTS` に限定する。** サイトに載っている内容と、利用者から説明を
  受けたクラブの概要（本牧エリアを拠点とする総合型地域スポーツクラブ）だけ。2026-11-27 の記事に
  裏付けのない「設立の経緯」が書かれていたため。それでも細部（会場の坂道、問い合わせ窓口など）は
  創作されうるので、**公開前の人の確認が前提**（半自動にした理由でもある）
- **題材と読者像を日付で回す**（`writer.THEMES` 18種 × `writer.READERS` 5種）。題材を指定しないと
  「スタジアム周辺の街歩き」のような無難な内容に寄り、3回続けてほぼ同じ記事になった（実測）。
  読者像は記事ページの「こんな方へ」に出る
- **検索に強く・具体的に・作らない（2026-12-14 に指示を書き直した。利用者の依頼「SEOに強く、精度よく、
  読みやすく、虚偽を生成せず、抽象ではなく具体で、ターゲットが欲しい情報を」）。** `writer.SYSTEM` の要点:
  - 題材ごとに**検索キーワード**（`THEMES` の3番目）を渡す。モデルはまず検索した人の疑問を3〜5個
    `reader_questions` に書き（保存しない）、章はその疑問に1つずつ答える。キーワードの語をタイトルの前半・
    要約（＝検索結果の説明文）・導入の最初の2文・見出し2つ以上に入れる。詰め込みは禁止（1段落に1回まで）
  - 見出しは問いか答えが分かる言葉（「はじめに」「まとめ」は禁止）。**各章の最初の1文で見出しに結論から答える**
  - 書いてよい情報を3つに限る: A `FACTS`、B どこにでも当てはまる競技規則と観戦の一般知識、C 読者の行動。
    具体的にしたい所で事実が A に無ければ、**事実を作らず「どこで・いつ確かめるか」を書く**
  - 抽象的な文の × と ○ の例、1文60字以内、専門用語は初出で1文説明、最後の章は「次にやること」
  - 出力前に、クラブ・会場・チケット・YS-BASE・JFL について書いた文を A と照らして点検させる
  - 長さ: タイトル24〜34字、要約70〜110字、段落120〜200字×3×5章、本文2,400〜3,200字（検査の下限は今までどおり）
- **禁止表現チェックを通らない記事は捨てる。** 判定は `writer.BANNED`:
  スコア・得点・人数（「11人制」は除く）・金額・観客数・チケット在庫・試合結果・関係者コメント・
  募集条件・順位確定・フットサル・公式を装う表現・**クラブ名の誤記（YSC／Y.S.C.／YSCC横浜）**。
  AIの文章だけ、感嘆符と決まり文句（`writer.STYLE_NG`）も弾く。最近のタイトルとの重複も弾く
- **長さ・構成だけが理由で落ちたときは、理由を添えて1回だけ書き直させる**（`writer.ATTEMPTS`）。
  禁止表現で落ちた原稿は書き直させない（表現だけ消えて、同じ思い込みが別の形で残りうるため）
- 捨てた場合・APIが落ちた場合・キーが無い場合は **手書き24本（短い予備）にフォールバック**する。
  管理画面は「短い予備の記事」と表示し、AIでの書き直しか加筆を促す

**なぜ捨てる設計か。** モデルは試合結果も観客数も知りません。それでも書けてしまうため、
「書かせない」だけでは不十分で「出さない」が必要です。重複した記事が出る損害より、
ファンサイトが架空のスコアを載せる損害のほうが大きい、という判断です。
`automation/tests/test_writer.py` が番をしており、`writer.BANNED` から検出パターンを
1つ削ると該当テストが落ちます（2026-11-23に確認済み）。

## 公開用ディレクトリ

`publisher.export_site()` が `site/` に **公開してよいファイルだけ** を複製します
（`PUBLIC_FILES` / `PUBLIC_DIRS` の許可リスト）。拒否リストにしていないのは、
ファイルが増えたときに漏らさないためです。

**リポジトリのディレクトリをそのままWebサーバーに向けないこと。** `.env` が
`https://.../.env` で読めてしまい、APIキーとDrive設定が漏れます。`preview` サービスは
`site/` だけをマウントしています。

```bash
docker compose up -d preview     # http://<このホスト>:8099/（PREVIEW_BIND=127.0.0.1 で内側だけに）
```

## いまの公開構成（2026-11-23〜）

**https://yscc.joeai.co.jp/** で公開しています。このVPSのnginxが `/var/www/yscc` を静的配信し、
TLSは Let's Encrypt（certbot が自動更新）。Render も GitHub Pages も使いません。**pushを待たずに、
公開ボタンを押した時点で公開されます。**

```
/etc/nginx/sites-available/yscc.joeai.co.jp   ← 本体（certbot が443を追記済み）
  root /var/www/yscc;  location / → try_files

/etc/nginx/sites-available/hp （joeai.co.jp = WordPress）
  /yscc の記述なし    ← 旧URLは削除済み。WordPressの404に落ちる
```

- `.env` は `SITE_PUBLIC_DIR=/var/www/yscc`、`SITE_BASE_URL=https://yscc.joeai.co.jp/`
- **旧URL（`joeai.co.jp/yscc/`）は `hp` vhost から削除した。** 2か所で配ると canonical と実体が
  食い違うため、まず301だけを返す形に置き換え、同日にその301も消した（利用者の判断）。
  退避は `/home/ubuntu/backups/hp.bak-*-before-301` と `hp.bak-*-before-removing-301`。
  戻すときは `sudo cp -a <退避ファイル> /etc/nginx/sites-available/hp` して
  `sudo nginx -t && sudo systemctl reload nginx`。
- `SITE_PUBLIC_DIR` を `/home/ubuntu` の外に置くのは、`/home/ubuntu` が `drwxr-x---` で
  nginx（www-data）が辿れないためです。パーミッションを緩めるより、公開物だけを
  `/var/www` に置くほうが安全です。
- 独立したドメインになったので **`robots.txt` が有効**（サブパス時代は無視されていた）。
  サイトマップは `https://yscc.joeai.co.jp/sitemap.xml`。

### vhostの作り直し・別ドメインへの移設

`deploy/setup_nginx.sh` は何度実行してもよい（冪等）。TLS設定済みのvhostは上書きしません。

```bash
sudo SITE_EXPORT_DIR=/var/www/yscc bash deploy/setup_nginx.sh yscc.joeai.co.jp
```

**順番が大事です。DNSが先、証明書が後。** Let's Encryptはドメインに80番で接続して所有確認を
するため、DNSが向いていないと証明書が取れません。スクリプトはDNSがこのホスト
（`210.131.216.216`）を向いていなければ証明書の手前で止まり、HTTP配信の準備だけを終えます。

- 設定の中身は `deploy/nginx/blue-court.conf.template`。既存サイトの作法に合わせ、隠しファイルと
  置き忘れファイルは404にして `blocked.log` に記録します（公開ディレクトリは許可リストで
  作っているので本来入っていませんが、二重にしています）。
- **reloadの直後に配信確認をすると古い設定が応答する。** スクリプトは200が返るまで
  最大10秒待ちます。待たずに叩いて、他のvhostが返した404を「配信できていない」と
  誤判定した（2026-11-23）。
- ドメインを変えたら `.env` の `SITE_BASE_URL` も変えて再生成する（canonical・og:image・
  sitemap・robots がここから作られる）。

```bash
docker compose up -d --force-recreate scheduler admin
```

その後、管理画面の「公開サイトを書き出し直す」で全ページを新しいURLで作り直す。

## `.env` を変えたときの反映

```bash
docker compose up -d --force-recreate scheduler
```

**`docker compose restart` では反映されません。** 環境変数はコンテナ生成時に固定されるため、
`restart` は古い値のまま動き続けます（2026-11-23に実際にこれで取り違えた）。

## 公開状態の確認

```bash
python3 scripts/check_live_site.py                 # 既定は https://yscc.joeai.co.jp/
python3 scripts/check_live_site.py <別のURL>       # 引数で切り替え
```

当日の記事が配信されているかと、`.env` などが公開されていないかを**中身で**確認します。
GitHub Actions（`site-smoke-test.yml`）も同じスクリプトを使います。

## 使い方

```bash
cp .env.example .env     # 中身の記入は利用者本人が行う
docker compose run --rm publish        # 今日の下書きを1回だけ作る（公開はしない）
docker compose up -d scheduler         # 毎日 PUBLISH_AT(JST) に下書きを作り続ける（常時起動）
docker compose up -d admin             # 管理画面（公開ボタン）。docs/admin.md
docker compose up -d preview           # http://localhost:8099/ で表示確認
docker compose logs -f scheduler       # 動いているかの確認
docker compose down                    # 停止
```

テスト（Driveの認証情報なしで動きます）:

```bash
docker compose run --rm --entrypoint python publish -m unittest discover -s automation/tests -t .
```

## Google Drive の準備（利用者の作業）

1. Google Cloud でプロジェクトを作り、**Google Drive API** を有効化する。
2. サービスアカウントを作り、JSON鍵を作成する。
3. そのJSONを `secrets/google-service-account.json` として置く（`secrets/` はgit管理外）。
4. 写真を入れたDriveフォルダを、サービスアカウントのメールアドレス（`…@….iam.gserviceaccount.com`）に
   **閲覧者** で共有する。
5. `.env` の `GDRIVE_FOLDER_ID` にフォルダIDかフォルダURLを書く。

**共有ドライブ（Shared Drive）も使えます。** `0A` で始まるIDは共有ドライブのものです。
`list_images` が `supportsAllDrives` / `includeItemsFromAllDrives` を付けているため、
通常のフォルダと同じように扱えます。共有ドライブの場合は「共有」ではなく
**ドライブのメンバーにサービスアカウントを追加**します。

**正方形や縦長の画像は端が切れます。** 1600×900へ中央で切り出すため、文字入りの告知画像は
上下が欠けます。写真向けの設計なので、文字が主役の画像には向きません。

**`PHOTO_REUSE=1` のまま枚数が少ないと、同じ画像が毎日出ます。** 使い切ったあとに古い順で
再利用するためです。1枚だけ載せて終わりにしたいときは `PHOTO_REUSE=0`。

サブフォルダも再帰的に探します。JPEG / PNG / WebP / HEIC を対象にし、それ以外（ドキュメント等）は無視します。

**いま使っているアカウント（2026-11-27〜）:** プロジェクト `yscc-blog` ／
`yscc-blog-reader@yscc-blog.iam.gserviceaccount.com`。フォルダはこのアドレスに共有します。

**共有は鍵ではなくアカウント単位です。** 鍵を新しくしてもアカウントが変われば、
前のアカウントに共有していたフォルダは見えません（`files.list` が0件になる）。
鍵を差し替えたら、フォルダの共有先も新しいアドレスに直します。

**鍵は2つ並べて持ちません。** どちらが使われているか分からなくなるため、差し替えるときは
古い鍵を `/home/ubuntu/backups/` へ退避してから `secrets/google-service-account.json` を
置き換えます（`GOOGLE_APPLICATION_CREDENTIALS` はこのパス固定）。

### 手元のPCから鍵をVPSへ送る

このリポジトリはVPS上にあるので、PCのダウンロードフォルダは見えません。PC側から送ります。

```bash
scp -i ~/.ssh/<鍵> <鍵のJSON> ubuntu@210.131.216.216:/home/ubuntu/BLOG/ycss/secrets/
```

`-i` に渡すのは**秘密鍵**（`.pub` が付かないほう）。送り先のファイル名は変えず、
動作確認のあとに `google-service-account.json` へ差し替えます。稼働中の鍵を直接
上書きすると、新しい鍵で認証が通らなかったときに戻せません。

**鍵の値をチャットやissueに貼らないこと。** 設定できているかは次で確認できます（値は表示されません）。

```bash
docker compose run --rm --entrypoint python publish -c "from automation.app import config; print(config.drive_status())"
```

## 環境変数

`.env`（git管理外、雛形は `.env.example`）。

| 変数 | 既定 | 役割 |
|---|---|---|
| `GDRIVE_FOLDER_ID` | 空 | 写真フォルダのID/URL。空なら写真なしで公開 |
| `GOOGLE_APPLICATION_CREDENTIALS` | `/secrets/google-service-account.json` | composeが設定。通常は触らない |
| `PHOTO_CREDIT` | 空 | 写真の下に出すクレジット。空なら出さない |
| `PHOTO_WIDTH` / `PHOTO_HEIGHT` / `PHOTO_QUALITY` | 1600 / 900 / 82 | 書き出しサイズと画質 |
| `PHOTO_REUSE` | `1` | 全部使い切った後に古い写真を再利用するか。`0` なら写真なしで継続 |
| `OPENAI_API_KEY` | 空 | 設定するとOpenAIが本文を書く。空なら手書き24本 |
| `OPENAI_MODEL` | `gpt-6.1-terra` | 執筆と写真の確認のモデル |
| `LLM_MAX_TOKENS` | `16000` | 1回の呼び出しの出力上限（推論のトークンを含む）。**小さいと記事が途中で切れ、毎回予備の記事になる** |
| `LLM_REASONING` | `medium` | 執筆の推論の深さ（`low` / `medium` / `high`） |
| `SITE_BASE_URL` | onrenderのURL | canonical・og:url・sitemap・記事URLの基点 |
| `PREVIEW_BIND` | `0.0.0.0` | `preview` の待ち受け。`127.0.0.1` で外部非公開 |
| `PUBLISH_AT` | `10:10` | scheduler が毎日下書きを作る **JST** の時刻 |
| `RUN_AT_START` | `1` | scheduler 起動直後にも今日の下書きを作るか（既にあれば何もしない） |
| `ADMIN_PORT` | `8102` | 管理画面のホスト側ポート（`127.0.0.1` のみ。nginx の `/admin/` から転送） |
| `ADMIN_COOKIE_SECURE` | `1` | ログインCookieを https 限定にする。http で手元確認するときだけ `0` |
| `GIT_PUSH` | `0` | `1` でコミットとpushを行う |
| `GIT_REMOTE` / `GIT_BRANCH` | `origin` / `main` | pushの宛先 |
| `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL` | bot | コミットの名義 |
| `HOST_UID` / `HOST_GID` | `1000` | 生成ファイルの所有者。`id -u` / `id -g` と合わせる |
| `PREVIEW_PORT` | `8099` | preview サービスのホスト側ポート |

## git push を有効にする場合

`GIT_PUSH=1` にすると、コンテナが `data/ blog/ sitemap.xml assets/` をコミットして push します。
push にはSSH鍵がコンテナ内から見える必要があります。`docker-compose.yml` は
`SSH_DIR`（既定 `~/.ssh`）を `/ssh` として**読み取り専用**でマウントし、`SSH_KEY_FILE` で
使う鍵を選びます（このVPSでは `id_ed25519_github`）。鍵はGitHubに登録済みのものを指定してください。

```
GIT_SSH_COMMAND: ssh -i /ssh/${SSH_KEY_FILE} -o IdentitiesOnly=yes
                 -o UserKnownHostsFile=/ssh/known_hosts -o StrictHostKeyChecking=yes
```

`IdentitiesOnly` で鍵を1本に限定し、`StrictHostKeyChecking=yes` でホスト鍵を既知のものだけに
限っています。接続確認は次のとおり（鍵の中身は表示されません）。

```bash
docker compose run --rm --entrypoint sh publish -c 'ssh -i /ssh/$SSH_KEY_FILE -o IdentitiesOnly=yes -o UserKnownHostsFile=/ssh/known_hosts -T git@github.com'
```

**コンテナ内に実行UIDのユーザーが必要です。** `ssh` は `getpwuid()` でユーザーを引くため、
UIDが `/etc/passwd` に無いと `No user exists for uid 1000` でpushが失敗します。そのため
Dockerfile が `APP_UID` / `APP_GID`（composeが `HOST_UID` / `HOST_GID` から渡す）で
同じUIDのユーザーを作っています。

push先は remote `origin`（`joehisa1203-tech/yscc`）です。旧 `softrenzu/ycss` へは push しません
（push URLを無効化済み）。公開サイトはVPSのnginxが配るので、pushは公開の条件ではない
（pushが失敗してもサイトは更新済み。管理画面にその旨が出る）。

## 生成物と置き場所

| パス | 内容 | git |
|---|---|---|
| `data/posts.json` | 記事データ。写真は `hero` キー | 追跡する |
| `data/photos.json` | **公開中の**Drive写真の台帳（ファイルID・日付）。公開時に記録、非公開化で外す | 追跡する |
| `assets/photos/<記事ID>-hero.jpg` | 公開した写真（2026-11-27 以前は `YYYY-MM-DD-hero.jpg`） | 追跡する |
| `admin-data/` | 下書き・下書きの写真・管理者のパスワードハッシュ・セッション鍵 | **除外** |
| `blog/*.html` | 記事ページ | 追跡する |
| `secrets/` | サービスアカウント鍵 | **除外** |
| `.env` | 設定値 | **除外** |

## 既知の注意点

- **公開できるのは「権利を確認した写真」だけです。** Driveに入れた写真は下書きに自動で付くので、
  クラブ公式写真や第三者の写真を無確認で入れないでください（README の運用方針と同じ）。
- 下書きは1日1本（`create_for` は記事か下書きがある日は何もしない）。
  **公開経路は管理画面の公開ボタンだけ**。Actions の `daily_blog.py`（`generate`）は
  チェックアウト内で検証するだけで、公開もpushもしない。
- コンテナはリポジトリをバインドマウントして直接書き込みます。`HOST_UID` を合わせないと
  root所有のファイルができ、次のローカル編集とgit操作が失敗します。
