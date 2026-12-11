"""Persistent spend and call limits for model and guardrail use."""
import json
import logging
import threading
from pathlib import Path

log = logging.getLogger("runbook_service")

# Local session limits.
LIMITS = {"usd": 20.00, "model_calls": 200, "guardrail_calls": 1500}
# USD per million tokens, with a margin over list price.
PRICE_IN, PRICE_OUT = 3.30, 16.50


class BudgetExceeded(Exception):
    """Raised before a call that would pass a limit."""


class Meter:
    """Counts calls and spend in a json file."""

    def __init__(self, path, limits=None):
        self.path, self.limits = Path(path), dict(limits or LIMITS)
        self.lock = threading.Lock()
        self.state = {"model_calls": 0, "guardrail_calls": 0, "input_tokens": 0, "output_tokens": 0}
        if self.path.exists():
            self.state.update(json.loads(self.path.read_text()))

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=1))

    def _usd(self):
        return round(self.state["input_tokens"] / 1e6 * PRICE_IN + self.state["output_tokens"] / 1e6 * PRICE_OUT, 4)

    def reserve_model(self):
        """Count one model call, or refuse it."""
        with self.lock:
            if self.state["model_calls"] >= self.limits["model_calls"]:
                raise BudgetExceeded(f"model call limit {self.limits['model_calls']} reached")
            if self._usd() >= self.limits["usd"]:
                raise BudgetExceeded(f"spend limit USD {self.limits['usd']:.2f} reached")
            self.state["model_calls"] += 1
            self._save()

    def record_model(self, input_tokens, output_tokens):
        """Add one call's token usage."""
        with self.lock:
            self.state["input_tokens"] += int(input_tokens)
            self.state["output_tokens"] += int(output_tokens)
            self._save()
        log.info("[BUDGET] call used %s in / %s out, total USD %.4f", input_tokens, output_tokens, self._usd())

    def reserve_guardrail(self):
        """Count one guardrail call, or refuse it."""
        with self.lock:
            if self.state["guardrail_calls"] >= self.limits["guardrail_calls"]:
                raise BudgetExceeded(f"guardrail call limit {self.limits['guardrail_calls']} reached")
            self.state["guardrail_calls"] += 1
            self._save()

    def totals(self):
        """Current totals."""
        return {**self.state, "usd": self._usd()}


# Deployed limits: monthly total and daily per user.
CLOUD_LIMITS = {"usd": 50.00, "model_calls": 2000, "guardrail_calls": 15000}
USER_LIMITS = {"draft": 10, "turn": 60, "save": 200}


class DynamoMeter:
    """Counts calls and spend in a DynamoDB table, safe when many Lambdas run at once."""

    def __init__(self, client, table, limits=None, user_limits=None, now=None):
        import datetime
        self.client, self.table = client, table
        self.limits, self.user_limits = dict(limits or CLOUD_LIMITS), dict(user_limits or USER_LIMITS)
        self._now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))

    def _month(self):
        return "month#" + self._now().strftime("%Y-%m")

    def _add(self, pk, counter, amount, ceiling, extra_condition="", values=None, expires_days=40):
        """ADD amount to counter on item pk while the counter is below ceiling; False when refused."""
        names = {"#c": counter}
        vals = {":n": {"N": str(amount)}, ":max": {"N": str(ceiling)},
                ":exp": {"N": str(int(self._now().timestamp()) + expires_days * 86400)}}
        vals.update(values or {})
        cond = "(attribute_not_exists(#c) OR #c < :max)" + extra_condition
        try:
            self.client.update_item(TableName=self.table, Key={"pk": {"S": pk}},
                                    UpdateExpression="ADD #c :n SET expires = if_not_exists(expires, :exp)",
                                    ConditionExpression=cond, ExpressionAttributeNames=names,
                                    ExpressionAttributeValues=vals)
            return True
        except self.client.exceptions.ConditionalCheckFailedException:
            return False

    def reserve_model(self):
        """Count one model call for the month, or refuse it when the call or spend limit is reached."""
        usd_micro = int(self.limits["usd"] * 1e6)
        ok = self._add(self._month(), "model_calls", 1, self.limits["model_calls"],
                       " AND (attribute_not_exists(usd_micro) OR usd_micro < :usd)", {":usd": {"N": str(usd_micro)}})
        if not ok:
            raise BudgetExceeded("the monthly model call or spend limit is reached")

    def record_model(self, input_tokens, output_tokens):
        """Add one call's tokens and its cost in micro-dollars to the month."""
        cost = int(round(int(input_tokens) * PRICE_IN + int(output_tokens) * PRICE_OUT))  # micro-USD
        self.client.update_item(TableName=self.table, Key={"pk": {"S": self._month()}},
                                UpdateExpression="ADD input_tokens :i, output_tokens :o, usd_micro :u",
                                ExpressionAttributeValues={":i": {"N": str(int(input_tokens))},
                                                           ":o": {"N": str(int(output_tokens))}, ":u": {"N": str(cost)}})

    def reserve_guardrail(self):
        """Count one guardrail call for the month, or refuse it at the limit."""
        if not self._add(self._month(), "guardrail_calls", 1, self.limits["guardrail_calls"]):
            raise BudgetExceeded("the monthly guardrail call limit is reached")

    def reserve_user(self, sub, kind):
        """Count one request of a kind ("draft" or "turn") for a user today, or refuse it."""
        pk = f"user#{sub}#" + self._now().strftime("%Y-%m-%d")
        if not self._add(pk, kind, 1, self.user_limits[kind], expires_days=2):
            raise BudgetExceeded(f"the daily limit of {self.user_limits[kind]} {kind} requests is reached")

    def totals(self):
        """This month's counters: dict of counts, tokens and usd."""
        item = self.client.get_item(TableName=self.table, Key={"pk": {"S": self._month()}}).get("Item", {})
        out = {k: int(item[k]["N"]) for k in ("model_calls", "guardrail_calls", "input_tokens", "output_tokens", "usd_micro")
               if k in item}
        out["usd"] = round(out.pop("usd_micro", 0) / 1e6, 4)
        return out
