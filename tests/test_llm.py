from types import SimpleNamespace

import pytest

import llm


class ApiError(Exception):
    def __init__(self, status, message=""):
        super().__init__(message)
        self.status_code = status


class FakeClient:
    """按顺序返回预设结果，并记录每次请求的参数。"""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=outcome))])

    @property
    def models(self):
        return [call["model"] for call in self.calls]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    sleeps = []
    monkeypatch.setattr(llm, "LLM_MODELS", ["a", "b"])
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    return sleeps


def test_daily_quota_switches_model_for_the_rest_of_the_run():
    client = FakeClient(ApiError(429, "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"), "{}", "{}")
    assert llm.chat_json(client, "x", 100) == "{}"
    llm.chat_json(client, "x", 100)
    assert client.models == ["a", "b", "b"]


def test_minute_limit_waits_and_retries_same_model(setup):
    client = FakeClient(ApiError(429, "PerMinute 'retryDelay': '12s'"), "{}")
    llm.chat_json(client, "x", 100)
    assert client.models == ["a", "a"]
    assert setup == [13]


@pytest.mark.parametrize("error", [ApiError(503), TimeoutError("timed out")])
def test_overloaded_model_cools_down_then_returns(monkeypatch, error):
    clock = [1000.0]
    monkeypatch.setattr(llm.time, "monotonic", lambda: clock[0])
    client = FakeClient(error, "{}", "{}", "{}")
    llm.chat_json(client, "x", 100)
    llm.chat_json(client, "x", 100)
    clock[0] += llm.COOLDOWN + 1
    llm.chat_json(client, "x", 100)
    assert client.models == ["a", "b", "b", "a"]


def test_cooling_models_are_still_tried_when_nothing_else_is_left():
    client = FakeClient(ApiError(503), ApiError(503), "{}")
    with pytest.raises(ApiError):
        llm.chat_json(client, "x", 100)
    assert llm.chat_json(client, "x", 100) == "{}"


def test_bare_array_gets_its_outer_key_back():
    prompt = '返回 JSON：{"items": [{"index": 编号}, ...]}'
    assert llm.chat_json(FakeClient('[{"index": 0}]'), prompt, 100) == '{"items": [{"index": 0}]}'


def test_all_exhausted_raises_and_stops_calling():
    client = FakeClient(ApiError(429, "PerDay"), ApiError(429, "PerDay"))
    for _ in range(2):
        with pytest.raises(llm.LLMExhausted):
            llm.chat_json(client, "x", 100)
    assert len(client.calls) == 2


def test_bad_request_is_not_hidden():
    with pytest.raises(ApiError):
        llm.chat_json(FakeClient(ApiError(400, "bad")), "x", 100)


def test_strips_code_fence():
    assert llm.chat_json(FakeClient('```json\n{"a": 1}\n```'), "x", 100) == '{"a": 1}'


def test_pacing_spaces_requests(monkeypatch, setup):
    monkeypatch.setattr(llm, "LLM_MIN_INTERVAL", 5)
    monkeypatch.setattr(llm, "_next_slot", 0.0)
    monkeypatch.setattr(llm.time, "monotonic", lambda: 100.0)
    for _ in range(3):
        llm._pace()
    assert setup == [5, 10]


def test_client_requires_gemini_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert llm.build_llm_client() is None
