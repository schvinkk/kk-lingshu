"""带缓存、限速与来源记录的 HTTP 客户端。

科研场景的三条硬要求：
1) 同一份数据只下一次 —— 断网可复跑，结果可复现；
2) 每个数字都能追到 URL + 抓取时间；
3) 对方服务器不被我们打爆 —— 默认按域名限速。
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests

from .config import USER_AGENT, cache_dir

# 每个域名的最小请求间隔（秒），防止把开放数据库打挂
_RATE_LIMIT: Dict[str, float] = {
    "rest.kegg.jp": 0.34,
    "eutils.ncbi.nlm.nih.gov": 0.4,
    "www.ebi.ac.uk": 0.12,
    "pubchem.ncbi.nlm.nih.gov": 0.22,
    "string-db.org": 0.34,
    "maayanlab.cloud": 0.34,
    "api.platform.opentargets.org": 0.34,
    "current.geneontology.org": 0.34,
}
_last_call: Dict[str, float] = {}


class FetchError(RuntimeError):
    """网络抓取失败且无可用缓存。"""


def offline() -> bool:
    return os.environ.get("LINGSHU_OFFLINE", "").strip() not in ("", "0", "false", "False")


@dataclass
class FetchRecord:
    source: str
    url: str
    retrieved_at: str
    from_cache: bool
    n_bytes: int = 0
    note: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "url": self.url,
            "retrieved_at": self.retrieved_at,
            "from_cache": self.from_cache,
            "bytes": self.n_bytes,
            "note": self.note,
        }


@dataclass
class Provenance:
    """一次运行里所有外部数据来源的台账。"""

    items: list = field(default_factory=list)

    def add(self, rec: FetchRecord) -> None:
        self.items.append(rec)

    def extend(self, other: "Provenance") -> None:
        self.items.extend(other.items)

    def to_list(self) -> list:
        seen = set()
        out = []
        for it in self.items:
            key = (it.source, it.url)
            if key in seen:
                continue
            seen.add(key)
            out.append(it.as_dict())
        return out

    def clear(self) -> None:
        self.items.clear()


PROV = Provenance()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S%z")


def _key(url: str, params: Optional[dict], body: Optional[dict], files: Optional[dict] = None) -> str:
    raw = url
    if params:
        raw += "?" + urlencode(sorted(params.items()), doseq=True)
    if body:
        raw += "#" + json.dumps(body, sort_keys=True, default=str)
    if files:
        raw += "@" + json.dumps({k: str(v) for k, v in sorted(files.items())}, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _throttle(url: str) -> None:
    from urllib.parse import urlparse

    host = urlparse(url).netloc
    gap = _RATE_LIMIT.get(host, 0.15)
    last = _last_call.get(host, 0.0)
    wait = gap - (time.time() - last)
    if wait > 0:
        time.sleep(wait)
    _last_call[host] = time.time()


def fetch(
    url: str,
    *,
    source: str,
    params: Optional[dict] = None,
    json_body: Optional[dict] = None,
    method: str = "GET",
    form: Optional[dict] = None,
    files: Optional[dict] = None,
    binary: bool = False,
    timeout: int = 90,
    retries: int = 3,
    refresh: bool = False,
    cache: bool = True,
    note: str = "",
) -> Any:
    """抓取 URL（带磁盘缓存 + 重试 + 限速 + 来源登记）。

    返回 ``bytes``（binary=True）或 ``str``。
    """
    key = _key(url, params, form or json_body, files=files)
    cdir = cache_dir()
    fpath: Path = cdir / key[:2] / f"{key}.bin"
    mpath: Path = cdir / key[:2] / f"{key}.json"
    fpath.parent.mkdir(parents=True, exist_ok=True)

    if cache and fpath.exists() and not refresh:
        meta = {}
        if mpath.exists():
            try:
                meta = json.loads(mpath.read_text("utf-8"))
            except Exception:
                meta = {}
        PROV.add(
            FetchRecord(
                source=source,
                url=url,
                retrieved_at=meta.get("retrieved_at", "cached"),
                from_cache=True,
                n_bytes=fpath.stat().st_size,
                note=note,
            )
        )
        data = fpath.read_bytes()
        return data if binary else data.decode("utf-8", errors="replace")

    if offline():
        raise FetchError(
            f"离线模式且无缓存：{url}\n  提示：先联网运行一次生成缓存，或设置 LINGSHU_HOME 指向已有缓存目录。"
        )

    headers = {"User-Agent": USER_AGENT}
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            _throttle(url)
            if method.upper() == "POST":
                resp = requests.post(
                    url,
                    data=form,
                    json=json_body,
                    headers=headers,
                    timeout=timeout,
                    # 有些服务（如 Enrichr 的 addList）只接受 multipart 表单，
                    # 传 {"list": (None, "a\nb")} 这种无文件名的字段即可
                    files={k: (None, str(v)) for k, v in files.items()} if files else None,
                )
            else:
                resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise FetchError(f"HTTP {resp.status_code} from {url}")
            resp.raise_for_status()
            payload = resp.content  # requests 已自动解压 content-encoding
            if cache:
                fpath.write_bytes(payload)
                mpath.write_text(
                    json.dumps(
                        {"url": url, "retrieved_at": _now(), "source": source}, ensure_ascii=False
                    ),
                    "utf-8",
                )
            PROV.add(
                FetchRecord(
                    source=source,
                    url=url,
                    retrieved_at=_now(),
                    from_cache=False,
                    n_bytes=len(payload),
                    note=note,
                )
            )
            return payload if binary else payload.decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001 - 需要吞掉网络异常以便重试
            last_err = exc
            time.sleep(0.8 * (attempt + 1))
    raise FetchError(f"抓取失败：{url}\n  原因：{last_err}")


def fetch_json(url: str, *, source: str, params: Optional[dict] = None, **kw) -> dict:
    text = fetch(url, source=source, params=params, **kw)
    return json.loads(text)
