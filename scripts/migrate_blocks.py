"""一度だけ使う移行: 記事と下書きの本文を「ブロック」の並びに変える（2026-12-14）。

旧形式（lead / points / sections、さらに古い段落だけの body）を blocks に置き換え、旧フィールドは消す。
コードは blocks しか読まないので、**本番へ入れたら必ず実行する**（しないと旧形式の下書き・記事の本文が空に見える）。

    docker compose exec -T admin python scripts/migrate_blocks.py

何度実行しても同じ結果になる（blocks がある記事は触らない）。実行前に admin-data/ と data/ を退避する。
本番の下書き・記事に旧形式が残っていないことを確かめたら、このファイルは消してよい。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import daily_blog  # noqa: E402
from automation.app import config, drafts  # noqa: E402

LEGACY = ("lead", "points", "sections", "body")


def convert(item: dict) -> bool:
    """旧形式なら blocks にして True を返す。"""
    if "blocks" in item and not any(key in item for key in LEGACY):
        return False
    if item.get("sections") or item.get("lead"):
        blocks = daily_blog.blocks_from(item.get("lead", ""), item.get("points") or [], item.get("sections") or [])
    else:
        # 旧形式は最後の段落に締めの一文（daily_blog.CLOSING）を持っていた。今は公式情報の欄が全記事に付けるので外す。
        blocks = [{"type": "paragraph", "text": str(p).strip()} for p in item.get("body") or []
                  if str(p).strip() and str(p).strip() != daily_blog.CLOSING]
    for key in LEGACY:
        item.pop(key, None)
    item["blocks"] = item.get("blocks") or blocks
    return True


def main() -> None:
    with drafts.lock():
        posts = drafts.load_posts()
        changed_posts = sum(convert(p) for p in posts)
        if changed_posts:
            drafts.save_posts(posts)
        items = drafts.load()
        changed_drafts = sum(convert(d) for d in items)
        if changed_drafts:
            drafts.save(items)
    print(f"posts: {changed_posts}/{len(posts)} converted ({config.POSTS_FILE})")
    print(f"drafts: {changed_drafts}/{len(items)} converted ({drafts.drafts_file()})")


if __name__ == "__main__":
    main()
