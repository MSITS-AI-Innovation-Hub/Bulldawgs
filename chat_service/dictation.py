"""Presign short-lived English dictation streams without handling audio."""
import os
from uuid import uuid4

import boto3
from botocore.auth import SigV4QueryAuth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import NoCredentialsError

SAMPLE_RATE = 16000
URL_TTL_SECONDS = 60


def dictation_session():
    region = os.environ.get("AWS_REGION", "us-east-1")
    credentials = boto3.Session().get_credentials()
    if credentials is None:
        raise NoCredentialsError()
    request = AWSRequest(
        method="GET",
        url=f"wss://transcribestreaming.{region}.amazonaws.com:8443/stream-transcription-websocket",
        params={
            "language-code": "en-US",
            "media-encoding": "pcm",
            "sample-rate": str(SAMPLE_RATE),
            "session-id": str(uuid4()),
        },
    )
    SigV4QueryAuth(credentials.get_frozen_credentials(), "transcribe", region,
                   expires=URL_TTL_SECONDS).add_auth(request)
    return {"url": request.url, "sampleRate": SAMPLE_RATE}
