from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from botocore.credentials import Credentials

from chat_service import dictation


def test_presigns_only_english_pcm_with_temporary_credentials(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    credentials = Credentials("fake-access", "fake-secret", "fake-session")
    monkeypatch.setattr(dictation.boto3, "Session", lambda: SimpleNamespace(
        get_credentials=lambda: credentials,
    ))
    result = dictation.dictation_session()
    url = urlsplit(result["url"])
    params = {key: values[0] for key, values in parse_qs(url.query).items()}
    assert (url.scheme, url.netloc, url.path) == (
        "wss", "transcribestreaming.us-east-1.amazonaws.com:8443", "/stream-transcription-websocket",
    )
    assert result["sampleRate"] == 16000
    assert params["language-code"] == "en-US"
    assert params["media-encoding"] == "pcm"
    assert params["sample-rate"] == "16000"
    assert params["X-Amz-Expires"] == "60"
    assert params["X-Amz-SignedHeaders"] == "host"
    assert params["X-Amz-Credential"].endswith("/us-east-1/transcribe/aws4_request")
    assert params["X-Amz-Security-Token"] == "fake-session"
    assert len(params["X-Amz-Signature"]) == 64
    assert "fake-secret" not in result["url"]
