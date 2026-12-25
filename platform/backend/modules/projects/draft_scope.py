from copy import deepcopy

from config.errors import BusinessError
from modules.core import fingerprint
from modules.knowledge.services import graph_terms_for, graph_candidate_is_current
from modules.retrieval.facet_decisions import range_facet_context
from .models import DraftScopeConfirmation
from .validation import invalid, text


def snapshot(project, scope, core, question):
    context = range_facet_context(project, scope)
    details = scope.details
    candidates = deepcopy(details.get("candidates", []))
    graph = graph_terms_for(project.pk, scope.core_keywords)
    for item in candidates:
        if item["source"] == "graph" and not graph_candidate_is_current(item, graph):
            item["review_required"] = True
    fields = details.get("research_fields", {})
    answers = {key: field["text"] for key, field in fields.items()
               if field["status"] == "answered" and not field.get("review_required")}
    active = context and context["applicability"] == "current"
    objects = [item["label"] for item in context["items"] if item["is_core_object"]] if active else []
    object_conflict = bool((answers.get("object") and answers["object"] != core) or
                           (objects and core not in objects))
    answers["object"] = core
    return {
        "core_object": core, "main_question": question, "direction": scope.direction,
        "core_keywords": scope.core_keywords, "answers": answers,
        "pending_fields": [key for key in fields if key not in answers],
        "boundary": details.get("boundary", {}), "conflicts": details.get("conflicts", []),
        "candidates": candidates, "facet_decision_ref": context["ref"] if active else None,
        "facet_templates": context["templates"] if active else [],
        "facets": context["items"] if active else [],
        "facet_review_required": bool(context and not active), "object_conflict": object_conflict,
    }


def current(project, scope):
    if not scope or scope.status != "draft":
        return None
    record = DraftScopeConfirmation.objects.filter(project=project, scope=scope).order_by("-version").first()
    if record is None:
        return None
    data = record.content
    fresh = snapshot(project, scope, data["core_object"], data["main_question"])
    if "reused_confirmation" in data:
        fresh["reused_confirmation"] = data["reused_confirmation"]
    return {"id": str(record.pk), "version": record.version, "fingerprint": record.fingerprint,
            "actor_id": record.actor_id, "confirmed_at": record.created_at.isoformat(),
            "reused_confirmation": data.get("reused_confirmation"),
            "core_object": data["core_object"], "main_question": data["main_question"],
            "applicability": "current" if fingerprint(fresh) == record.fingerprint else "needs_revalidation",
            "changes": [key for key in fresh if fresh[key] != data.get(key)]}


def confirm(project, actor, data):
    scope = project.constraints.order_by("-version").first()
    if not scope or scope.status != "draft":
        raise BusinessError("SCOPE_IMMUTABLE", "请先创建范围草稿", status=409)
    core = text(data.get("core_object"), "核心研究对象", 240)
    question = text(data.get("main_question"), "本轮主问题", 2000)
    content = snapshot(project, scope, core, question)
    if content["facet_review_required"] or data.get("facet_decision_ref") != content["facet_decision_ref"]:
        raise BusinessError("FACET_INPUT_CHANGED", "分面版本已变化，请刷新", status=409)
    last = DraftScopeConfirmation.objects.filter(project=project).order_by("-version").first()
    digest = fingerprint(content)
    if not last or last.scope_id != scope.pk or last.fingerprint != digest or last.actor_id != actor.pk:
        DraftScopeConfirmation.objects.create(project=project, scope=scope, actor=actor, content=content,
                                              fingerprint=digest, version=last.version + 1 if last else 1)


