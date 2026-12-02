#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
travian_bot/parsers/village_list.py（新檔）
版本：v0.1（多村：從任一遊戲頁面的側欄村莊列表讀出自己所有村莊的座標）
用途：parse_own_villages(html) → tuple[OwnVillage, …]；own_coords(html, home) → tuple[(x, y), …]。純函式：HTML 進、資料出。
      給 hide.send_reinforce 的 own_villages 用（綠洲的佔領者村莊只要是自己任何一座村就算自己的）。
依賴：bs4。不依賴其他 travian_bot 模組。
來源：718.7 側欄 `#sidebarBoxVillageList .villageList .listEntry.village[data-did]`，座標在 `.coordinateX`／`.coordinateY`，
      文字含 BIDI 控制字元與 U+2212 減號（&minus;），例如「(‭−‭196‬‬」「‭172‬)」。樣本：2026-12-02 派兵頁（1 座村）。
      ✗ 只有 1 座村的樣本；多座村時每座一個 `.listEntry.village`（依版面推論，沒有樣本）。群組（`.dropContainer`）裡的村莊也是同一個 class，
      所以用 select 全抓、依 data-did 去重。
找不到列表 → 回空 tuple（不丟錯）；呼叫端用 own_coords 補上家座標，所以最差情況＝舊行為（只有家）。
"""
import re
from typing import Any, List, NamedTuple, Optional, Sequence, Tuple

from bs4 import BeautifulSoup

__all__ = ["OwnVillage", "parse_own_villages", "own_coords"]

_NUM_RE = re.compile(r"[-\u2212]?\s*\d+")


class OwnVillage(NamedTuple):
    did: int
    x: int
    y: int


def _num(el: Any) -> Optional[int]:
    """去掉 BIDI 控制字元與括號，把 U+2212 換成 '-'，取第一個整數。"""
    if el is None:
        return None
    text = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", el.get_text())
    m = _NUM_RE.search(text.replace("\u2212", "-"))
    return int(m.group(0).replace(" ", "")) if m else None


def parse_own_villages(html: Any) -> Tuple[OwnVillage, ...]:
    if not isinstance(html, str) or not html.strip():
        return ()
    soup = BeautifulSoup(html, "html.parser")
    out: List[OwnVillage] = []
    seen = set()
    for el in soup.select("#sidebarBoxVillageList .listEntry.village"):
        did_s = el.get("data-did", "")
        x, y = _num(el.select_one(".coordinateX")), _num(el.select_one(".coordinateY"))
        if not did_s.isdigit() or x is None or y is None or int(did_s) in seen:
            continue
        seen.add(int(did_s))
        out.append(OwnVillage(int(did_s), x, y))
    return tuple(out)


def own_coords(html: Any, home: Tuple[int, int]) -> Tuple[Tuple[int, int], ...]:
    """自己所有村莊的 (x, y)，一定包含 home（讀不到列表時＝只有家）；去重、保持列表順序（家在最前）。"""
    coords: List[Tuple[int, int]] = [(int(home[0]), int(home[1]))]
    for v in parse_own_villages(html):
        if (v.x, v.y) not in coords:
            coords.append((v.x, v.y))
    return tuple(coords)
