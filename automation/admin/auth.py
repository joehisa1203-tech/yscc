"""Admin accounts, password checks and login throttling.

- パスワードは平文で持たない。werkzeug の scrypt ハッシュだけを admin-data/users.json に置く。
- アカウントは画面からは作れない。VPS上で `python -m automation.admin.users add <名前>` を
  実行し、**本人がパスワードを入力する**（こちらで決めたり代わりに入力したりしない）。
- 同じIP・同じ名前で失敗が続いたら一定時間ログインを受け付けない。公開URLに置く
  ログイン画面は総当たりの的になるため。
- **二段階認証（認証アプリの6桁コード、TOTP）は全員に必須**（2026-11-28 利用者の要望）。
  パスワードだけではログインできない。登録はVPS上のコマンドだけで行い、Webに登録画面を置かない
  （置くと、パスワードを盗んだ人が自分の認証アプリを登録できてしまう）。
  一度使ったコードは同じ人に二度通さない（盗み見たコードの使い回しを防ぐ）。
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import pyotp
from werkzeug.security import check_password_hash, generate_password_hash

from automation.app import config

MIN_PASSWORD = 12
TOTP_ISSUER = "BLUE COURT"
TOTP_PERIOD = 30
# 前後1コマ（±30秒）までずれを許す。スマホの時計のずれと入力にかかる時間のため。
TOTP_DRIFT = 1
MAX_FAILURES = 5          # この回数失敗したら
WINDOW_SECONDS = 15 * 60  # この時間ログインを止める
NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.")
# 存在しない名前でも同じだけ時間をかける（名前の有無を応答時間から当てさせない）。
_DUMMY_HASH = generate_password_hash("not-a-real-password-for-timing")


def users_file() -> Path:
    return config.ADMIN_DATA_DIR / "users.json"


def load_users() -> dict:
    path = users_file()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("users", {})


def save_users(users: dict) -> None:
    path = users_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"users": users}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def valid_name(name: str) -> bool:
    return 1 <= len(name) <= 40 and set(name) <= NAME_CHARS


def set_password(name: str, password: str, totp_secret: str | None = None) -> None:
    """パスワードを設定する。totp_secret を渡すと二段階認証も同時に登録する（新規作成用）。"""
    if not valid_name(name):
        raise ValueError("名前は英数字と _ - . で40文字以内にしてください")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"パスワードは{MIN_PASSWORD}文字以上にしてください")
    users = load_users()
    entry = users.get(name, {"createdAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat()})
    entry["hash"] = generate_password_hash(password)
    if totp_secret is not None:
        entry["totp"] = totp_secret
        entry["totpStep"] = current_step()
    # パスワードを変えたら、その人の既存のログイン（セッション）を無効にするための番号。
    entry["generation"] = int(entry.get("generation", 0)) + 1
    users[name] = entry
    save_users(users)


def set_totp(name: str, totp_secret: str) -> None:
    """認証アプリを登録し直す（スマホを替えた・失くした）。既存のログインは無効になる。"""
    users = load_users()
    if name not in users:
        raise ValueError(f"{name} はありません")
    users[name]["totp"] = totp_secret
    users[name]["totpStep"] = current_step()
    users[name]["generation"] = int(users[name].get("generation", 0)) + 1
    save_users(users)


# --- two-factor (TOTP) --------------------------------------------------------

def new_totp_secret() -> str:
    """認証アプリ用の秘密鍵。登録コマンドの中でだけ作り、本人の端末にだけ表示する。"""
    return pyotp.random_base32()


def totp_uri(name: str, secret: str) -> str:
    return pyotp.TOTP(secret, interval=TOTP_PERIOD).provisioning_uri(name=name, issuer_name=TOTP_ISSUER)


def current_step(now: float | None = None) -> int:
    return int(time.time() if now is None else now) // TOTP_PERIOD


def code_matches(secret: str, code: str, now: float | None = None) -> int | None:
    """コードが合えば、そのコードの時間コマ番号を返す。合わなければ None。"""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    totp = pyotp.TOTP(secret, interval=TOTP_PERIOD)
    step = current_step(now)
    for candidate in range(step - TOTP_DRIFT, step + TOTP_DRIFT + 1):
        if hmac.compare_digest(totp.at(candidate * TOTP_PERIOD), code):
            return candidate
    return None


def has_totp(name: str) -> bool:
    return bool(load_users().get(name, {}).get("totp"))


_TOTP_MUTEX = threading.Lock()


def verify_totp(name: str, code: str, now: float | None = None) -> bool:
    """二段階目の確認。成功したらそのコマを使用済みにし、同じコードを二度通さない。

    読んで・比べて・書く間を排他にする。同時に同じコードが2回届いたとき、両方を
    通さないため（gunicorn は1プロセス・複数スレッドなので、プロセス内のロックで足りる）。
    """
    with _TOTP_MUTEX:
        return _verify_totp(name, code, now)


def _verify_totp(name: str, code: str, now: float | None) -> bool:
    users = load_users()
    entry = users.get(name)
    if not entry or not entry.get("totp"):
        return False
    step = code_matches(entry["totp"], code, now)
    if step is None or step <= int(entry.get("totpStep", -1)):
        return False
    entry["totpStep"] = step
    save_users(users)
    return True


def remove_user(name: str) -> bool:
    users = load_users()
    if name not in users:
        return False
    del users[name]
    save_users(users)
    return True


def verify(name: str, password: str) -> dict | None:
    """Return the user entry when name/password match, else None."""
    entry = load_users().get(name)
    if entry is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    return entry if check_password_hash(entry["hash"], password) else None


def generation(name: str) -> int | None:
    entry = load_users().get(name)
    return None if entry is None else int(entry.get("generation", 0))


class Throttle:
    """In-memory failure counter. gunicorn は1プロセスで動かすので、メモリで足りる。"""

    def __init__(self, limit: int = MAX_FAILURES, window: int = WINDOW_SECONDS):
        self.limit, self.window = limit, window
        self.failures: dict[str, deque] = defaultdict(deque)
        self.mutex = threading.Lock()

    def _trim(self, key: str, now: float) -> deque:
        bucket = self.failures[key]
        while bucket and now - bucket[0] > self.window:
            bucket.popleft()
        return bucket

    def blocked(self, *keys: str) -> bool:
        now = time.monotonic()
        with self.mutex:
            return any(len(self._trim(key, now)) >= self.limit for key in keys)

    def fail(self, *keys: str) -> None:
        now = time.monotonic()
        with self.mutex:
            for key in keys:
                self._trim(key, now).append(now)

    def clear(self, *keys: str) -> None:
        with self.mutex:
            for key in keys:
                self.failures.pop(key, None)


def session_secret() -> bytes:
    """Cookie の署名鍵。初回にアプリが乱数で作り admin-data/session.key（600）に置く。

    値は画面にもログにも出さない。消すと全員ログアウトされるだけで、復旧の必要はない。
    """
    path = config.ADMIN_DATA_DIR / "session.key"
    if path.exists():
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key)
    return key
