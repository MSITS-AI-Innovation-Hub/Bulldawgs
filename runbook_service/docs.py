"""Runbook records and version history in DynamoDB."""
from runbook_service.errors import RunbookError

STATUS_LABELS = {"draft": "Draft", "reviewed": "Reviewed", "final": "Final"}


def _s(value):
    return {"S": str(value)}


def _n(value):
    return {"N": str(int(value))}


def _plain(item):
    """A DynamoDB item as a plain dict (strings, ints, lists of strings)."""
    out = {}
    for k, v in item.items():
        if "S" in v:
            out[k] = v["S"]
        elif "N" in v:
            out[k] = int(v["N"])
        elif "L" in v:
            out[k] = [x.get("S", "") for x in v["L"]]
        elif "NULL" in v:
            out[k] = None
    return out


def _version_item(sub, run_id, v):
    item = {"pk": _s(f"user#{sub}"), "sk": _s(f"run#{run_id}#v#{v['version']:04d}"), "version": _n(v["version"]),
            "folder": _s(v["folder"]), "saved": _s(v["saved"]), "saved_by": _s(v["saved_by"]),
            "review_status": _s(v["review_status"]), "changes": {"L": [_s(c) for c in v["changes"]]},
            "note": _s(v.get("note", ""))}
    return item


class DocsTable:
    """Reads and writes one user's runbook records."""

    def __init__(self, client, table):
        self.client, self.table = client, table

    def create(self, sub, run_id, meta, version):
        """Record a newly generated runbook and its version 1 (no-op if already recorded)."""
        run = {"pk": _s(f"user#{sub}"), "sk": _s(f"run#{run_id}"), "run_id": _s(run_id), "title": _s(meta["title"]),
               "division": _s(meta["division"]), "process": _s(meta["process"]), "created": _s(meta["created"]),
               "current_version": _n(1), "review_status": _s(version["review_status"]),
               "updated": _s(version["saved"]), "updated_by": _s(version["saved_by"])}
        try:
            self.client.transact_write_items(TransactItems=[
                {"Put": {"TableName": self.table, "Item": run, "ConditionExpression": "attribute_not_exists(sk)"}},
                {"Put": {"TableName": self.table, "Item": _version_item(sub, run_id, version),
                         "ConditionExpression": "attribute_not_exists(sk)"}}])
        except self.client.exceptions.TransactionCanceledException:
            pass  # Already recorded.

    def get(self, sub, run_id):
        """The runbook record, or None."""
        item = self.client.get_item(TableName=self.table, Key={"pk": _s(f"user#{sub}"), "sk": _s(f"run#{run_id}")},
                                    ConsistentRead=True).get("Item")
        return _plain(item) if item else None

    def version(self, sub, run_id, number):
        """One version record, or None."""
        item = self.client.get_item(TableName=self.table,
                                    Key={"pk": _s(f"user#{sub}"), "sk": _s(f"run#{run_id}#v#{int(number):04d}")},
                                    ConsistentRead=True).get("Item")
        return _plain(item) if item else None

    def _query(self, sub, prefix):
        items, start = [], None
        while True:
            args = {"TableName": self.table, "KeyConditionExpression": "pk = :pk AND begins_with(sk, :sk)",
                    "ExpressionAttributeValues": {":pk": _s(f"user#{sub}"), ":sk": _s(prefix)}}
            if start:
                args["ExclusiveStartKey"] = start
            page = self.client.query(**args)
            items += [_plain(i) for i in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                return items

    def list(self, sub):
        """The user's runbooks, newest change first."""
        runs = [i for i in self._query(sub, "run#") if "#v#" not in i["sk"]]
        return sorted(runs, key=lambda r: r["updated"], reverse=True)

    def history(self, sub, run_id):
        """Every version of one runbook, oldest first."""
        return sorted(self._query(sub, f"run#{run_id}#v#"), key=lambda v: v["version"])

    def save(self, sub, run_id, base_version, version):
        """Move the runbook to a new version, only if it is still at base_version."""
        try:
            self.client.transact_write_items(TransactItems=[
                {"Update": {"TableName": self.table, "Key": {"pk": _s(f"user#{sub}"), "sk": _s(f"run#{run_id}")},
                            "UpdateExpression": "SET current_version = :new, review_status = :st, updated = :t, "
                                                "updated_by = :by",
                            "ConditionExpression": "current_version = :base",
                            "ExpressionAttributeValues": {":new": _n(version["version"]), ":base": _n(base_version),
                                                          ":st": _s(version["review_status"]), ":t": _s(version["saved"]),
                                                          ":by": _s(version["saved_by"])}}},
                {"Put": {"TableName": self.table, "Item": _version_item(sub, run_id, version),
                         "ConditionExpression": "attribute_not_exists(sk)"}}])
        except self.client.exceptions.TransactionCanceledException:
            raise RunbookError(409, "VERSION_CONFLICT", "This runbook was saved again since this copy was opened. "
                                                        "Reload the latest version and make the change again.")
