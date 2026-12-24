"""Integration checks for application-driven, borrower-scoped request generation."""
from copy import deepcopy
from pathlib import Path
import unittest

from integration_tools.assistance import mapping_audit, suggest_mappings
from integration_tools.common import LPAError, read_json
from integration_tools.gaps import review_rows, gap_rows
from integration_tools.mapping import render_request
from integration_tools.requirements import context_template
from integration_tools.runtime import Toolkit
from integration_tools.xml_tools import NS, secure_parse

ROOT = Path(__file__).resolve().parents[1]


class ApplicantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.toolkit = Toolkit(cls.config)

    def setUp(self):
        self.profile = read_json(ROOT / "pilot/profile.json")
        self.data = read_json(ROOT / "pilot/application.json")

    def render(self):
        return secure_parse(render_request(self.data, self.profile, self.toolkit.catalog))

    def build_fixture(self):
        # Only this artificial case has reviewed negative answers to optional facts.
        context = context_template(self.render(), self.toolkit.catalog)
        for item in context["facts"]:
            item.update(value=item["name"] == "current_self_employment_classification_reviewed",
                        basis="Verified for this test fixture only")
        xml, report = self.toolkit.build(self.data, self.profile, context)
        self.assertEqual(report["status"], "local_checks_passed",
                         [r["id"] for r in report["requirements"].get("results", []) if r["issues"]])
        return secure_parse(xml)

    def test_all_borrower_counts_and_joint_ownership(self):
        initial = self.data["borrowers"][0]
        for count in range(1, 6):
            with self.subTest(count=count):
                people = [deepcopy(initial) for _ in range(count)]
                for i, person in enumerate(people):
                    person.update(id=str(50-i), taxId=str(999000030+i))
                    person["incomes"][0]["monthlyAmount"] = f"{i+1}020.12"
                self.data["borrowers"] = people
                self.data["assets"] = self.data["assets"][:1]
                self.data["assets"][0]["ownerIds"] = [b["id"] for b in reversed(people)]
                before = deepcopy(self.data)
                xml = self.build_fixture()
                self.assertEqual(self.data, before)
                self.assertEqual(xml.xpath("//mismo:CurrentIncomeMonthlyTotalAmount/text()", namespaces=NS),
                                 [r["monthlyAmount"] for b in people for r in b["incomes"]])
                targets = xml.xpath("//mismo:RELATIONSHIP[starts-with(@xlink:from,'ASSET_')]/@xlink:to", namespaces=NS)
                self.assertEqual(targets, [f"BORROWER_{i}" for i in range(count, 0, -1)])
                for i in range(1, count + 1):
                    self.assertEqual(xml.xpath("//mismo:RELATIONSHIP[@xlink:to=$job]/@xlink:from",
                                              job=f"EMPLOYER_{i}_1", namespaces=NS),
                                     [f"INCOME_{i}_1", f"INCOME_{i}_2"])

    def test_two_jobs_one_applicant_other_applicant_without_income(self):
        first, second = self.data["borrowers"]
        first["employers"].append(dict(first["employers"][0], id="extra", classification="Secondary", name="Sample"))
        first["incomes"][1]["employerId"] = "extra"
        first["incomes"][1]["monthlyAmount"] = "81.03"
        second.update(employers=[], incomes=[])
        xml = self.build_fixture()
        self.assertEqual(xml.xpath("//mismo:RELATIONSHIP[@xlink:from='INCOME_1_2']/@xlink:to", namespaces=NS),
                         ["EMPLOYER_1_2"])
        self.assertFalse(xml.xpath("//mismo:ROLE[@xlink:label='BORROWER_2']//mismo:CURRENT_INCOME", namespaces=NS))

    def test_configurable_applicant_paths_and_scoped_workbook_matching(self):
        self.profile["application_graph"].update(borrowers="$/file/applicants", incomes="@/payments")
        self.data["file"] = {"applicants": self.data.pop("borrowers")}
        for person in self.data["file"]["applicants"]:
            person["payments"] = person.pop("incomes")
        def rename(node):
            if node.get("repeat") == "$/borrowers":
                node["repeat"] = "$/file/applicants"
            if node.get("repeat") == "@/incomes":
                node["repeat"] = "@/payments"
            for child in node.get("children", []):
                rename(child)
        rename(self.profile["template"])
        self.build_fixture()
        suggestions = suggest_mappings(self.data, self.toolkit.catalog)
        audit = mapping_audit(suggestions, self.profile, self.toolkit.catalog)
        rows = {row["path"]: row for row in audit["fields"]}
        for path, mapping in [("$/file/applicants/*/payments/*/type", "IncomeType"), ("$/assets/*/type", "asset-type")]:
            self.assertEqual([m["mapping"] for m in rows[path]["mappings"]], [mapping])
        review = {row["source_path"]: row for row in review_rows(suggestions, self.profile)}
        amount = review["$/file/applicants/*/payments/*/monthlyAmount"]
        self.assertIn("Template differs", amount["reason"])
        self.assertNotEqual(amount["selected"], amount["suggested_field_key"])
        self.assertEqual(amount["decision"], "")

    def test_no_constants_or_silent_input_substitution(self):
        self.data["borrowers"][1]["BorrowerBirthDate"] = "1991-04-03"
        self.data["loan"]["BaseLoanAmount"] = "123456.70"
        xml = self.render()
        self.assertEqual(xml.xpath("//mismo:BaseLoanAmount/text()", namespaces=NS), ["123456.70"])
        self.assertEqual(xml.xpath("//mismo:BorrowerBirthDate/text()", namespaces=NS)[1], "1991-04-03")
        self.profile.pop("synthetic")
        m = self.profile["mappings"]["CurrentIncomeMonthlyTotalAmount"]
        del m["source"]
        m["constant"] = "999.99"
        with self.assertRaisesRegex(LPAError, "application source"):
            self.render()

    def test_invalid_applicant_graph_fails_before_output(self):
        original = self.data
        for problem in ("zero", "six", "duplicate_id", "unknown_owner", "duplicate_owner", "foreign_job",
                        "duplicate_job", "missing_amount", "invalid_scale", "false_employment", "missing_array",
                        "missing_indicator", "spoofed_links", "missing_owner"):
            with self.subTest(problem=problem), self.assertRaises(LPAError):
                self.data = deepcopy(original)
                first, second = self.data["borrowers"]
                asset = self.data["assets"][0]
                income = first["incomes"][0]
                if problem == "zero": self.data["borrowers"] = []
                if problem == "six": self.data["borrowers"] *= 3
                if problem == "duplicate_id": first["id"] = second["id"]
                if problem == "unknown_owner": asset["ownerIds"] = ["absent"]
                if problem == "duplicate_owner": asset["ownerIds"] *= 2
                if problem == "foreign_job": first["employers"][0]["id"] = "other"
                if problem == "duplicate_job": first["employers"].append(deepcopy(first["employers"][0]))
                if problem == "missing_amount": del income["monthlyAmount"]
                if problem == "invalid_scale": income["monthlyAmount"] = "9.999"
                if problem == "false_employment": income["employment"] = False
                if problem == "missing_array": del first["incomes"]
                if problem == "missing_indicator": del income["employment"]
                if problem == "spoofed_links": self.data["__relationships"] = []
                if problem == "missing_owner": del asset["ownerIds"]
                self.render()

    def test_repeated_mapping_rejects_the_first_applicants_fixed_index(self):
        m = self.profile["mappings"]["CurrentIncomeMonthlyTotalAmount"]
        m["source"] = "$/borrowers/0/incomes/0/monthlyAmount"
        with self.assertRaisesRegex(LPAError, "current application record"):
            self.render()

    def test_gap_labels_distinguish_identical_field_names(self):
        suggestions = suggest_mappings(self.data, self.toolkit.catalog)
        rows = gap_rows(suggestions, {"mappings": {}})
        labels = {row["source_field_name"] for row in rows}
        self.assertIn("$/assets/*/type", labels)
        self.assertIn("$/borrowers/*/incomes/*/type", labels)

    def test_client_with_only_nonemployment_income_and_no_assets(self):
        for borrower in self.data["borrowers"]:
            borrower.update(employers=[], incomes=borrower["incomes"][-1:])
        self.data["assets"] = []
        xml = self.build_fixture()
        self.assertFalse(xml.xpath("//mismo:RELATIONSHIPS | //mismo:EMPLOYERS", namespaces=NS))
        self.assertEqual(len(xml.xpath("//mismo:CURRENT_INCOME_ITEM", namespaces=NS)), 2)

    def test_unmapped_income_cannot_silently_disappear(self):
        def remove(node):
            node["children"] = [c for c in node.get("children", []) if c["tag"] != "CURRENT_INCOME"]
            for child in node["children"]:
                remove(child)
        remove(self.profile["template"])
        for key in list(self.profile["mappings"]):
            if self.profile["mappings"][key]["field_key"].split(":")[0] in {"256","257","258","259"}:
                del self.profile["mappings"][key]
        with self.assertRaisesRegex(LPAError, "omitted"):
            self.render()
