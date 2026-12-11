#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tools/run_diag_cdn.py：在 GitHub Actions 上跑一次 CDN 診斷（vendor.js 載入失敗）。
只讀：不寫 Sheet、不送任何建造請求、不存 session 快取、不 disable 帳號。
啟動方式與 app/main.py 相同（讀 Config → 建 Session／Gateway），所以看到的是 bot 真正的環境。

執行：python -m tools.run_diag_cdn（在專案根目錄）
"""
import os
import sys
from pathlib import Path

from travian_bot.common import config_schema
from travian_bot.infra.gateway import Gateway, GatewayLimits
from travian_bot.infra.session import Session, SessionLost
from travian_bot.infra.store import config_repo, gsheets

from tools.diag_cdn import run

STATE_PATH = Path("travian_session.json")


def main() -> int:
    seed = os.getenv("TRAVIAN_SEED_COOKIE_S2", "")
    sheet_id = os.getenv("GOOGLE_SHEET_ID_S2", "")
    sa_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    if not (seed and sheet_id and sa_json):
        print("缺少環境變數（TRAVIAN_SEED_COOKIE_S2／GOOGLE_SHEET_ID_S2／GOOGLE_SERVICE_ACCOUNT_JSON）")
        return 1
    from playwright.sync_api import sync_playwright

    sh = gsheets.open_sheet(gsheets.get_credentials(sa_json), sheet_id)
    cfg, _problems = config_repo.load_normalized(sh)
    profile = config_schema.profile_from_cfg(cfg)

    with sync_playwright() as p:
        try:
            session = Session.launch(p, profile, STATE_PATH, seed)
        except SessionLost as exc:
            print(f"建立 session 失敗：{exc}")
            return 1
        try:
            run(session, Gateway(session, profile, GatewayLimits()))
        finally:
            session.close()          # 不 save_state：診斷不動登入快取
    return 0


if __name__ == "__main__":
    sys.exit(main())
