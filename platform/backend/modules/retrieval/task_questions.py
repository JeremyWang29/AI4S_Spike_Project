from django.db import transaction

from config.errors import BusinessError
from modules.core import fingerprint, require_revision
from modules.identity.authorization import require_project
from modules.identity.services import audit
from modules.projects.validation import invalid, text
from .models import SearchPlan, TaskAnswer


def task_reviews(plan, tasks, applicability, blocks_data):
    """Review is local to a task. A response never approves a batch or changes the draft."""
    answers = {(row.task_key, row.question_id): row for row in plan.taskanswer_set.all()}
    scope = plan.input_snapshot.get("scope", {}).get("content", {})
    terms_by_block = {block["block_key"]: {term["term"].casefold() for term in block["term_refs"]}
                      for block in blocks_data}
    result = {}
    for task in tasks:
        key = task["task_key"]
        blocks = set(task["required_blocks"])
        questions = []
        for item in plan.unresolved_items:
            code = item["code"]
            relevant = blocks.intersection(item.get("block_refs", []))
            if code == "RESEARCH_OBJECT_CONFLICT":
                relevant = task["output_partition"] == "target_disease_main"
            if code == "TITLE_KEYWORD_CONFLICT":
                relevant = bool(blocks.intersection(item.get("entity_refs", [])))
            if relevant:
                questions.append(item["message"])
        if scope.get("object_conflict") and task["output_partition"] == "target_disease_main":
            questions.append("研究对象与已保存范围或核心分面不一致，请明确本轮边界")
        if task["output_partition"] == "target_disease_main":
            questions.extend("请核对检索边界：" + c["description"] for c in scope.get("conflicts", [])
                             if not c.get("resolution"))
        for candidate in scope.get("candidates", []):
            if not candidate.get("conflict") or candidate.get("relation_reviewed"):
                continue
            if candidate.get("decision") == "rejected":
                continue
            parent = candidate.get("parent_keyword", "").casefold()
            if any(parent in terms_by_block[key] for key in blocks):
                questions.append("词义或来源冲突，请核对：" + candidate["term"])
        rows = []
        for message in dict.fromkeys(questions):
            ident = fingerprint({"plan": str(plan.pk), "task": key, "message": message})
            saved = answers.get((key, ident))
            rows.append({"id": ident, "message": message, "answer": saved.answer if saved else None,
                         "actor_id": saved.actor_id if saved else None,
                         "answered_at": saved.created_at.isoformat() if saved else None})
        result[key] = {"questions": rows, "blocked": applicability != "current" or any(not q["answer"] for q in rows),
                       "executable": False}
    return result


@transaction.atomic
def answer_question(user, plan_id, data, key):
    from .services import plan_payload

    plan = SearchPlan.objects.filter(pk=plan_id).first()
    if not plan:
        raise BusinessError("PLAN_NOT_FOUND", "方案不存在或无权访问", status=404)
    project = require_project(user, plan.project_id, "write", lock=True)
    if not isinstance(data, dict) or set(data) != {"task_key", "question_id", "answer", "expected_revision", "fingerprint"}:
        invalid("请提交当前任务、问题及回答")
    text(key, "幂等键", 160)
    task = text(data["task_key"], "任务", 80)
    question = text(data["question_id"], "问题", 64)
    answer = text(data["answer"], "回答", 2000)
    prior = plan.taskanswer_set.filter(actor=user, idempotency_key=key).first()
    if prior:
        if (prior.task_key, prior.question_id, prior.answer) != (task, question, answer):
            raise BusinessError("IDEMPOTENCY_CONFLICT", "提交内容已改变", status=409)
        return plan_payload(plan)
    if type(data["expected_revision"]) is not int:
        invalid("项目版本须为整数")
    require_revision(project.revision, data["expected_revision"])
    detail = plan_payload(plan)
    questions = detail["task_reviews"].get(task, {}).get("questions", [])
    if (data["fingerprint"] != plan.content_fingerprint or detail["applicability"] != "current"
            or not any(q["id"] == question and not q["answer"] for q in questions)):
        raise BusinessError("TASK_QUESTION_CHANGED", "请刷新当前任务问题", status=409)
    TaskAnswer.objects.create(plan=plan, actor=user, task_key=task, question_id=question,
                              answer=answer, idempotency_key=key)
    audit(user, "search_plan.task_answer", plan.pk)
    return plan_payload(plan)
