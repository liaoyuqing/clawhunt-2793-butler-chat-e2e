"""把本机联调所需的接口地址写入小程序 Storage，使页面不依赖任何写死的主机。

用法：python e2e/setup_local.py --base <接口地址>

该值只落在微信开发者工具的本地 Storage 里，不写入仓库、不进 Git 历史。
"""
from __future__ import annotations

import argparse
import json


def build_config(base: str, member_id: str) -> dict:
    return {"apiBase": base, "memberId": member_id}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--member-id", default="33333333-3333-4333-8333-333333333333")
    args = parser.parse_args()
    print(json.dumps(build_config(args.base, args.member_id), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
