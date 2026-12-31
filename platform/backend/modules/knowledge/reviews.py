"""Moderated changes to the project or shared vocabulary."""
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from config.errors import BusinessError
from modules.identity.authorization import require_project
from modules.projects.models import Project
from modules.projects.services import rebuild_projection
from modules.projects.validation import bounded_json, invalid, text
from .editor import FIELDS, apply_changes, snapshot
from .models import GraphProposal

User = get_user_model()
LABELS = {"draft": "草稿", "pending": "待审核", "partial": "待确认部分通过",
          "returned": "已退回", "rejected": "已拒绝", "withdrawn": "已撤回",
          "published": "已生效", "conflict": "需核对冲突"}


def deny():
    raise BusinessError("GRAPH_ACCESS_DENIED", "无权执行此操作", status=403)


def record(p, user, action):
    p.events = [*p.events, {"actor": user.username, "action": action,
                            "time": timezone.now().isoformat(), "revision": p.revision + 1}]
    p.revision += 1
    p.save()


def payload(p, user):
    return {"id": str(p.pk), "project": str(p.project_id), "shared": p.shared,
            "author": p.author.username, "reviewer": p.reviewer.username if p.reviewer_id else "",
            "mine": p.author_id == user.pk, "assigned": p.reviewer_id == user.pk,
            "status": p.status, "label": "待分配审核人" if p.status == "pending" and not p.reviewer_id else LABELS[p.status],
            "items": p.items, "reason": p.reason, "events": p.events, "revision": p.revision, "version": p.version}


def proposal_id(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError):
        invalid("修改申请编号无效")


