"""Per-user run storage in S3."""
import datetime
import json
import re
import uuid

from runbook_service.errors import RunbookError

PREFIX = "runbooks/dev"
RUN_ID = re.compile(r"^\d{8}T\d{6}-[0-9a-f]{6}$")
SUB = re.compile(r"^[0-9a-f-]{36}$")
NAME = re.compile(r"^(v\d{4}-[0-9a-f]{6}/)?[a-z]+\.[a-z]+$")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
STALE_SECONDS = 600  # Running longer than this is reported as failed.


def version_folder(number):
    """A fresh folder name for a saved version, such as "v0002-1a2b3c/"."""
    return f"v{number:04d}-{uuid.uuid4().hex[:6]}/"


def new_run_id(now=None):
    """A sortable run id such as 20261120T143000-1a2b3c."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y%m%dT%H%M%S-") + uuid.uuid4().hex[:6]


class S3Store:
    """Reads and writes one user's runs."""

    def __init__(self, s3, bucket, prefix=PREFIX):
        self.s3, self.bucket, self.prefix = s3, bucket, prefix

    def key(self, sub, run_id, name):
        """The object key for one file of a run; raises RunbookError 400/404 on a bad id."""
        if not isinstance(sub, str) or not SUB.match(sub):
            raise RunbookError(401, "UNAUTHORIZED", "A valid sign-in is required.")
        if not isinstance(run_id, str) or not RUN_ID.match(run_id):
            raise RunbookError(400, "INVALID_RUN_ID", "Send the run id returned by the draft request.")
        if not NAME.match(name):
            raise ValueError(f"bad run file name {name!r}")
        return f"{self.prefix}/{sub}/{run_id}/{name}"

    def put(self, sub, run_id, name, body, content_type="application/json"):
        """Write one file. body: str, bytes, or a dict/list saved as json."""
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.s3.put_object(Bucket=self.bucket, Key=self.key(sub, run_id, name), Body=body,
                           ContentType=content_type, ServerSideEncryption="AES256")

    def get_json(self, sub, run_id, name):
        """Read one json file, or None when it does not exist."""
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=self.key(sub, run_id, name))
        except self.s3.exceptions.NoSuchKey:
            return None
        with obj["Body"] as body:
            return json.loads(body.read().decode("utf-8"))

    def get_text(self, sub, run_id, name):
        """Read one text file."""
        obj = self.s3.get_object(Bucket=self.bucket, Key=self.key(sub, run_id, name))
        with obj["Body"] as body:
            return body.read().decode("utf-8")

    def download_url(self, sub, run_id, folder="", version=1, seconds=900):
        """A presigned link to one version's Word file, valid for `seconds` (15 minutes by default)."""
        return self.s3.generate_presigned_url(
            "get_object", ExpiresIn=seconds,
            Params={"Bucket": self.bucket, "Key": self.key(sub, run_id, folder + "runbook.docx"),
                    "ResponseContentType": DOCX,
                    "ResponseContentDisposition": f'attachment; filename="runbook-{run_id}-v{version}.docx"'})
