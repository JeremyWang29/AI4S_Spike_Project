from unittest.mock import patch

from django.test import override_settings

from modules.knowledge.services import import_graph_terms
from .test_simple_confirmation import SimpleConfirmation


@override_settings(AI4S_SCOPE_PROVIDER={"url": "https://example.invalid", "key": "test", "model": "test"})
class EditableDraft(SimpleConfirmation):
    def draft(self, base=None):
        return self.submit(self.plans, {"expected_revision": 0, **self.read(self.plans)["inputs"],
                                       "mode": "editable", **({"base_id": base["id"]} if base else {})}, 201)

    def edit(self, plan):
        return {"base_version": plan["version"], "content_fingerprint": plan["content_fingerprint"],
                "reason": "补充词组", "blocks": [
                    {"key": b["block_key"], "label": b["label"], "terms": [
                        {"text": r["term"], "relation": r["relation"], "use": r["use"]} for r in b["term_refs"]]}
                    for b in plan["blocks"]], "tasks": [
                    {"key": "T1", "groups": [b["block_key"] for b in plan["blocks"]
                                              if any(r["use"] for r in b["term_refs"])], "op": "AND"}]}

    def suggest(self, plan):
        return self.submit(self.scope + "/suggestions", {
            "expected_revision": self.read(self.scope)["project_revision"], "draft_id": plan["id"]})

    def allow(self):
        self.submit(self.scope + "/external-processing", {
            "allowed": True, "expected_revision": self.read(self.scope)["project_revision"]})

    def graph(self, terms):
        import_graph_terms(self.project["id"], "v1", "测试许可", [
            {"parent_keyword": parent, "term": word, "relation": "synonym",
             "concept_id": parent, "source_position": "test"} for parent, word in terms.items()])

    def test_minimum_concepts_for_ceramic_inserts(self):
        self.title = "陶瓷切削刀片"
        project = self.submit("/api/v1/projects", {
            "name": self.title, "direction": "材料与机械加工",
            "core_keywords": ["陶瓷刀片", "切削加工"], "expected_revision": 0,
        }, 201)
        self.root = f"/api/v1/projects/{project['id']}"
        self.scope = self.root + "/scope"
        self.plans = self.root + "/search-plans"
        self.title = "烧结工艺如何影响陶瓷切削刀片的耐磨性和刀具寿命？"
        self.confirm("陶瓷切削刀片")
        plan = self.draft()
        spans = plan["input_snapshot"]["concept_spans"]
        self.assertEqual([p["term"] for p in spans["core_object"]], ["陶瓷", "切削", "刀片"])
        self.assertEqual([p["term"] for p in spans["main_question"] if p["role"] != "待核对"],
                         ["烧结", "陶瓷", "切削", "刀片", "耐磨性", "刀具寿命"])
        for part in spans["main_question"]:
            self.assertEqual(self.title[part["start"]:part["end"]], part["term"])
        self.assertEqual(plan["blocks"][0]["term_refs"][0]["term"], "陶瓷切削刀片")
        candidates = [b for b in plan["blocks"] if b["block_key"].startswith("Q")]
        self.assertTrue(all(not b["term_refs"][0]["use"] for b in candidates))
        self.assertEqual(len(plan["tasks"]), 3)

        import_graph_terms(project["id"], "review", "项目许可", [
            {"parent_keyword": "切削加工", "term": word, "relation": relation,
             "concept_id": word, "source_position": "review"}
            for word, relation in (("切削", "related"), ("cutting", "synonym"))])
        updated = self.draft(plan)
        self.assertEqual(updated["input_snapshot"]["shared_terms"], {"切削": "切削加工"})
        self.assertNotIn("切削", updated["input_snapshot"]["missing"])
        self.assertIn("陶瓷", updated["input_snapshot"]["missing"])
        body = self.edit(updated)
        group = next(b for b in body["blocks"] if b["label"] == "切削加工")
        group["terms"] = [word for word in group["terms"] if word["text"] != "cutting"]
        saved = self.submit("/api/v1/search-plans/" + updated["id"] + "/revisions", body, 201)
        self.assertIn("切削", saved["input_snapshot"]["missing"])
        self.assertEqual(saved["input_snapshot"]["shared_terms"], {})

    def test_english_phrases_keep_complete_metrics(self):
        self.title = "Does sintering affect tool life and wear resistance?"
        self.confirm("Ceramic cutting inserts")
        spans = self.draft()["input_snapshot"]["concept_spans"]
        self.assertEqual([p["term"] for p in spans["core_object"]], ["Ceramic", "cutting", "inserts"])
        self.assertEqual([p["term"] for p in spans["main_question"] if p["role"] != "待核对"],
                         ["sintering", "tool life", "wear resistance"])

    def test_medical_question_retains_outcome_and_context(self):
        self.confirm("癌症患者及肿瘤模型")
        plan = self.draft()
        spans = plan["input_snapshot"]["concept_spans"]
        self.assertEqual([p["term"] for p in spans["core_object"]], ["癌症", "患者", "肿瘤模型"])
        self.assertEqual([p["term"] for p in spans["main_question"]], ["铁死亡", "癌症", "放疗抵抗"])
        self.assertEqual(spans["main_question"][-1]["context"]["term"], "放疗")
        self.assertEqual(sum(b["term_refs"][0]["term"] == "放疗抵抗" for b in plan["blocks"]), 1)

    def test_graph_coverage_and_manual_revision(self):
        self.confirm()
        self.allow()
        self.graph({"食管鳞癌": "ESCC", "铁死亡": "ferroptosis", "放疗抵抗": "radioresistance", "癌症": "cancer"})
        plan = self.draft()
        with patch("modules.projects.suggestions.http_generate") as generate:
            self.assertEqual(self.suggest(plan)["result"]["model_status"], "GRAPH_COVERED")
            generate.assert_not_called()
        body = self.edit(plan)
        group = body["blocks"][0]
        self.assertFalse(group["terms"][1]["use"])
        group["terms"][1]["use"] = True
        group["label"] = "目标疾病"
        body["blocks"][1]["terms"].pop()
        url = "/api/v1/search-plans/" + plan["id"] + "/revisions"
        edited = self.submit(url, body, 201, "save")
        self.assertEqual(self.submit(url, body, 201, "save"), edited)
        self.submit(url, body, 409)
        self.assertEqual(edited["version"], 2)
        self.assertEqual(self.read(self.plans)["items"][1]["blocks"], plan["blocks"])
        refreshed = self.draft(edited)
        self.assertEqual(refreshed["blocks"][0]["label"], "目标疾病")
        self.assertTrue(refreshed["blocks"][0]["term_refs"][1]["use"])
        self.assertNotIn("ferroptosis", str(refreshed["blocks"]))
        self.assertEqual(refreshed["tasks"][0]["logical_ast"]["op"], "AND")

    def test_partial_coverage_and_receipt(self):
        self.confirm()
        self.graph({"食管鳞癌": "ESCC", "铁死亡": "ferroptosis", "癌症": "cancer"})
        plan = self.draft()
        self.assertEqual(self.suggest(plan)["result"]["model_status"], "DENIED")
        self.allow()
        raw = {"fields": {key: {"options": [], "question": "请确认"} for key in
                          ("object", "mechanism", "method", "outcome", "context")},
               "terms": [{"parent_keyword": "放疗抵抗", "term": "radioresistance",
                          "relation": "synonym", "reason": "英文表达"}]}
        with patch("modules.projects.suggestions.http_generate", return_value=raw) as generate:
            receipt = self.suggest(plan)
            self.assertEqual(receipt["status"], "ready")
            self.assertEqual(receipt["id"], self.suggest(plan)["id"])
            generate.assert_called_once()
            sent = generate.call_args.args[0]
            self.assertEqual(sent["core_keywords"], ["放疗抵抗"])
            self.assertEqual(sent["graph_context"], [])
            self.assertEqual(sent["main_question"], self.title)
        body = self.edit(plan)
        body["receipt_id"] = receipt["id"]
        outcome = next(b for b in body["blocks"] if b["label"] == "放疗抵抗")
        outcome["terms"].append({"text": "radioresistance", "relation": "synonym", "use": True})
        result = self.submit("/api/v1/search-plans/" + plan["id"] + "/revisions", body, 201)
        stored = next(b for b in result["blocks"] if b["label"] == "放疗抵抗")
        self.assertEqual(stored["term_refs"][-1]["origin"], "model")

    def test_deleted_group_and_history(self):
        self.confirm()
        plan = self.draft()
        body = self.edit(plan)
        removed = body["blocks"].pop(1)
        body["tasks"][0]["groups"].remove(removed["key"])
        saved = self.submit("/api/v1/search-plans/" + plan["id"] + "/revisions", body, 201)
        refreshed = self.draft(saved)
        self.assertNotIn(removed["label"], str(refreshed["blocks"]))
        self.assertNotIn(removed["label"], refreshed["input_snapshot"]["missing"])
        restored = self.edit(plan)
        restored.update(source_id=plan["id"], base_version=refreshed["version"],
                        content_fingerprint=refreshed["content_fingerprint"])
        result = self.submit("/api/v1/search-plans/" + refreshed["id"] + "/revisions", restored, 201)
        self.assertEqual(result["version"], 4)
        self.assertEqual(result["input_snapshot"]["source_id"], plan["id"])
        self.assertEqual(result["input_snapshot"]["previous_id"], refreshed["id"])
        self.assertEqual(result["blocks"][1]["label"], removed["label"])

    def test_question_only_term_needs_explicit_selection(self):
        self.title = "铁死亡与放疗抵抗之间有什么关系？"
        self.confirm()
        plan = self.draft()
        self.assertEqual(len(plan["blocks"]), 3)
        self.title = "铁死亡与放疗抵抗和细胞存活率之间有什么关系？"
        self.confirm()
        result = self.draft(plan)
        term = result["blocks"][-1]["term_refs"][0]
        self.assertEqual(term["term"], "细胞存活率")
        self.assertFalse(term["use"])
        self.assertNotIn(result["blocks"][-1]["block_key"], str(result["tasks"]))

    def test_wrong_version_and_invalid_task(self):
        self.confirm()
        plan = self.draft()
        url = "/api/v1/search-plans/" + plan["id"] + "/revisions"
        body = self.edit(plan)
        self.submit(url, {**body, "base_version": 3}, 409)
        self.submit(url, {**body, "tasks": [{"key": "T1", "groups": ["other"], "op": "OR"}]}, 422)
        self.confirm("肺癌")
        self.submit(url, body, 409)
        self.assertEqual(len(self.read(self.plans)["items"]), 1)
