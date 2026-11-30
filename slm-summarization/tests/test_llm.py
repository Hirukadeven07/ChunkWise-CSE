import pytest

from cse_summarize.config import load_config
from cse_summarize.llm import LLMError, OllamaLLM
from test_config import DEFAULT


def client_with_replies(monkeypatch, replies):
    """An OllamaLLM whose HTTP requests return the given replies in turn (an exception is raised)."""
    llm = OllamaLLM(load_config(DEFAULT))
    calls = []

    def fake_request(method, path, body=None):
        calls.append((method, path, body))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "_request", fake_request)
    return llm, calls


def test_valid_json_reply_is_parsed_and_settings_are_sent(monkeypatch):
    llm, calls = client_with_replies(monkeypatch, [{"message": {"content": '{"summary": "Fine.", "pages": [3]}'}}])
    answer = llm.ask_json("prompt", {"type": "object"})
    assert answer.data == {"summary": "Fine.", "pages": [3]} and answer.attempts == 1
    body = calls[0][2]
    assert body["model"] == "qwen3:4b-instruct" and body["format"] == {"type": "object"}
    assert body["options"]["temperature"] == 0.1 and body["stream"] is False


def test_broken_json_is_retried_then_accepted(monkeypatch):
    llm, _ = client_with_replies(monkeypatch, [
        {"message": {"content": '{"summary": "cut off'}},
        {"message": {"content": '<think>hmm</think>{"summary": "Ok.", "pages": []}'}},
    ])
    answer = llm.ask_json("prompt", {})
    assert answer.data["summary"] == "Ok." and answer.attempts == 2


def test_gives_up_after_the_retries_with_the_reason(monkeypatch):
    llm, calls = client_with_replies(monkeypatch, [LLMError("timed out")] * 3)
    answer = llm.ask_json("prompt", {})
    assert answer.data is None and "timed out" in answer.error and len(calls) == 3


def test_check_reports_a_missing_model(monkeypatch):
    llm, _ = client_with_replies(monkeypatch, [{"models": [{"name": "gemma:2b", "model": "gemma:2b"}]}])
    with pytest.raises(LLMError, match="ollama pull qwen3:4b-instruct"):
        llm.check()


def test_check_reports_ollama_not_running(monkeypatch):
    llm, _ = client_with_replies(monkeypatch, [LLMError("connection refused")])
    with pytest.raises(LLMError, match="ollama serve"):
        llm.check()