def draft_inputs(project, scope):
    ref = current(project, scope)
    if not ref or ref["applicability"] != "current":
        raise BusinessError("DRAFT_SCOPE_REQUIRED", "请确认核心研究对象和本轮主问题", status=409)
    content = DraftScopeConfirmation.objects.get(pk=ref["id"]).content
    accepted = [row for row in content["candidates"] if row["decision"] in ("accepted", "replaced")
                and not row.get("review_required") and (not row.get("conflict") or
                    (row.get("relation_reviewed") and row.get("relation_review_reason")))]
    typed = [{**row, "term": row["replacement"] if row["decision"] == "replaced" else row["term"]}
             for row in accepted]
    return ({"source": "draft_confirmation", "id": str(scope.pk), "version": scope.version,
             "fingerprint": ref["fingerprint"], "confirmation": ref, "content": content},
            {"source": "draft_terms", "id": None, "version": None, "fingerprint": fingerprint(typed),
             "terms": [row["term"] for row in typed if row.get("relation", "original") == "original"],
             "typed_terms": typed, "decisions": content["candidates"]})


def carry_forward(project, scope, previous):
    """Retain the original explicit decision when only optional inputs have changed."""
    if not previous or previous["applicability"] != "current":
        return
    original = DraftScopeConfirmation.objects.get(pk=previous["id"])
    basis = original.content
    updated = snapshot(project, scope, basis["core_object"], basis["main_question"])
    changed = {key for key in updated if updated[key] != basis[key]}
    changed.discard("reused_confirmation")
    if not changed or changed - {"candidates", "facets", "facet_templates", "facet_decision_ref"}:
        return
    if any(row["is_core_object"] or row["use"] == "core" for row in updated["facets"]
           if row not in basis["facets"]):
        return
    if any(row["is_core_object"] or row["use"] == "core" for row in basis["facets"]
           if row not in updated["facets"]):
        return
    if any(row.get("relation") == "original" and row not in basis["candidates"] for row in updated["candidates"]):
        return
    updated["reused_confirmation"] = basis.get("reused_confirmation", str(original.pk))
    DraftScopeConfirmation.objects.create(project=project, scope=scope, actor=original.actor,
                                          version=original.version + 1, content=updated,
                                          fingerprint=fingerprint(updated))


def review_terms(project, scope, proposed, data):
    """Only explicitly selected, non-conflicting entries may be accepted as a group."""
    ids = data["bulk_ids"]
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) for i in ids) or len(ids) != len(set(ids)):
        invalid("请选择不重复的候选词")
    if data.get("action") != "save" or data.get("core_keywords", scope.core_keywords) != scope.core_keywords:
        invalid("请先保存关键词变更")
    if data.get("direction", scope.direction) != scope.direction or any(
        proposed.get(key) != scope.details.get(key) for key in ("research_fields", "answers", "boundary", "conflicts", "semantic_review")
    ):
        invalid("请先保存范围修改，再批量确认候选词")
    context = range_facet_context(project, scope)
    if context and (context["applicability"] != "current" or data.get("facet_decision_ref") != context["ref"]):
        raise BusinessError("FACET_INPUT_CHANGED", "分面版本已变化", status=409)
    previous = {row["id"]: row for row in scope.details["candidates"]}
    rows = {row["id"]: row for row in proposed["candidates"]}
    if not set(ids) <= rows.keys():
        invalid("候选词版本已变化")
    graph = graph_terms_for(project.pk, scope.core_keywords)
    for ident, row in rows.items():
        old = previous.get(ident, {})
        if row["decision"] != old.get("decision", "pending") or any(
            row.get(key) != old.get(key) for key in ("relation_reviewed", "relation_review_reason", "variant_selected", "replacement")
        ):
            invalid("请先单独保存逐项修改")
        if ident not in ids:
            continue
        if (row["decision"] != "pending" or row.get("conflict") or old.get("conflict") or row.get("review_required")
                or old.get("review_required") or row.get("relation") not in ("synonym", "related")
                or row.get("variant_selected") or (row["source"] == "graph" and not graph_candidate_is_current(row, graph))):
            invalid("该词涉及核心条件、冲突或来源复核，请单独处理")
        row["decision"] = "accepted"
