"""Manage admin accounts from the VPS shell (there is no sign-up screen on purpose).

    cd /home/ubuntu/BLOG/ycss
    sudo docker compose exec admin python -m automation.admin.users add <名前>     # 新規（パスワード＋認証アプリ）
    sudo docker compose exec admin python -m automation.admin.users passwd <名前>  # パスワード変更
    sudo docker compose exec admin python -m automation.admin.users totp <名前>    # 認証アプリの登録し直し
    sudo docker compose exec admin python -m automation.admin.users list
    sudo docker compose exec admin python -m automation.admin.users remove <名前>

パスワードは画面に表示されない入力（getpass）で、本人が打つ。ここで決めない。
認証アプリの秘密鍵はこのコマンドの中で作り、QRコードとしてこの端末にだけ表示する。
本人が認証アプリで読み取り、表示された6桁を正しく入力できたときだけ保存する
（読み取りに失敗したまま保存すると、誰もログインできなくなるため）。
"""
from __future__ import annotations

import getpass
import sys

import segno

from . import auth


def ask_password() -> str:
    first = getpass.getpass(f"パスワード（{auth.MIN_PASSWORD}文字以上）: ")
    second = getpass.getpass("もう一度: ")
    if first != second:
        raise SystemExit("一致しませんでした。変更していません")
    return first


def enroll_totp(name: str, attempts: int = 3) -> str:
    """QRを表示し、正しいコードが入力されたら秘密鍵を返す。失敗したら何も保存せず終了する。"""
    secret = auth.new_totp_secret()
    uri = auth.totp_uri(name, secret)
    print()
    print("スマホの認証アプリ（Google Authenticator / Microsoft Authenticator など）で")
    print("「＋」→「QRコードをスキャン」を選び、次のQRコードを読み取ってください。")
    print()
    segno.make(uri, error="m").terminal(compact=True)
    print()
    print("読み取れない場合は「セットアップキーを入力」で次のキーを入力してください（時間ベース）:")
    print("  " + " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)))
    print()
    print("※ このQRコードとキーは他人に見せないでください。画面のスクリーンショットも残さないこと。")
    print()
    for _ in range(attempts):
        code = input("認証アプリに表示された6桁: ").strip()
        if auth.code_matches(secret, code) is not None:
            return secret
        print("一致しません。アプリの表示が変わってから、新しい6桁を入力してください")
    raise SystemExit("確認できませんでした。何も保存していません。もう一度やり直してください")


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("add", "passwd", "totp", "list", "remove"):
        print(__doc__)
        return 2
    command, *rest = argv
    if command == "list":
        for name, entry in sorted(auth.load_users().items()):
            print(name, entry.get("createdAt", ""), "二段階認証あり" if entry.get("totp") else "二段階認証なし（ログイン不可）")
        return 0
    if len(rest) != 1:
        print("名前を1つ指定してください")
        return 2
    name = rest[0]
    exists = name in auth.load_users()
    if command == "add" and exists:
        print(f"{name} はすでにあります。パスワードは passwd、認証アプリは totp で変えてください")
        return 1
    if command in ("passwd", "totp") and not exists:
        print(f"{name} はありません")
        return 1
    if command == "remove":
        print("削除しました" if auth.remove_user(name) else f"{name} はありません")
        return 0
    try:
        if command == "add":
            if not auth.valid_name(name):
                raise ValueError("名前は英数字と _ - . で40文字以内にしてください")
            password = ask_password()
            if len(password) < auth.MIN_PASSWORD:
                raise ValueError(f"パスワードは{auth.MIN_PASSWORD}文字以上にしてください")
            auth.set_password(name, password, totp_secret=enroll_totp(name))
            print(f"{name} を追加しました（パスワード＋二段階認証）")
        elif command == "passwd":
            auth.set_password(name, ask_password())
            print(f"{name} のパスワードを変えました（既存のログインは無効になります）")
        else:
            auth.set_totp(name, enroll_totp(name))
            print(f"{name} の認証アプリを登録し直しました（以前のアプリのコードは使えません）")
    except ValueError as error:
        print(error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
