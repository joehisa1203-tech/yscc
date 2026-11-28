"""Admin accounts from the VPS shell. Normally use the 「ユーザー」 screen instead.

    cd /home/ubuntu/BLOG/ycss
    sudo docker compose exec admin python -m automation.admin.users invite <名前>   # 招待URL（既存なら再設定URL）
    sudo docker compose exec admin python -m automation.admin.users list
    sudo docker compose exec admin python -m automation.admin.users remove <名前>

ここを使うのは**最初の1人**と、全員がログインできなくなったときだけ。それ以外は管理画面の
「ユーザー」で招待URL・再設定URLを作る。どちらもURLを開いた本人がブラウザで
パスワードと認証アプリを設定する（ここでパスワードを決めたり入力したりはしない）。
"""
from __future__ import annotations

import os
import sys

from . import auth


def site_base() -> str:
    base = os.environ.get("SITE_BASE_URL", "https://yscc.joeai.co.jp/")
    return base if base.endswith("/") else base + "/"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("invite", "list", "remove"):
        print(__doc__)
        return 2
    command, *rest = argv
    if command == "list":
        for name, entry in sorted(auth.load_users().items()):
            print(name, entry.get("createdAt", ""),
                  "二段階認証あり" if entry.get("totp") else "二段階認証なし（ログイン不可）")
        for entry in auth.load_invites().values():
            print("（未使用の招待）", entry.get("name"), "再設定" if entry.get("reset") else "新規",
                  "作成者", entry.get("createdBy"))
        return 0
    if len(rest) != 1:
        print("名前を1つ指定してください")
        return 2
    name = rest[0]
    if command == "remove":
        print("削除しました" if auth.remove_user(name) else f"{name} はありません")
        return 0
    try:
        reset = name in auth.load_users()
        token = auth.create_invite(name, "vps-command")
    except ValueError as error:
        print(error)
        return 1
    print(f"{name} の{'再設定URL' if reset else '招待URL'}（{auth.INVITE_HOURS}時間・1回限り）:")
    print(site_base() + "admin/invite/" + token)
    print("このURLは今だけ表示されます。本人に直接送り、他の人には見せないでください。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
