from django.db import transaction
from config.errors import BusinessError
from modules.core import fingerprint
from modules.identity.authorization import require_project
from modules.identity.services import audit
from modules.projects.services import confirmed_scope_dto, register_plan_dependencies, plan_applicability, rebuild_projection
from modules.projects.validation import bounded_json, invalid, text
from modules.knowledge.services import formal_concepts_dto, graph_terms_for
from modules.execution.services import append_event
from .models import SearchPlan, SearchBlock, SearchPlanTask, SearchPlanBatch
from .task_questions import task_reviews
from modules.projects.draft_scope import draft_inputs
from .decomposition import load_template, decompose, validate_structure


def plan_inputs(project):
    current = project.constraints.order_by("-version").first()
    if current and current.status == "draft":
        return draft_inputs(project, current)
    scope = confirmed_scope_dto(project)
    return scope, formal_concepts_dto(project.id, scope["id"])


def input_refs(scope, concept):
    refs = {name: {k: dto[k] for k in ("id", "version", "fingerprint")}
            for name, dto in (("scope_ref", scope), ("concept_ref", concept))}
    if scope.get("confirmation"):
        refs["confirmation_id"] = scope["confirmation"]["id"]
    return refs


def mark_plan_needs_revalidation(project_id, plan_id):
    """Applicability is mutable metadata; fixed draft content remains untouched."""
    SearchPlan.objects.filter(project_id=project_id, pk=plan_id).update(applicability="needs_revalidation")


def plan_payload(plan):
    result = {field.name: getattr(plan, field.attname) for field in plan._meta.fields
              if field.name not in ("idempotency_key", "request_hash", "creation_response")}
    for key in ("id", "plan_id", "project_id", "scope_id", "concept_id"):
        if result[key] is not None:
            result[key] = str(result[key])
    result["created_at"] = plan.created_at.isoformat()
    result["applicability"] = plan_applicability(plan.project_id, plan.id)
    from modules.projects.models import Project
    project = Project.objects.get(pk=plan.project_id)
    try:
        scope, concept = plan_inputs(project)
        matches = (scope["id"] == str(plan.scope_id) and scope["fingerprint"] == plan.scope_fingerprint
                   and concept["id"] == (str(plan.concept_id) if plan.concept_id else None)
                   and concept["fingerprint"] == plan.concept_fingerprint
                   and scope.get("confirmation") == plan.input_snapshot.get("scope", {}).get("confirmation"))
    except BusinessError:
        matches = False
    if matches and "graph" in plan.input_snapshot:
        anchors = plan.input_snapshot["anchors"]
        current = graph_terms_for(project.id, anchors)
        def content(rows, anchor):
            return sorted(fingerprint({k: v for k, v in row.items() if k not in ("id", "graph_version")})
                          for row in rows if row["parent_keyword"] == anchor)
        result["changed_graph_anchors"] = [a for a in anchors if content(current, a) != content(plan.input_snapshot["graph"], a)]
        previous = plan.input_snapshot["graph"]
        result["graph_differences"] = []
        for anchor in result["changed_graph_anchors"]:
            old = {r["term"]: r for r in previous if r["parent_keyword"] == anchor}
            new = {r["term"]: r for r in current if r["parent_keyword"] == anchor}
            revised = [w for w in old.keys() & new.keys() if content([old[w]], anchor) != content([new[w]], anchor)]
            result["graph_differences"].append({"anchor": anchor, "added": sorted(new.keys()-old.keys()),
                                                "removed": sorted(old.keys()-new.keys()), "revised": sorted(revised)})
        matches = not result["changed_graph_anchors"]
    if matches and not project.external_processing_allowed:
        matches = not any(ref.get("origin") == "model" for refs in
                          SearchBlock.objects.filter(plan=plan).values_list("term_refs", flat=True) for ref in refs)
    if not matches:
        result["applicability"] = "needs_revalidation"
    for key, model in (("blocks", SearchBlock), ("tasks", SearchPlanTask), ("batches", SearchPlanBatch)):
        result[key] = [{**{f.name: getattr(child, f.attname) for f in model._meta.fields if f.name not in ("id", "plan")},
                        "plan_id": str(plan.plan_id), "version": plan.version} for child in model.objects.filter(plan=plan).order_by("pk")]
    result["task_reviews"] = task_reviews(plan, result["tasks"], result["applicability"], result["blocks"])
    return result


def read_plan(user, plan_id):
    plan = SearchPlan.objects.filter(pk=plan_id).first()
    if not plan: raise BusinessError("PLAN_NOT_FOUND", "方案不存在或无权访问", status=404)
    require_project(user, plan.project_id)
    return plan_payload(plan)


