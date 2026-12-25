from copy import deepcopy
from time import perf_counter
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase

from modules.knowledge.models import ConceptVersion
from modules.projects.models import DraftScopeConfirmation
from modules.retrieval.models import TaskAnswer


class SimpleConfirmation(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("s70")
        self.client.force_login(self.user)
        self.title = "铁死亡介导癌症放疗抵抗"
        self.project = self.submit("/api/v1/projects", {
            "name": self.title, "direction": "肿瘤放射生物学", "core_keywords": ["铁死亡", "放疗抵抗"],
            "expected_revision": 0,
        }, 201)
        self.root = f"/api/v1/projects/{self.project['id']}"
        self.scope = self.root + "/scope"
        self.plans = self.root + "/search-plans"

    def submit(self, path, body, status=200, key=None):
        response = self.client.post(path, body, content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def read(self, path):
        return self.client.get(path).json()

    def confirm(self, obj="食管鳞癌"):
        state = self.read(self.scope)
        return self.submit(self.scope, {
            "action": "confirm_draft", "core_object": obj, "main_question": self.title,
            "expected_revision": state["project_revision"],
            "facet_decision_ref": (state["facet_context"] or {}).get("ref"),
        })

    def plan(self):
        return self.submit(self.plans, {"expected_revision": 0, **self.read(self.plans)["inputs"]}, 201)

    def test_minimum_replay_and_stale_inputs(self):
        self.assertIsNone(self.read(self.plans)["inputs"])
        body = {"action": "confirm_draft", "core_object": "食管鳞癌", "main_question": self.title,
                "expected_revision": 1}
        self.submit(self.scope, {**body, "main_question": " "}, 422)
        state = self.submit(self.scope, body, key="confirm")
        self.assertEqual(state, self.submit(self.scope, body, key="confirm"))
        self.assertEqual(DraftScopeConfirmation.objects.count(), 1)
        self.assertEqual(state["scope"]["status"], "draft")
        self.assertFalse(ConceptVersion.objects.exists())
        refs = self.read(self.plans)["inputs"]
        draft = self.plan()
        self.assertIsNone(draft["concept_id"])
        self.assertEqual(draft["input_snapshot"]["scope"]["confirmation"]["id"], state["draft_confirmation"]["id"])
        self.assertEqual(draft["input_snapshot"]["scope"]["content"]["answers"], {"object": "食管鳞癌"})
        self.assertTrue(all(not row["executable"] for row in draft["task_reviews"].values()))
        self.assertFalse(any(row["blocked"] for row in draft["task_reviews"].values()))
        self.confirm("肺癌")
        self.submit(self.plans, {"expected_revision": 0, **refs}, 409)
        self.assertEqual(self.read(self.plans)["items"][0]["applicability"], "needs_revalidation")

    def test_object_ambiguity_only_affects_dependent_tasks(self):
        self.confirm("肺癌与食管鳞癌")
        plan = self.plan()
        for task in plan["tasks"]:
            review = plan["task_reviews"][task["task_key"]]
            self.assertEqual(review["blocked"], task["output_partition"] == "target_disease_main")
        self.assertTrue(all(not review["executable"] for review in plan["task_reviews"].values()))

    def test_only_selected_terms_and_reject_conflicts(self):
        state = self.confirm()
        details = deepcopy(state["scope"]["details"])
        for ident, term, relation in (("a", "ferroptosis", "synonym"), ("b", "铁代谢", "related"),
                                      ("c", "铁代谢", "synonym"), ("d", "氧化应激", "related")):
            details["candidates"].append(dict(id=ident, term=term, source="manual", relation=relation,
                                              decision="pending", parent_keyword="铁死亡"))
        body = {"action": "save", "expected_revision": state["project_revision"], "details": details}
        self.submit(self.scope, {**body, "bulk_ids": ["a", "b"]}, 422)
        self.submit(self.scope, {**body, "bulk_ids": [details["candidates"][0]["id"]]}, 422)
        saved = self.submit(self.scope, {**body, "bulk_ids": ["a", "d"]})
        self.assertEqual([row["decision"] for row in saved["scope"]["details"]["candidates"]],
                         ["pending", "pending", "accepted", "pending", "pending", "accepted"])
        self.assertEqual(saved["draft_confirmation"]["applicability"], "current")
        self.assertEqual(saved["draft_confirmation"]["reused_confirmation"], state["draft_confirmation"]["id"])
        plan = self.plan()
        self.assertEqual([row["term"] for row in plan["input_snapshot"]["concept"]["typed_terms"]],
                         ["ferroptosis", "氧化应激"])
        self.assertTrue(any(review["blocked"] for review in plan["task_reviews"].values()))

    def test_task_answer_is_local_and_audited(self):
        state = self.confirm()
        details = deepcopy(state["scope"]["details"])
        details["candidates"].append(dict(id="a", term="ABC", source="manual", relation="related",
                                          decision="pending", parent_keyword="铁死亡"))
        self.submit(self.scope, {"action": "save", "expected_revision": state["project_revision"],
                                 "details": details, "bulk_ids": ["a"]})
        state = self.read(self.scope)
        plan = self.plan()
        reviews = plan["task_reviews"]
        main = next(t for t in plan["tasks"] if t["output_partition"] == "target_disease_main")
        self.assertFalse(reviews[main["task_key"]]["blocked"])
        self.assertTrue(reviews["V1"]["blocked"])
        q = reviews["V1"]["questions"][0]
        body = {"task_key": "V1", "question_id": q["id"], "answer": "仅作补查，保留原词",
                "expected_revision": state["project_revision"], "fingerprint": plan["content_fingerprint"]}
        path = f"/api/v1/search-plans/{plan['id']}/task-answers"
        self.submit(path, {**body, "task_key": main["task_key"]}, 409)
        result = self.submit(path, body, key="task")
        self.assertFalse(result["task_reviews"]["V1"]["blocked"])
        self.assertFalse(result["task_reviews"]["V1"]["executable"])
        self.submit(path, body, key="task")
        self.assertEqual(TaskAnswer.objects.count(), 1)

    def test_s70_comparison(self):
        start = perf_counter()
        self.confirm()
        draft = self.plan()
        elapsed = perf_counter() - start
        self.assertEqual(draft["status"], "draft")
        state = self.read(self.scope)
        details = deepcopy(state["scope"]["details"])
        start = perf_counter()
        for key, value in zip(("object", "mechanism", "method", "outcome", "context"),
                              ("食管鳞癌", "铁死亡", "放疗", "放疗抵抗", "食管鳞癌放疗研究")):
            details["research_fields"][key].update(status="answered", text=value)
        for candidate in details["candidates"]:
            candidate["decision"] = "accepted"
        details["semantic_review"] = "已核对范围及词义"
        self.submit(self.scope, {"action": "confirm", "expected_revision": state["project_revision"],
                                 "details": details})
        full = self.plan()
        self.assertIsNotNone(full["concept_id"])
        print(f"S70 API timing: concise={elapsed:.3f}s full={perf_counter()-start:.3f}s")
