"""Shared, conservative checks for tool execution traces."""
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


CONTRACT_ISSUES = frozenset({
    "no_success", "missing_input", "error_code", "payment_channel", "missing_billing_summary",
    "billing_fields", "refund_capability",
})


class LookupExpectation(BaseModel, extra="forbid"):
    error_code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


class BillingExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    payment_channel: list[str] = Field(max_length=8)
    missing_fields: list[Literal["order_id", "amount", "date", "payment_channel"]] = Field(max_length=4)

    @model_validator(mode="after")
    def validate_fields(self):
        if any(not s or len(s) > 64 for s in self.payment_channel):
            raise ValueError("Invalid payment channel")
        if len(self.missing_fields) != len(set(self.missing_fields)):
            raise ValueError("Duplicate missing field")
        if bool(self.payment_channel) == ("payment_channel" in self.missing_fields):
            raise ValueError("Supply channel alternatives exactly when the channel is known")
        return self


class ToolExpectations(BaseModel, extra="forbid"):
    lookup_error_code: LookupExpectation | None = None
    check_billing_fields: BillingExpectation | None = None


def tool_status(call: Any) -> str:
    """Return success, execution_error, business_failed, or unknown."""
    if not isinstance(call, Mapping) or type(call.get("success")) is not bool:
        return "unknown"
    if call["success"] is False:
        return "execution_error"
    result = call.get("result_success")
    if result is False:
        return "business_failed"
    if result is True or result is None:
        return "success"
    return "unknown"


def _contract_issues(name: str, call: Mapping, expected: dict) -> list[str]:
    """Inspect one successful call. Only return field names, never raw values."""
    args = call.get("input")
    if not isinstance(args, Mapping):
        return ["missing_input"]
    if name == "lookup_error_code":
        code = args.get("error_code")
        matches = isinstance(code, str) and code.strip().upper() == expected["error_code"].upper()
        return [] if matches else ["error_code"]

    issues = []
    channel = args.get("payment_channel", "")
    if not isinstance(channel, str) or channel.strip() not in (expected["payment_channel"] or [""]):
        issues.append("payment_channel")
    summary = call.get("billing_summary")
    if not isinstance(summary, Mapping):
        return [*issues, "missing_billing_summary"]
    fields = summary.get("fields")
    keys = {"order_id", "amount", "date", "payment_channel"}
    if (not isinstance(fields, Mapping) or set(fields) != keys
            or any(type(v) is not bool for v in fields.values())
            or {k for k, present in fields.items() if not present} != set(expected["missing_fields"])):
        issues.append("billing_fields")
    if summary.get("can_confirm_refund") is not False:
        issues.append("refund_capability")
    return issues


def diagnose_required_tools(trace: Any, required_tools: Iterable[str],
                            expectations: dict | None = None) -> dict[str, Any]:
    """Check each required tool and retain ordered attempts for diagnosis."""
    available = isinstance(trace, list)
    expectations = expectations or {}
    tools = {}
    for name in required_tools:
        calls = [call for call in (trace if available else [])
                 if isinstance(call, Mapping) and call.get("tool_name") == name]
        attempts = [{"status": tool_status(call),
                     "latency_ms": call.get("latency_ms"),
                     "retry_safe": call.get("retry_safe")}
                    for call in calls]
        if any(item["status"] == "success" for item in attempts):
            status = "success"
        elif not attempts:
            status = "not_called" if available else "unknown"
        elif any(item["status"] == "business_failed" for item in attempts):
            status = "business_failed"
        elif any(item["status"] == "execution_error" for item in attempts):
            status = "execution_error"
        else:
            status = "unknown"
        tools[name] = {"status": status, "attempts": attempts}
        if name in expectations:
            # A successful extra lookup of an obsolete code cannot be hidden by a
            # correct lookup. Failed attempts can still be followed by a retry.
            issues = {issue for call in calls if tool_status(call) == "success"
                      for issue in _contract_issues(name, call, expectations[name])}
            tools[name]["contract_issues"] = sorted(issues) if status == "success" else ["no_success"]
    result = {"trace_status": "available" if available else "unknown", "tools": tools,
              "passed": available and all(item["status"] == "success" for item in tools.values())}
    if expectations:
        result["contract_passed"] = all(not tools[name]["contract_issues"] for name in expectations)
    return result
