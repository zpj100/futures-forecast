"""Global configuration for the futures forecast service."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.getenv("FF_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "futures.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

# Three tracked products.
# code     : internal key
# name     : display name
# sina_rt  : realtime quote symbol (hq.sinajs.cn)
# market   : "inner" (SHFE) or "global" (LME)
# minute_sym: symbol used by the sina minute-kline API
# price_mult: multiplier applied to raw quote to get a comparable display price
PRODUCTS = [
    {
        "code": "AL",
        "name": "电解铝（沪铝主力）",
        "short": "沪铝",
        "sina_rt": "nf_AL0",
        "market": "inner",
        "minute_sym": "AL0",
        "day_sym": "AL0",
        "unit": "元/吨",
    },
    {
        "code": "AO",
        "name": "氧化铝（沪氧化铝主力）",
        "short": "氧化铝",
        "sina_rt": "nf_AO0",
        "market": "inner",
        "minute_sym": "AO0",
        "day_sym": "AO0",
        "unit": "元/吨",
    },
    {
        "code": "AHD",
        "name": "伦铝（LME 3M）",
        "short": "伦铝",
        "sina_rt": "hf_AHD",
        "market": "global",
        "minute_sym": "AHD",
        "day_sym": "AHD",
        "unit": "美元/吨",
    },
]

PRODUCT_BY_CODE = {p["code"]: p for p in PRODUCTS}

# 唯一的预测周期定义源：(key, label, minutes, series, step)
#   series: "minute" 用 1 分钟序列按 step 分钟做时间桶聚合 / "daily" 用日线序列
#   step  : 该档真实周期，既作为时间桶宽度，也作为前向标签的回看根数
# main.py 的 /api/products 与 model/forecaster.py 都由此派生，避免重复硬编码。
HORIZONS = [
    ("1m", "1分钟", 1, "minute", 1),
    ("5m", "5分钟", 5, "minute", 5),
    ("10m", "10分钟", 10, "minute", 10),
    ("1h", "1小时", 60, "minute", 60),
    ("2h", "2小时", 120, "minute", 120),
    ("8h", "8小时", 480, "daily", 1),
    ("1d", "1天", 1440, "daily", 1),
    ("7d", "7日(周)", 10080, "daily", 7),
    ("30d", "30日(月)", 43200, "daily", 30),
]

# App 对照接口使用的周期档（与 Android Forecaster.HORIZONS 一致）。
# 既有 /api/forecast 由 HORIZONS 驱动；forecast_one 传本定义算全档，
# 从而「2h/4h 用原生/聚合序列、7d/30d 用日线周月标签」；样本不足时沿用 _empty
# 的「数据不足 / p_up=0.5」，不伪造精度。
APP_HORIZONS = [
    ("1m", "1分钟", 1, "minute", 1),
    ("5m", "5分钟", 5, "minute", 5),
    ("15m", "15分钟", 15, "minute", 15),
    ("30m", "30分钟", 30, "minute", 30),
    ("1h", "1小时", 60, "minute", 60),
    ("2h", "2小时", 120, "minute", 120),
    ("4h", "4小时", 240, "minute", 240),
    ("8h", "8小时", 480, "daily", 1),
    ("1d", "1天", 1440, "daily", 1),
    ("7d", "7日(周)", 10080, "daily", 7),
    ("30d", "30日(月)", 43200, "daily", 30),
]

# 多周期落库：从 1m 序列按「自然时间桶起点」聚合出的派生周期 (period, step 分钟)。
# backend 内部只用这一种桶口径（毫秒 ts），与 Android aggregateByTime 一致。
MULTI_PERIODS = [("5m", 5), ("15m", 15), ("30m", 30), ("60m", 60)]

# 源站原生分钟周期（Sina getFewMinLine type=分钟数；实测 120/240 可用，>=480 返回 0）。
# 5/15/30/60/120/240 直采落 kline_native；外盘无原生历史，跳过。
NATIVE_STEPS = (5, 15, 30, 60, 120, 240)
# 由 60m 序列二次聚合的小时级周期 (period, 目标 step 分钟)。
# v3.2：内盘 2h/4h 虽有原生直采(kline_native)，但外盘(AHD)无原生 type=120/240，
# 故统一支持「从 60m 聚合」兜底：60m 优先取原生 kline_native，外盘回退 kline_multi。
# 8h 同样由 60m 聚合（1m 仅 1023 根，不足以覆盖 8h 有意义历史）。
HOURLY_DERIVED = [("120m", 120), ("240m", 240), ("480m", 480)]
# 兼容旧引用：DERIVED_FROM_NATIVE 保留，语义改为「由 60m 聚合的小时级周期」。
DERIVED_FROM_NATIVE = [(p, 60, step) for p, step in HOURLY_DERIVED]
# 由日线按自然日历边界聚合成周K/月K (period, kind)；kind: week=周一为起点 / month=1号为起点。
CALENDAR_PERIODS = [("1w", "week"), ("1mo", "month")]

# v3.1 新增周期统一清单（供 kline / 同步 / 体检白名单共用，避免散落硬编码）。
NEW_NATIVE_PERIODS = ("120m", "240m")            # 源站原生直采，落 kline_native
NEW_DERIVED_PERIODS = ("480m", "1w", "1mo")      # 二次聚合，落 kline_multi
NEW_PERIODS = NEW_NATIVE_PERIODS + NEW_DERIVED_PERIODS
# 所有可用周期（既有 8 档 + 新增 5 档）。
ALL_PERIODS = ("1s", "30s", "1m", "5m", "15m", "30m", "60m", "1d") + NEW_PERIODS
# 可聚合回补的多周期（既有 4 档 + 8h + 周K + 月K；2h/4h 为原生，靠直采/体检拉取）。
AGG_MULTI_PERIODS = ("5m", "15m", "30m", "60m", "480m", "1w", "1mo")

# Seconds between realtime snapshot captures (drives the "second-level" archive).
SNAPSHOT_INTERVAL = int(os.getenv("FF_SNAPSHOT_INTERVAL", "3"))
# Seconds between minute-kline refreshes.
KLINE_INTERVAL = int(os.getenv("FF_KLINE_INTERVAL", "60"))
# Seconds between news refreshes. v3.2：30 分钟自动搜索一次新闻。
NEWS_INTERVAL = int(os.getenv("FF_NEWS_INTERVAL", "1800"))

HTTP_TIMEOUT = float(os.getenv("FF_HTTP_TIMEOUT", "10"))
HTTP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
