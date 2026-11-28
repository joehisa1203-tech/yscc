"""Admin accounts: invitations, passwords, two-factor codes and login throttling.

アカウントは**招待URL**で作る（2026-11-28。クライアントが使うため、ターミナル操作を無くした）。

- ログイン済みの管理者が管理画面で招待URLを作り、LINE・メールなどで本人に送る。
  本人がURLを開いてパスワードを決め、画面のQRコードを認証アプリで読み取り、6桁を入れたら完了。
  パスワードの再設定・スマホを失くしたときも、同じ形の「再設定URL」で行う（経路を1つにする）。
- 招待URLは**24時間・1回限り**。ファイルには URL の鍵そのものではなくハッシュだけを置く
  （`admin-data/` が漏れても、まだ使われていない招待URLを復元できないように）。
- 最初の1人だけは、VPS上で `python -m automation.admin.users invite <名前>` で招待URLを出す。
- パスワードは平文で持たない。werkzeug の scrypt ハッシュだけを admin-data/users.json に置く。
  **パスワードは本人が決める**（こちらで決めたり代わりに入力したりしない）。
- **二段階認証（認証アプリの6桁、TOTP）は全員必須。** パスワードだけではログインできない。
  一度使ったコードは同じ人に二度通さない（盗み見たコードの使い回しを防ぐ）。
- 同じIP・同じ名前で失敗が続いたら一定時間ログインを受け付けない。公開URLに置く
  ログイン画面は総当たりの的になるため。
- users.json / invites.json の書き込みは `_file_lock()` の中で行う。管理画面とVPSのコマンドは
  別プロセスなので、ロックが無いと同時に書いたとき片方が消える。
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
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
INVITE_HOURS = 24
MAX_FAILURES = 5          # この回数失敗したら
WINDOW_SECONDS = 15 * 60  # この時間ログインを止める
NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.")
# 存在しない名前でも同じだけ時間をかける（名前の有無を応答時間から当てさせない）。
_DUMMY_HASH = generate_password_hash("not-a-real-password-for-timing")


@contextmanager
def _file_lock():
    config.ADMIN_DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.ADMIN_DATA_DIR / ".users.lock", "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _write_private(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def users_file() -> Path:
    return config.ADMIN_DATA_DIR / "users.json"


def load_users() -> dict:
    path = users_file()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("users", {})


def save_users(users: dict) -> None:
    _write_private(users_file(), {"users": users})


def valid_name(name: str) -> bool:
    return 1 <= len(name) <= 40 and set(name) <= NAME_CHARS


def set_password(name: str, password: str, totp_secret: str, totp_step: int | None = None) -> None:
    """パスワードと二段階認証を一緒に設定する（新規・再設定とも）。既存のログインは無効になる。

    二段階認証なしのアカウントを作る経路は無い（作るとパスワードだけで入れてしまう）。
    """
    if not valid_name(name):
        raise ValueError("名前は英数字と _ - . で40文字以内にしてください")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"パスワードは{MIN_PASSWORD}文字以上にしてください")
    with _file_lock():
        users = load_users()
        entry = users.get(name, {"createdAt": now_iso()})
        entry["hash"] = generate_password_hash(password)
        entry["totp"] = totp_secret
        entry["totpStep"] = current_step() if totp_step is None else totp_step
        # 既存のログイン（セッション）を無効にするための番号。
        entry["generation"] = int(entry.get("generation", 0)) + 1
        users[name] = entry
        save_users(users)


# --- two-factor (TOTP) --------------------------------------------------------

def new_totp_secret() -> str:
    """認証アプリ用の秘密鍵。招待URLの設定画面でだけ作り、その本人にだけ表示する。"""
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


def verify_totp(name: str, code: str, now: float | None = None) -> bool:
    """二段階目の確認。成功したらそのコマを使用済みにし、同じコードを二度通さない。

    読んで・比べて・書く間を排他にする。同時に同じコードが2回届いたとき、両方を通さないため。
    """
    with _file_lock():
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
    with _file_lock():
        users = load_users()
        if name not in users:
            return False
        del users[name]
        save_users(users)
    with _file_lock():  # その人宛ての未使用の招待も消す
        invites = load_invites()
        save_invites({k: v for k, v in invites.items() if v.get("name") != name})
    return True


# --- invitations --------------------------------------------------------------

def invites_file() -> Path:
    return config.ADMIN_DATA_DIR / "invites.json"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def load_invites() -> dict:
    """期限切れを除いた未使用の招待。キーは URL の鍵のハッシュ。"""
    path = invites_file()
    if not path.exists():
        return {}
    invites = json.loads(path.read_text(encoding="utf-8")).get("invites", {})
    now = time.time()
    return {k: v for k, v in invites.items() if float(v.get("expires", 0)) > now}


def save_invites(invites: dict) -> None:
    _write_private(invites_file(), {"invites": invites})


def create_invite(name: str, created_by: str) -> str:
    """招待URLの鍵を作って返す。返り値は画面に一度だけ出し、ファイルにはハッシュだけを置く。

    名前が既にあれば「再設定」になる（完了するまでは今のパスワードと認証アプリが使える）。
    同じ名前の未使用の招待は、新しいものに置き換える（古いURLは使えなくなる）。
    """
    if not valid_name(name):
        raise ValueError("名前は英数字と _ - . で40文字以内にしてください")
    token = secrets.token_urlsafe(32)
    with _file_lock():
        invites = {k: v for k, v in load_invites().items() if v.get("name") != name}
        invites[token_hash(token)] = {
            "name": name,
            "reset": name in load_users(),
            "createdBy": created_by,
            "createdAt": now_iso(),
            "expires": time.time() + INVITE_HOURS * 3600,
        }
        save_invites(invites)
    return token


def find_invite(token: str) -> dict | None:
    if not token or len(token) > 100:
        return None
    return load_invites().get(token_hash(token))


def revoke_invite(key: str) -> bool:
    with _file_lock():
        invites = load_invites()
        if key not in invites:
            return False
        del invites[key]
        save_invites(invites)
    return True


def start_enrollment(token: str, password: str, confirm: str) -> None:
    """招待URLの1段目: パスワードを決める。認証アプリ用の秘密鍵もここで作る。"""
    if password != confirm:
        raise ValueError("2回入力したパスワードが一致しません")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"パスワードは{MIN_PASSWORD}文字以上にしてください")
    with _file_lock():
        invites = load_invites()
        entry = invites.get(token_hash(token))
        if entry is None:
            raise ValueError("このURLは無効か、期限が切れています")
        entry["hash"] = generate_password_hash(password)
        entry["totp"] = new_totp_secret()
        save_invites(invites)


def restart_enrollment(token: str) -> None:
    with _file_lock():
        invites = load_invites()
        entry = invites.get(token_hash(token))
        if entry is not None:
            entry.pop("hash", None)
            entry.pop("totp", None)
            save_invites(invites)


def finish_enrollment(token: str, code: str) -> str | None:
    """招待URLの2段目: 認証アプリの6桁で確かめ、アカウントを作る（再設定なら置き換える）。

    成功したら名前を返し、招待を消す（2回目は使えない）。6桁が合わなければ None。
    """
    with _file_lock():
        invites = load_invites()
        key = token_hash(token)
        entry = invites.get(key)
        if entry is None or not entry.get("hash") or not entry.get("totp"):
            return None
        step = code_matches(entry["totp"], code)
        if step is None:
            return None
        users = load_users()
        user = users.get(entry["name"], {"createdAt": now_iso()})
        user["hash"] = entry["hash"]
        user["totp"] = entry["totp"]
        user["totpStep"] = step  # 設定で使った6桁はログインに使えない
        user["generation"] = int(user.get("generation", 0)) + 1
        users[entry["name"]] = user
        save_users(users)
        del invites[key]
        save_invites(invites)
        return entry["name"]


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