def check_request(request):
    if not isinstance(request.data, dict):
        invalid()
    bounded_json(request.data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def proposals(request, project_id):
    user = request.user
    with transaction.atomic():
        project = require_project(user, project_id, "read" if request.method == "GET" else "write",
                                  lock=request.method == "POST")
        if request.method == "GET":
            qs = GraphProposal.objects.filter(project=project).filter(Q(author=user) | ~Q(status="draft"))
            return JsonResponse({"items": [payload(p, user) for p in qs.select_related("author", "reviewer").order_by("-updated")]})
        check_request(request)
        data = request.data
        if data.get("action") not in ("save", "submit") or type(data.get("shared", False)) is not bool:
            invalid("请选择保存草稿或提交审核")
        shared = data.get("shared", False)
        state = snapshot(project, shared=shared)
        changes = data.get("changes")
        reason = text(data.get("reason"), "修改原因", 500, data["action"] == "submit")
        apply_changes(project, {"expected_revision": project.revision, "changes": changes, "reason": reason or "草稿",
                                "fingerprint": data.get("fingerprint")}, shared=shared)
        groups = data.get("groups", [])
        if not isinstance(groups, list) or (groups and len(groups) != len(changes)):
            invalid("请核对关联修改组")
        by_id = {r["id"]: r for r in state["rows"]}
        items = [{"before": by_id.get(c.get("id")), "change": c,
                  "group": text(groups[i], "关联组", 100, False) if groups else ""}
                 for i, c in enumerate(changes)]
        if data.get("id"):
            p = GraphProposal.objects.select_for_update().filter(pk=proposal_id(data["id"]), project=project, author=user,
                                                                shared=shared, status="draft").first()
            if not p or p.revision != data.get("revision"):
                raise BusinessError("GRAPH_CHANGED", "草稿已变更，请重新打开", status=409)
        else:
            p = GraphProposal(project=project, author=user, shared=shared)
        if data.get("previous"):
            prior = GraphProposal.objects.filter(pk=proposal_id(data["previous"]), project=project, shared=shared, author=user,
                status__in=["returned", "withdrawn", "conflict", "published"]).first()
            if not prior:
                invalid("找不到原修改申请")
            if not p.events:
                p.events = [{"actor": user.username, "action": "接续修改申请 " + str(prior.pk),
                             "time": timezone.now().isoformat(), "revision": 0}]
        p.reason, p.items = reason, items
        p.status = "pending" if data["action"] == "submit" else "draft"
        record(p, user, "提交审核" if p.status == "pending" else "保存草稿")
        return JsonResponse(payload(p, user))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def queue(request):
    user = request.user
    qs = GraphProposal.objects.filter(status="pending")
    if not user.is_staff:
        qs = qs.filter(reviewer=user)
    return JsonResponse({"admin": user.is_staff, "items": [payload(p, user) for p in
                         qs.select_related("author", "reviewer").order_by("updated")]})


def publish(p):
    project = Project.objects.select_for_update().get(pk=p.project_id)
    if p.shared:
        # Serialize releases proposed from different projects, including the first shared release.
        User.objects.select_for_update().order_by("pk").first()
    state = snapshot(project, shared=p.shared)
    rows = {(r["parent_keyword"].casefold(), r["term"].casefold()): r for r in state["rows"]}
    edits = []
    for item in p.items:
        if item["decision"] != "approve":
            continue
        before, change = item["before"], dict(item["change"])
        ref = before or change
        current = rows.get((ref["parent_keyword"].casefold(), ref["term"].casefold()))
        target = None if change["op"] == "remove" else rows.get((change["parent_keyword"].casefold(), change["term"].casefold()))
        if ((before and (not current or any(before[k] != current[k] for k in (*FIELDS, "license"))))
                or (target and (not before or target != current))):
            item["conflict_current"] = current or target
            p.status = "conflict"
            return
        if before:
            change["id"] = current["id"]
        edits.append(change)
    result = apply_changes(project, {"expected_revision": project.revision, "changes": edits, "reason": p.reason,
                           "fingerprint": state["fingerprint"]}, shared=p.shared, publish=True)
    p.version, p.status = result["version"], "published"
    project.revision += 1
    project.save(update_fields=["revision", "updated_at"])
    rebuild_projection(project)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def decide(request, proposal_id):
    check_request(request)
    user, data = request.user, request.data
    p = GraphProposal.objects.select_for_update().filter(pk=proposal_id).first()
    if not p:
        deny()
    action = data.get("action")
    if action in ("withdraw", "confirm"):
        require_project(user, p.project_id, "write")
        if p.author_id != user.pk:
            deny()
    elif action == "assign":
        if not user.is_staff:
            deny()
    elif action != "review" or p.reviewer_id != user.pk or p.author_id == user.pk:
        deny()
    if data.get("revision") != p.revision:
        raise BusinessError("GRAPH_CHANGED", "审核状态已变化，请刷新", status=409)
    if action == "assign" and p.status == "pending":
        reviewer = User.objects.filter(username=data.get("username"), is_active=True).first()
        if not reviewer or reviewer.pk == p.author_id:
            invalid("请选择另一位有效账号担任审核人")
        p.reviewer = reviewer
        event = "分配给 " + reviewer.username
    elif action == "withdraw" and p.status in ("pending", "partial"):
        p.status, event = "withdrawn", "撤回申请"
    elif action == "confirm" and p.status == "partial":
        publish(p)
        event = "确认部分通过项"
    elif action == "review" and p.status == "pending":
        decisions = data.get("decisions")
        if not isinstance(decisions, list) or len(decisions) != len(p.items):
            invalid("请逐项给出审核结论")
        grouped = {}
        for item, result in zip(p.items, decisions):
            if not isinstance(result, dict) or result.get("decision") not in ("approve", "return", "reject"):
                invalid("请选择审核结论")
            choice = result["decision"]
            item.update(decision=choice, note=text(result.get("note", ""), "审核意见", 500, choice != "approve"))
            if choice == "return":
                field = result.get("field", "source_position")
                if field not in FIELDS:
                    invalid("请选择需要补充的字段")
                item["field"] = field
            group = item["group"]
            if group and grouped.setdefault(group, choice) != choice:
                invalid("同一关联组必须采用相同结论")
        choices = {i["decision"] for i in p.items}
        if "approve" in choices and p.shared and data.get("license_confirmed") is not True:
            invalid("请核查共享范围、来源许可和发布资格")
        if choices == {"approve"}:
            publish(p)
        elif "approve" in choices:
            p.status = "partial"
        else:
            p.status = "returned" if "return" in choices else "rejected"
        event = "完成逐项审核"
    else:
        invalid("当前状态下无法执行该操作")
    record(p, user, event + " · " + LABELS[p.status])
    return JsonResponse(payload(p, user))