def list_plans(user, project_id):
    project = require_project(user, project_id)
    try:
        inputs, blocker = input_refs(*plan_inputs(project)), None
    except BusinessError as exc:
        inputs, blocker = None, {"code": exc.code, "message": exc.message, "recovery": exc.recovery}
    plans = SearchPlan.objects.filter(project_id=project.id).order_by("-created_at", "-pk")
    return {"items": [plan_payload(plan) for plan in plans], "inputs": inputs, "blocker": blocker}


@transaction.atomic
def create_plan(user, project_id, data, key):
    # All authoritative reads, permission recheck, and writes share the project lock.
    project = require_project(user, project_id, "write", lock=True)
    if not isinstance(data, dict): invalid()
    bounded_json(data)
    if not key or len(key) > 160: raise BusinessError("IDEMPOTENCY_KEY_REQUIRED", "请提供有效幂等键", recovery="重新提交草稿")
    request_hash = fingerprint(data)
    existing = SearchPlan.objects.filter(project_id=project.id, created_by=user, idempotency_key=key).first()
    if existing:
        if existing.request_hash != request_hash: raise BusinessError("IDEMPOTENCY_CONFLICT", "同一幂等键对应不同输入", status=409, recovery="使用新幂等键重试")
        return existing.creation_response, True
    if set(data) - {"expected_revision", "scope_ref", "concept_ref", "research_title", "confirmation_id", "mode", "base_id"}: invalid("草稿不接受确认、批准、激活或自定义结构字段")
    if data.get("mode") not in (None, "editable") or ("base_id" in data and data.get("mode") != "editable"):
        invalid("草稿生成方式无效")
    if type(data.get("expected_revision")) is not int or data["expected_revision"] != 0: invalid("新方案须使用 expected_revision=0")
    scope, concept = plan_inputs(project)
    refs = input_refs(scope, concept)
    if any(data.get(name) != ref for name, ref in refs.items()) or ("confirmation_id" in data and "confirmation_id" not in refs):
        raise BusinessError("INPUT_VERSION_CHANGED", "范围或概念版本已变化", status=409, recovery="刷新2A输入版本后重新生成草稿")
    if "confirmation_id" in refs and "research_title" in data:
        invalid("请在最小确认卡中修改本轮主问题")
    title = data.get("research_title", scope["content"].get("main_question", project.name))
    text(title, "研究题目", 2000)
    snapshot = {"research_title": title, "title_source": "research_title_override" if "research_title" in data else "project.name", "project_name": project.name, "scope": scope, "concept": concept}
    if "confirmation_id" in refs:
        snapshot["title_source"] = "scope.main_question"
    base = None
    if data.get("mode") == "editable":
        from .drafts import build_draft, latest_base
        base = latest_base(project, data.get("base_id"))
        template, content = build_draft(project, snapshot, base)
    else:
        template = load_template()
        content = decompose(snapshot, template)
    return store_plan(user, project, key, request_hash, snapshot, template, content, base)


def store_plan(user, project, key, request_hash, snapshot, template, content, base):
    scope, concept = snapshot["scope"], snapshot["concept"]
    validate_structure(content, template)
    version = {"plan_id": base.plan_id, "version": base.version + 1} if base else {}
    plan = SearchPlan.objects.create(project_id=project.id, created_by=user, idempotency_key=key, request_hash=request_hash,
        **version,
        scope_id=scope["id"], scope_version=scope["version"], scope_fingerprint=scope["fingerprint"],
        concept_id=concept["id"], concept_version=concept["version"], concept_fingerprint=concept["fingerprint"],
        template_id=template["id"], template_version=template["version"], template_hash=fingerprint(template),
        input_snapshot=snapshot, content_fingerprint=fingerprint({"input": snapshot, "template": template, "content": content}), unresolved_items=content["unresolved_items"])
    for name, model in (("blocks", SearchBlock), ("tasks", SearchPlanTask), ("batches", SearchPlanBatch)):
        for item in content[name]: model.objects.create(plan=plan, **item)
    register_plan_dependencies(project, scope["id"], concept["id"], plan.id)
    append_event(project.id, "SearchPlanDraftCreated", {"plan_id": str(plan.id), "version": plan.version, "actor_id": user.pk})
    audit(user, "search_plan.draft_created", project.id)
    rebuild_projection(project)
    response = plan_payload(plan)
    # Receipt is initialized once in this transaction; draft content is never updated.
    SearchPlan.objects.filter(pk=plan.id).update(creation_response=response)
    return response, False
