from __future__ import annotations

from typing import Any, Optional

import aiohttp

DEFAULT_TIMEOUT = aiohttp.ClientTimeout(total=15)


async def get_json(url: str, *, headers: Optional[dict] = None, timeout: Optional[aiohttp.ClientTimeout] = None) -> Any:
    timeout = timeout or DEFAULT_TIMEOUT
    async with aiohttp.ClientSession(timeout=timeout) as http:
        async with http.get(url, headers=headers) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"GET {url} returned {resp.status}")
            return await resp.json(content_type=None)


async def get_text(url: str, *, headers: Optional[dict] = None, timeout: Optional[aiohttp.ClientTimeout] = None) -> str:
    timeout = timeout or DEFAULT_TIMEOUT
    async with aiohttp.ClientSession(timeout=timeout) as http:
        async with http.get(url, headers=headers) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"GET {url} returned {resp.status}")
            return await resp.text()


async def get_bytes(url: str, *, timeout: Optional[aiohttp.ClientTimeout] = None) -> bytes:
    timeout = timeout or aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(timeout=timeout) as http:
        async with http.get(url) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"GET {url} returned {resp.status}")
            return await resp.read()


async def post_json(url: str, payload: dict, *, headers: Optional[dict] = None) -> Any:
    async with aiohttp.ClientSession(timeout=DEFAULT_TIMEOUT) as http:
        async with http.post(url, json=payload, headers=headers) as resp:
            data = await resp.json(content_type=None)
            if resp.status >= 400:
                raise RuntimeError(f"POST {url} returned {resp.status}: {data}")
            return data


async def post_bytes(url: str, body: bytes, *, headers: Optional[dict] = None) -> Any:
    async with aiohttp.ClientSession(timeout=DEFAULT_TIMEOUT) as http:
        async with http.post(url, data=body, headers=headers) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"POST {url} returned {resp.status}")
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype:
                return await resp.json(content_type=None)
            return await resp.text()
