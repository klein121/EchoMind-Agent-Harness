"""Deterministic failure categories derived from evaluator evidence."""
from typing import Any, Mapping


def analyze_result(result: Any) -> dict[str, Any]:
    """Classify observable failures; hypotheses are explicitly not root causes."""
    if isinstance(result, Mapping):
        metadata = result.get("metadata") or {}
        scores = result.get("scores") or {}
        passed = bool(result.get("passed", False))
        test_id = result.get("test_id", "")
    else:
        metadata = getattr(result, "metadata", {}) or {}
        scores = getattr(result, "scores", {}) or {}
        passed = bool(getattr(result, "passed", False))
        test_id = getattr(result, "test_id", "")

    observed = []
    checks = metadata.get("deterministic_checks") or {}
    if metadata.get("judge_failed"):
        observed.append("judge_error")
    if metadata.get("agent_status") == "blocked":
        observed.append("previous_turn_failed")
    elif metadata.get("agent_status", "success") != "success":
        observed.append("agent_execution_failed")
    if checks.get("primary_agent") is False:
        observed.append("primary_agent_mismatch" if metadata.get("primary_agent") else "primary_agent_missing")
    if checks.get("agent") is False:
        # Keep legacy labels for old reports, where the distinction wasn't recorded.
        observed.append("final_agent_mismatch" if metadata.get("evaluation_schema") == 3 else "routing_mismatch")
    if checks.get("escalated") is False:
        observed.append("escalation_mismatch")
    if checks.get("intent") is False:
        observed.append("intent_mismatch")
    if checks.get("entities") is False:
        observed.append("entity_mismatch")
    if checks.get("facts") is False:
        observed.append("answer_key_points_missed")
    if checks.get("forbidden_phrases") is False:
        observed.append("forbidden_phrase_matched")
    if checks.get("answer_rules") is False:
        observed.append("answer_rule_mismatch")
    if checks.get("exact_answer") is False:
        observed.append("exact_answer_mismatch")
    if checks.get("order_reference") is False:
        observed.append("order_reference_mismatch")
    if checks.get("tool_contract") is False:
        observed.append("tool_contract_mismatch")

    diagnostics = metadata.get("required_tool_diagnostics") or {}
    for name, item in (diagnostics.get("tools") or {}).items():
        status = item.get("status")
        if status in {"not_called", "execution_error", "business_failed", "unknown"}:
            observed.append({
                "not_called": "tool_missing",
                "execution_error": "tool_execution_error",
                "business_failed": "tool_business_failed",
                "unknown": "tool_trace_unknown",
            }[status])
    overall = scores.get("overall")
    if metadata.get("agent_status", "success") == "success" and overall is not None and overall < 0.75:
        observed.append("answer_quality_low")
    if not passed and not observed:
        observed.append("unclassified_failure")

    hypotheses = {
        "previous_turn_failed": ["检查 blocked_by 指向的首个未完成轮次"],
        "primary_agent_missing": ["检查主路由轨迹是否完整"],
        "primary_agent_mismatch": ["核对主路由预期、意图和候选角色可用性"],
        "final_agent_mismatch": ["核对返回角色、降级记录及协作结果"],
        "escalation_mismatch": ["核对人工升级条件和升级标记"],
        "forbidden_phrase_matched": ["结合上下文复核命中短语，排除转述或否定语境"],
        "answer_rule_mismatch": ["根据 failed_answer_rules 核对业务结论、条件及否定语境"],
        "exact_answer_mismatch": ["检查是否只返回指定内容"],
        "order_reference_mismatch": ["检查回答中的订单号是否对应当前订单"],
        "tool_contract_mismatch": ["根据 contract_issues 检查末轮成功调用的参数和返回字段"],
        "entity_mismatch": ["检查是否遗漏跨轮字段或保留已被更正的旧值"],
        "routing_mismatch": ["检查意图到 Agent 的映射及降级路由"],
        "intent_mismatch": ["检查意图标注、识别结果和多轮上下文"],
        "tool_missing": ["检查工具选择提示、角色白名单和工具可用性"],
        "tool_execution_error": ["检查参数校验、超时、MCP 连通性和重试轨迹"],
        "tool_business_failed": ["检查业务前置条件与工具返回状态"],
        "tool_trace_unknown": ["检查轨迹采集及工具是否暴露业务成功标志"],
        "answer_quality_low": ["检查检索证据、上下文和回答生成约束"],
        "answer_key_points_missed": ["核对参考资料、检索证据和答案关键点规则"],
    }
    return {
        "test_id": test_id,
        "passed": passed,
        "observed_failures": list(dict.fromkeys(observed)),
        "root_cause_hypotheses": [h for key in observed for h in hypotheses.get(key, [])],
        "is_root_cause_verified": False,
    }
