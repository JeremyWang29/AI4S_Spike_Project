from django.db import transaction

from config.errors import BusinessError
from modules.core import fingerprint
from modules.identity.authorization import require_project
from modules.identity.services import audit
from modules.projects.validation import bounded_json, invalid, text
from .facets import proposal_for
from .models import SearchFacetDecisionVersion


USES = ("core", "expansion", "screening", "deferred", "not_in_scope")


def payload(decision):
    return {"id": decision.pk, "version": decision.version, "proposal_id": decision.proposal_id,
            "confirmed_at": decision.created_at.isoformat(), **decision.content}


def current_decision(user, project_id):
    project = require_project(user, project_id)
    decision = SearchFacetDecisionVersion.objects.filter(project_id=project.pk).order_by("-version").first()
    if not decision:
        return None
    result = payload(decision)
    context = range_facet_context(project, project.constraints.order_by("-version").first())
    if context:
        result["items"] = context["items"]
    return result


def range_facet_context(project, scope):
    decision = SearchFacetDecisionVersion.objects.filter(project_id=project.pk).order_by("-version").first()
    if not decision or not scope:
        return None
    proposal = proposal_for(project, scope)
    visible_graph = {str(row["id"]) for row in proposal["graph_candidates"]}
    items = [item for item in decision.content["items"]
             if item["source"].get("source") != "graph" or str(item["source"]["id"]) in visible_graph]
    return {
        "ref": {"id": decision.pk, "version": decision.version, "fingerprint": decision.request_hash},
        "applicability": "current" if decision.content.get("basis_fingerprint") == proposal["basis_fingerprint"]
                         else "needs_revalidation",
        "items": items,
        "templates": [{key: domain[key] for key in ("template_id", "template_version", "domain_code")}
                      for domain in decision.content["domains"]],
    }


def selected_domains(proposal, codes):
    candidates = {row["domain_code"]: row for row in proposal["domains"]}
    if (not isinstance(codes, list) or any(not isinstance(code, str) or code not in candidates for code in codes)
            or len(set(codes)) != len(codes)):
        invalid("所选领域不属于当前建议或存在重复")
    return [candidates[code] for code in codes]


def confirmed_items(proposal, domains, rows, bulk_ids=None):
    if not isinstance(rows, list) or not rows or len(rows) > 200:
        invalid("请提交有效的分面列表")
    suggestions = {}
    for domain in domains:
        for facet in domain["facets"]:
            suggestions[f'{domain["domain_code"]}:{facet["key"]}'] = facet
    for edge in proposal["graph_candidates"]:
        suggestions[f'graph:{edge["id"]}'] = edge
    seen = set()
    result = []
    for row in rows:
        if not isinstance(row, dict) or row.get("use") not in USES:
            invalid("请逐项确认用途")
        source_key = text(row.get("source_key", ""), "分面来源", 200, required=False)
        if source_key and (source_key not in suggestions or source_key in seen):
            invalid("建议分面不属于当前选择或存在重复")
        if source_key:
            seen.add(source_key)
        is_object = row.get("is_core_object", False)
        if type(is_object) is not bool or (is_object and row["use"] != "core"):
            invalid("核心研究对象的用途必须为核心")
        result.append({
            "label": text(row.get("label"), "分面名称", 240),
            "use": row["use"], "is_core_object": is_object,
            "reason": text(row.get("reason", ""), "决定理由", 500, required=False),
            "source_key": source_key,
            "source": suggestions[source_key] if source_key else {"source": "user"},
        })
    if bulk_ids is not None:
        if (not isinstance(bulk_ids, list) or not bulk_ids or any(not isinstance(k, str) for k in bulk_ids)
                or len(set(bulk_ids)) != len(bulk_ids) or set(bulk_ids) != seen or len(result) != len(seen)):
            invalid("批量确认必须与已选分面一致")
        for item in result:
            source = item["source"]
            if (item["use"] not in ("expansion", "screening", "deferred", "not_in_scope")
                    or source.get("source") != "template" or source.get("key") == "object"
                    or source.get("relation") == "population" or item["label"] != source["label"]
                    or any(other.get("label", other.get("term")) == item["label"]
                           and other["relation"] != source["relation"] for other in suggestions.values())):
                invalid("核心、改名或待核查分面须单独确认")
        return result
    if not any(row["is_core_object"] for row in result):
        invalid("至少确认一个核心研究对象")
    if seen != set(suggestions):
        invalid("每个所选领域的建议分面及图谱候选均需明确用途")
    return result


@transaction.atomic
def save_decision(user, project_id, data, key):
    project = require_project(user, project_id, operation="write", lock=True)
    if not isinstance(data, dict):
        invalid("分面决定必须是对象")
    bounded_json(data)
    text(key, "Idempotency-Key", 160)
    request_hash = fingerprint(data)
    history = SearchFacetDecisionVersion.objects.filter(project_id=project.pk)
    previous = history.filter(actor=user, idempotency_key=key).first()
    if previous:
        if previous.request_hash != request_hash:
            raise BusinessError("IDEMPOTENCY_CONFLICT", "同一提交已用于不同分面决定", status=409)
        return payload(previous), True
    latest = history.order_by("-version").first()
    version = latest.version if latest else 0
    scope = project.constraints.order_by("-version").first()
    if scope is None:
        raise BusinessError("FACET_PROPOSAL_MISSING", "请先保存项目信息", status=409)
    proposal = proposal_for(project, scope)
    if (type(data.get("expected_revision")) is not int or data["expected_revision"] != project.revision
            or type(data.get("expected_decision_version")) is not int or data["expected_decision_version"] != version
            or data.get("input_fingerprint") != proposal["input_fingerprint"]):
        raise BusinessError("FACET_INPUT_CHANGED", "项目、建议或决定版本已变更，请刷新后重新确认", status=409)
    domains = selected_domains(proposal, data.get("domain_codes"))
    if "bulk_ids" in data:
        if not isinstance(data["bulk_ids"], list):
            invalid("请提供已选分面编号")
        items = confirmed_items(proposal, domains, data.get("items"), data["bulk_ids"])
        if latest:
            if latest.content.get("basis_fingerprint") != proposal["basis_fingerprint"]:
                raise BusinessError("FACET_INPUT_CHANGED", "请先复核原有分面", status=409)
            existing = latest.content["items"]
            if any(row["source_key"] in data["bulk_ids"] for row in existing):
                invalid("已确认分面请单独修改")
            items = existing + items
            domains = list({row["domain_code"]: row for row in latest.content["domains"] + domains}.values())
    else:
        items = confirmed_items(proposal, domains, data.get("items"))
    from modules.projects.draft_scope import current, carry_forward
    previous_confirmation = current(project, scope)
    decision = SearchFacetDecisionVersion.objects.create(
        proposal_id=proposal["id"], project_id=project.pk, version=version + 1, actor=user,
        idempotency_key=key, request_hash=request_hash,
        content={"domains": domains, "items": items, "project_revision": project.revision,
                 "input_fingerprint": proposal["input_fingerprint"],
                 "basis_fingerprint": proposal["basis_fingerprint"]})
    carry_forward(project, scope, previous_confirmation)
    audit(user, "facet_decision.confirm", project.pk)
    return payload(decision), False
