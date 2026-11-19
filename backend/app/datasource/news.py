"""News aggregation from public endpoints.

Sources verified working (2026-11):
  * 东方财富 全文搜索 (search-api-web.eastmoney.com)  —— 可按关键词检索，含电解铝/氧化铝/伦铝
  * 同花顺 7x24 快讯 (news.10jqka.com.cn)             —— 财经快讯流，本地关键词过滤

Some venues (路透中文、文华财经、博易、SMM 内容接口) either 403 / require login /
are client-rendered, so their public pages are not scraped directly. Their news
usually propagates to the two aggregators above within minutes; keyword mapping
below tags relevant items so the UI can still surface them.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

from ..config import HTTP_UA
from .http_util import client

EM_SEARCH = "https://search-api-web.eastmoney.com/search/jsonp"
THS_PUSH = ("https://news.10jqka.com.cn/tapp/news/push/stock/"
            "?page={page}&tag=&track=website&pagesize={size}")

# keyword -> product code tags
KEYWORDS = {
    "电解铝": "AL",
    "沪铝": "AL",
    "原铝": "AL",
    "铝锭": "AL",
    "氧化铝": "AO",
    "铝土矿": "AO",
    "伦铝": "AHD",
    "LME铝": "AHD",
    "LME 铝": "AHD",
    "铝价": "AL,AO,AHD",
}

# v3.2 价格影响关键词规则：命中利好/利空词给标签，均不命中或冲突记中性。
# 只做粗粒度文本打标，深度研判交给新闻页的 LLM 分析按钮。
IMPACT_BULL = (
    "减产", "停产", "限产", "检修", "去库", "降库", "库存下降", "需求旺盛",
    "涨价", "上涨", "大涨", "反弹", "攀升", "创新高", "上调", "短缺", "供应紧张",
    "利好", "刺激", "复苏", "回暖", "扩内需", "降准", "降息", "旺季", "补库",
    "走高", "飘红", "普涨", "拉涨", "涨停", "领涨", "走强", "供应偏紧",
)
IMPACT_BEAR = (
    "增产", "复产", "投产", "扩产", "累库", "库存增加", "库存上升", "需求疲弱",
    "跌价", "下跌", "大跌", "回落", "创新低", "下调", "过剩", "供应宽松",
    "利空", "走弱", "走低", "下挫", "跳水", "齐挫", "飘绿", "普跌", "杀跌",
    "衰退", "淡季", "去库放缓", "抛储", "进口增加",
)

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(s: str | None) -> str:
    if not s:
        return ""
    return _TAG_RE.sub("", s).replace("&nbsp;", " ").strip()


def _match_codes(text: str) -> str:
    codes: set[str] = set()
    for kw, code in KEYWORDS.items():
        if kw in text:
            codes.update(code.split(","))
    return ",".join(sorted(codes))


def _mkid(source: str, key: str) -> str:
    return hashlib.sha1(f"{source}:{key}".encode()).hexdigest()[:20]


def _impact(text: str) -> str:
    """根据标题关键词给价格影响标签：利好 / 利空 / 中性。"""
    bull = sum(1 for w in IMPACT_BULL if w in text)
    bear = sum(1 for w in IMPACT_BEAR if w in text)
    if bull > bear:
        return "利好"
    if bear > bull:
        return "利空"
    return "中性"


async def fetch_eastmoney(keyword: str, size: int = 20) -> list[dict]:
    param = {
        "uid": "",
        "keyword": keyword,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": "default",
                "sort": "time",
                "pageIndex": 1,
                "pageSize": size,
            }
        },
    }
    url = f"{EM_SEARCH}?cb=x&param={quote(json.dumps(param, ensure_ascii=False))}"
    c = await client()
    r = await c.get(url, headers={"User-Agent": HTTP_UA})
    r.raise_for_status()
    text = r.text.strip()
    if text.startswith("x("):
        text = text[2:]
    if text.endswith(")"):
        text = text[:-1]
    data = json.loads(text)
    rows = (data.get("result") or {}).get("cmsArticleWebOld") or []
    out = []
    for it in rows:
        title = _clean(it.get("title"))
        content = _clean(it.get("content"))
        if not title:
            continue
        # 检索接口会带出大量弱相关稿，标题命中才保留
        if keyword not in title:
            continue
        ts = it.get("date") or ""
        out.append({
            "id": _mkid("eastmoney", it.get("code") or title),
            "source": "东方财富",
            "title": title,
            "url": f"https://finance.eastmoney.com/a/{it.get('code')}.html"
                   if it.get("code") else "",
            "ts": ts,
            "summary": content[:220],
            "codes": _match_codes(title + content) or _match_codes(keyword),
            "impact": _impact(title),
        })
    return out


async def fetch_ths(page: int = 1, size: int = 60) -> list[dict]:
    c = await client()
    r = await c.get(THS_PUSH.format(page=page, size=size),
                    headers={"User-Agent": HTTP_UA})
    r.raise_for_status()
    data = r.json()
    items = ((data.get("data") or {}).get("list")) or []
    out = []
    for it in items:
        title = _clean(it.get("title"))
        digest = _clean(it.get("digest"))
        codes = _match_codes(title + digest)
        if not codes:
            continue
        ts_raw = it.get("rtime") or it.get("ctime") or "0"
        try:
            ts = datetime.fromtimestamp(int(ts_raw), tz=timezone.utc).isoformat()
        except (TypeError, ValueError):
            ts = ""
        out.append({
            "id": _mkid("ths", str(it.get("id") or title)),
            "source": "同花顺",
            "title": title,
            "url": it.get("url") or "",
            "ts": ts,
            "summary": digest[:220],
            "codes": codes,
            "impact": _impact(title),
        })
    return out


SMM_HOME = "https://news.smm.cn/"
_SMM_LINK = re.compile(
    r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([^<]{4,120})</a>', re.I)


async def fetch_smm(size: int = 20) -> list[dict]:
    """上海有色网 SMM 首页铝相关新闻（静态 HTML 可解析，实测可用）。"""
    c = await client()
    r = await c.get(SMM_HOME, headers={"User-Agent": HTTP_UA})
    r.raise_for_status()
    out: list[dict] = []
    seen: set[str] = set()
    for href, raw_title in _SMM_LINK.findall(r.text):
        title = _clean(raw_title)
        if not title or ("铝" not in title and "氧化铝" not in title):
            continue
        if title in seen:
            continue
        seen.add(title)
        url = href if href.startswith("http") else "https://news.smm.cn" + href
        codes = _match_codes(title)
        if not codes:
            continue
        out.append({
            "id": _mkid("smm", title),
            "source": "上海有色SMM",
            "title": title,
            "url": url,
            "ts": "",           # SMM 首页列表无逐条时间，采集时由落库补当前时间
            "summary": "",
            "codes": codes,
            "impact": _impact(title),
        })
        if len(out) >= size:
            break
    return out


# v3.2：尽力接入的新闻源（新浪/上交所官方页面为 JS 空壳或改版 404，
# 公开接口不可稳定解析，按「失败降级」不纳入；其内容通常经东方财富/同花顺/SMM 转载）。
NEWS_SOURCES_NOTE = (
    "已接入：东方财富、同花顺、上海有色SMM；"
    "新浪财经/上交所官方公开页面为动态渲染或改版，暂无稳定抓取接口，"
    "相关内容多经上述源转载，故未直接抓取。"
)


async def fetch_all(errors: list[str] | None = None) -> list[dict]:
    """Fetch from every source; tolerate individual failures but surface them."""
    import asyncio
    import logging

    tasks = [fetch_eastmoney("电解铝"), fetch_eastmoney("氧化铝"),
             fetch_eastmoney("伦铝"), fetch_ths(), fetch_smm()]
    labels = ["eastmoney/电解铝", "eastmoney/氧化铝", "eastmoney/伦铝", "同花顺", "SMM"]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    merged: list[dict] = []
    for label, r in zip(labels, results):
        if isinstance(r, list):
            merged.extend(r)
        else:
            exc = r if isinstance(r, BaseException) else Exception(str(r))
            # 详细异常（可能含第三方 URL）只写日志，对外登记脱敏摘要
            logging.warning("news %s 拉取失败: %s", label, exc)
            if errors is not None:
                errors.append(f"{label}: {type(exc).__name__}")
    dedup: dict[str, dict] = {}
    for n in merged:
        dedup.setdefault(n["id"], n)
    # 无逐条时间的源（SMM）用采集时刻补 ISO 时间，保证按 ts 倒序时「新的在前」。
    now_iso = datetime.now(timezone.utc).isoformat()
    for n in dedup.values():
        if not n.get("ts"):
            n["ts"] = now_iso
    return list(dedup.values())
