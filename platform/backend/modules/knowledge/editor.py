"""Versioned graph snapshots and validation for reviewed releases."""
from collections import Counter
from uuid import uuid4

from django.http import JsonResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from config.errors import BusinessError
from modules.core import fingerprint
from modules.identity.authorization import project_role, require_project
from modules.projects.guided import RELATIONS
from modules.projects.models import MutationRecord
from modules.projects.validation import enumeration, invalid, text
from .models import GraphProposal, GraphTerm

ACTION = "graph.edit"
FIELDS = ("parent_keyword", "relation", "term", "definition", "source_position")


def project_rows(project, shared=False):
    return GraphTerm.objects.filter(project_id=None if shared else project.pk).order_by("parent_keyword", "term", "id")


def as_row(term):
    return {"id": str(term.pk), **{field: getattr(term, field) for field in FIELDS},
            "license": term.license, "graph_version": term.graph_version}


def history_for(project):
    return MutationRecord.objects.filter(project=project, action=ACTION).order_by("-created_at", "-pk")


def snapshot(project, version=None, shared=False):
    rows = project_rows(project, shared)
    history = [{"version": entry.response["version"], "reason": entry.response["reason"],
                "created_at": entry.created_at.isoformat(), "actor": entry.actor.username if entry.actor else ""}
               for entry in history_for(project).select_related("actor")]
    if shared:
        history = []
    releases = GraphProposal.objects.filter(shared=shared).exclude(version="")
    if not shared:
        releases = releases.filter(project=project)
    history = [{"version": p.version, "reason": p.reason if p.project_id == project.pk else "共享图谱已审核发布",
                "proposal_id": str(p.pk) if p.project_id == project.pk else None,
                "created_at": p.updated.isoformat(), "actor": p.author.username if p.project_id == project.pk else ""} for p in releases.select_related("author").order_by("-updated")] + history
    if version:
        selected = rows.filter(graph_version=version)
        if not selected.exists() and not any(item["version"] == version for item in history):
            raise BusinessError("GRAPH_NOT_FOUND", "找不到该图谱版本", status=404)
    else:
        selected = rows.filter(active=True)
    terms = [as_row(row) for row in selected]
    versions = {row["graph_version"] for row in terms}
    if not versions and history:
        versions.add(history[0]["version"])
    for name in sorted(set(rows.values_list("graph_version", flat=True)) - {x["version"] for x in history}):
        history.append({"version": name, "reason": "导入图谱"})
    return {"project_id": str(project.id), "project_revision": project.revision, "rows": terms,
            "version": version or " / ".join(sorted(versions)), "history": history,
            "fingerprint": fingerprint(terms)}


def apply_changes(project, data, *, publish=False, shared=False):
    if set(data) != {"expected_revision", "fingerprint", "changes", "reason"}:
        invalid("请提交当前版本、修改内容和原因")
    reason = text(data["reason"], "修改原因", 500)
    changes = data["changes"]
    if not isinstance(changes, list) or not changes:
        invalid("请先修改词条")
    existing = list(project_rows(project, shared).select_for_update().filter(active=True))
    if data["fingerprint"] != fingerprint([as_row(row) for row in existing]):
        raise BusinessError("GRAPH_CHANGED", "图谱已更新，请核对最新版本", status=409)
    terms = {str(row.pk): row for row in existing}
    seen = set()
    for edit in changes:
        if not isinstance(edit, dict):
            invalid("词条格式有误")
        op = enumeration(edit.get("op"), ("add", "update", "remove"), "操作")
        if op == "add":
            row = GraphTerm(project_id=None if shared else project.id, concept_id=str(uuid4()), license="已核查共享许可" if shared else "项目内手工维护")
            terms[str(row.pk)] = row
        else:
            ident = text(edit.get("id"), "词条编号", 36)
            if ident not in terms or ident in seen:
                invalid("词条不属于当前版本或重复修改")
            seen.add(ident)
            row = terms[ident]
        if op == "remove":
            if set(edit) != {"op", "id"}:
                invalid("移除操作只需要词条编号")
            del terms[ident]
            continue
        if set(edit) != {"op", *FIELDS} | ({"id"} if op == "update" else set()):
            invalid("请核对词条字段")
        parent = text(edit["parent_keyword"], "原关键词")
        word = text(edit["term"], "关联词")
        relation = enumeration(edit["relation"], RELATIONS[1:], "关系")
        if word.casefold() == parent.casefold():
            invalid("原关键词与关联词不能相同")
        if op == "update" and (parent, word, relation) != (row.parent_keyword, row.term, row.relation):
            row.concept_id = str(uuid4())
            row.license = "已核查共享许可" if shared else "项目内手工维护"
        row.parent_keyword, row.term, row.relation = parent, word, relation
        row.definition = text(edit["definition"], "说明", 4000, False)
        row.source_position = text(edit["source_position"], "来源", 500)
        row.external_sharing_allowed = False
    values = list(terms.values())
    pairs = {(r.parent_keyword.casefold(), r.term.casefold()) for r in values}
    if len(pairs) != len(values):
        invalid("同一原关键词下的关联词重复或关系冲突，请核对")
    if len(values) > 10000 or any(n > 100 for n in Counter(r.parent_keyword for r in values).values()):
        invalid("图谱最多容纳 10000 条关系，每个原关键词最多 100 条")
    if not publish:
        return
    version = f"project-{uuid4().hex}"
    project_rows(project, shared).filter(active=True).update(active=False)
    for row in values:
        row.pk = uuid4()
        row.graph_version = version
    GraphTerm.objects.bulk_create(values)
    return {"project_id": str(project.id), "version": version, "reason": reason, "count": len(values)}


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def graph(request, project_id):
    project = require_project(request.user, project_id)
    version = text(request.query_params.get("version", ""), "图谱版本", 120, False)
    result = snapshot(project, version, request.query_params.get("scope") == "shared")
    result["editable"] = not version and project_role(request.user, project) in ("owner", "researcher")
    return JsonResponse(result)
