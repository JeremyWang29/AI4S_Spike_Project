from django.contrib.auth import get_user_model
from django.test import TestCase

from modules.identity.authorization import set_member
from modules.knowledge.services import graph_terms_for, import_graph_terms
from modules.projects.models import Project


class ProjectGraphEditor(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("graph-owner")
        self.client.force_login(self.user)
        project = self.client.post("/api/v1/projects", {
            "name": "陶瓷切削刀片", "direction": "材料加工", "core_keywords": ["陶瓷刀片", "切削加工"],
            "expected_revision": 0,
        }, content_type="application/json", HTTP_IDEMPOTENCY_KEY="new").json()
        self.project = Project.objects.get(pk=project["id"])
        self.root = f"/api/v1/projects/{self.project.pk}"
        self.path = self.root + "/graph-terms"
        self.term = {"parent_keyword": "陶瓷刀片", "term": "ceramic insert", "relation": "related",
                     "source_position": "词表 A02", "definition": "限切削语境"}
        import_graph_terms(self.project.pk, "CV0.5", "项目许可", [{**self.term, "concept_id": "A02"}])
        self.original = self.client.get(self.path).json()

        self.admin = get_user_model().objects.create_user("admin", is_staff=True)
        self.review = get_user_model().objects.create_user("review")

    def post(self, path, data, status=200):
        response = self.client.post(path, data, content_type="application/json")
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def submit(self, changes, status=200, **kwargs):
        data = {"action": "submit", "fingerprint": self.client.get(self.path).json()["fingerprint"],
                "reason": "修订词表", "changes": changes, **kwargs}
        return self.post(self.root + "/graph-proposals", data, status)

    def action(self, item, action, status=200, **data):
        return self.post("/api/v1/graph-reviews/" + item["id"], {
            "action": action, "revision": item["revision"], **data}, status)

    def assign(self, item):
        self.client.force_login(self.admin)
        self.action(item, "assign", 422, username=self.user.username)
        item = self.action(item, "assign", username=self.review.username)
        self.client.force_login(self.review)
        return item

    def approve(self, item):
        item = self.assign(item)
        result = self.action(item, "review", decisions=[{"decision": "approve"} for _ in item["items"]])
        self.client.force_login(self.user)
        return result

    def test_partial_review_and_history(self):
        before = self.original["rows"][0]
        edits = [{"op": "update", "id": before["id"], **self.term, "term": "cutting"},
                 {"op": "add", **self.term, "term": "氮化硅刀片", "relation": "narrower"}]
        draft = self.submit(edits, action="save")
        self.assertEqual(self.client.get(self.root + "/graph-proposals").json()["items"][0], draft)
        item = self.submit(edits, id=draft["id"], revision=draft["revision"])
        self.assertEqual(self.client.get(self.path).json(), self.original)
        self.action(item, "review", 403)
        item = self.assign(item)
        result = self.action(item, "review", decisions=[{"decision":"approve"},{"decision":"return","note":"请补来源"}])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.path).json(), self.original)
        published = self.action(result, "confirm")
        self.assertEqual(published["status"], "published")
        self.assertEqual([r["term"] for r in self.client.get(self.path).json()["rows"]], ["cutting"])
        self.assertEqual(self.client.get(self.path, {"version": "CV0.5"}).json()["rows"], [before])

    def test_conflicting_and_independent_edits(self):
        row = self.original["rows"][0]
        edit = {"op":"update","id":row["id"], **self.term}
        first = self.submit([{**edit,"definition":"新说明"}])
        second = self.submit([{**edit,"definition":"其他解释"}])
        separate = self.submit([{"op":"add", **self.term, "term":"另一个词"}])
        self.approve(first)
        self.assertEqual(self.approve(separate)["status"], "published")
        conflict = self.approve(second)
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["items"][0]["conflict_current"]["definition"], "新说明")

    def test_shared_license_and_grouped_decisions(self):
        changes = [{"op": "add", **self.term}, {"op":"add", **self.term, "term":"第二个词"}]
        state = self.client.get(self.path, {"scope":"shared"}).json()
        item = self.assign(self.submit(changes, shared=True, groups=["术语", "术语"], fingerprint=state["fingerprint"]))
        self.action(item, "review", 422, decisions=[{"decision":"approve"},{"decision":"return", "note":"补来源"}])
        self.action(item, "review", 422, decisions=[{"decision":"approve"}]*2)
        item = self.action(item, "review", decisions=[{"decision":"approve"}]*2, license_confirmed=True)
        self.assertEqual(item["status"], "published")
        self.client.force_login(self.user)
        self.assertEqual(len(self.client.get(self.path, {"scope":"shared"}).json()["rows"]), 2)
        self.assertEqual(self.client.get(self.path).json()["rows"], self.original["rows"])

    def test_validation_access_and_withdraw(self):
        self.submit([{"op":"add",**self.term}], 422)
        item = self.submit([{"op":"remove","id":self.original["rows"][0]["id"]}])
        self.client.force_login(self.review)
        self.assertEqual(self.client.get(self.path).status_code, 404)
        self.action(item, "review", 403)
        set_member(self.user, self.project, self.review.pk, "reviewer")
        self.assertFalse(self.client.get(self.path).json()["editable"])
        self.submit([{"op":"add",**self.term}],404)
        self.client.force_login(self.user)
        self.assertEqual(self.action(item, "withdraw")["status"], "withdrawn")
        self.assertEqual(self.client.get(self.path).json(), self.original)

    def test_regeneration_keeps_only_unchanged_approvals(self):
        self.client.post(self.root + "/scope", {
            "action": "confirm_draft", "expected_revision": self.project.revision,
            "core_object": "陶瓷切削刀片", "main_question": "烧结如何影响耐磨性？",
        }, content_type="application/json", HTTP_IDEMPOTENCY_KEY="scope")
        plans = self.root + "/search-plans"

        def generate(key, base=None):
            info = self.client.get(plans).json()
            body = {**info["inputs"], "mode": "editable", "expected_revision": 0}
            if base:
                body["base_id"] = base["id"]
            return self.client.post(plans, body, content_type="application/json", HTTP_IDEMPOTENCY_KEY=key).json()

        draft = generate("draft")
        blocks = [{"key": b["block_key"], "label": b["label"], "terms": [
            {"text": r["term"], "relation": r["relation"], "use": r["use"] or r["origin"] == "graph"}
            for r in b["term_refs"]]} for b in draft["blocks"]]
        block = next(b for b in blocks if b["label"] == "陶瓷刀片")
        block["terms"][0]["use"] = False
        saved = self.client.post(f"/api/v1/search-plans/{draft['id']}/revisions", {
            "base_version": 1, "content_fingerprint": draft["content_fingerprint"], "reason": "选用近义词",
            "blocks": blocks, "tasks": [{"key": "T1", "groups": [block["key"]], "op": "AND"}],
        }, content_type="application/json", HTTP_IDEMPOTENCY_KEY="edit").json()
        self.approve(self.submit([{"op": "add", **self.term, "term": "氮化硅刀片"}]))
        self.assertEqual(self.client.get(plans).json()["items"][0]["applicability"], "needs_revalidation")
        updated = generate("updated", saved)
        refs = [r for b in updated["blocks"] for r in b["term_refs"] if r["origin"] == "graph"]
        self.assertEqual({r["term"]: r["use"] for r in refs}, {"ceramic insert": True, "氮化硅刀片": False})
