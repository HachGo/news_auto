"""LLM 调用层：Gemini（OpenAI 兼容接口）。

免费额度按「项目 × 模型」计算，分每分钟与每天两种上限，所以这里统一做三件事：
请求之间留间隔；遇到每分钟限流就等待后重试；当天额度用完就换 LLM_MODELS 里的下一个模型。
"""

import json
import os
import re
import sys
import threading
import time

LLM_BASE_URL = os.environ.get("LLM_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai/"
# 按顺序使用：前一个当天额度用完或不可用时换下一个
LLM_MODELS = [m.strip() for m in (os.environ.get("LLM_MODELS")
              or "gemini-3.5-flash-lite,gemini-3.8-flash").split(",") if m.strip()]
LLM_MIN_INTERVAL = float(os.environ.get("LLM_MIN_INTERVAL") or 6.5)  # 两次请求的最小间隔（秒）
THINKING_HEADROOM = 8000  # Gemini 3 不能关闭思考，思考也占 max_tokens，额外留出余量
COOLDOWN = 300            # 模型过载或超时后，这段时间内（秒）优先用其他模型
SYSTEM_PROMPT = (
    "严格按用户给出的 JSON 结构回复：最外层必须是 JSON 对象，保留最外层的键，不要只返回数组。"
    "只能使用输入中给出的事实；输入没有写明的目的、动机、影响和背景一律不写，内容少就写短，一句话也可以。"
    "回复会直接发布给读者：不要提到“输入”“原文”或信息不足，也不要说明哪些内容没有给出。"
)
MAX_RATE_WAITS = 2        # 同一模型遇到每分钟限流时最多等待几次

class LLMExhausted(RuntimeError):
    """所有模型的当日额度都已用完，重试没有意义。"""


_lock = threading.Lock()
_next_slot = 0.0
_cooling = {}  # 模型 → 冷却结束时间（monotonic）
_exhausted = set()  # 本次运行中当天额度已用完或不可用的模型


def build_llm_client():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("[warn] GEMINI_API_KEY 未设置，跳过 LLM，使用 RSS 原始摘要", file=sys.stderr)
        return None
    try:
        from openai import OpenAI
        # 重试由 chat_json 负责；SDK 自带的重试会额外消耗每日次数
        return OpenAI(api_key=api_key, base_url=LLM_BASE_URL, max_retries=0)
    except Exception as exc:
        print(f"[warn] 初始化 LLM 客户端失败: {exc}", file=sys.stderr)
        return None


def _pace():
    """为本次请求预留时间点；多线程调用时依次错开。"""
    global _next_slot
    if LLM_MIN_INTERVAL <= 0:
        return
    with _lock:
        now = time.monotonic()
        slot = max(now, _next_slot)
        _next_slot = slot + LLM_MIN_INTERVAL
    if slot > now:
        time.sleep(slot - now)


def _retry_delay(message):
    """从 429 正文读取建议等待秒数；没有时等 30 秒，最多 65 秒。"""
    match = re.search(r"retryDelay\W+(\d+(?:\.\d+)?)s", message) or re.search(r"retry in (\d+(?:\.\d+)?)s", message)
    return min(float(match.group(1)) + 1, 65) if match else 30


def strip_fence(content):
    """去掉模型偶尔包在 JSON 外面的 ``` 代码块标记。"""
    if not isinstance(content, str):
        return content
    match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", content, re.S)
    return match.group(1) if match else content


def _wrap_array(content, prompt):
    """模型只返回数组时，用 prompt 中示例结构的最外层键补回对象。"""
    if not isinstance(content, str) or not content.lstrip().startswith("["):
        return content
    match = re.search(r'\{\s*"(\w+)":\s*\[', prompt)
    try:
        return json.dumps({match.group(1): json.loads(content)}, ensure_ascii=False) if match else content
    except ValueError:
        return content


def chat_json(client, prompt, max_tokens, timeout=120, effort="low"):
    """发送一次 JSON 请求，返回回复正文；所有模型都不可用时抛出最后一个异常。"""
    last = None
    now = time.monotonic()
    for model in sorted(LLM_MODELS, key=lambda name: _cooling.get(name, 0) > now):
        waits = 0
        while model not in _exhausted:
            _pace()
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
                    response_format={"type": "json_object"},
                    reasoning_effort=effort,
                    max_tokens=max_tokens + THINKING_HEADROOM,
                    timeout=timeout,
                )
                return _wrap_array(strip_fence(resp.choices[0].message.content), prompt)
            except Exception as exc:
                last = exc
                status, message = getattr(exc, "status_code", None), str(exc)
                if status == 429 and "PerDay" not in message and waits < MAX_RATE_WAITS:
                    waits += 1
                    delay = _retry_delay(message)
                    print(f"[info] {model} 触发每分钟限流，{delay:.0f} 秒后重试", file=sys.stderr)
                    time.sleep(delay)
                    continue
                if status in (404, 429):
                    _exhausted.add(model)
                    print(f"[warn] {model} 额度用完或不可用，本次运行不再使用: {message[:200]}", file=sys.stderr)
                elif status is None or status >= 500:  # 没有状态码的是超时或连接失败
                    _cooling[model] = time.monotonic() + COOLDOWN
                    print(f"[warn] {model} 暂时不可用（{status or type(exc).__name__}），换下一个模型", file=sys.stderr)
                else:
                    raise
                break
    if all(model in _exhausted for model in LLM_MODELS):
        raise LLMExhausted("所有 LLM 模型的当日额度都已用完") from last
    raise last
