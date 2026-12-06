"""
Symbolic Deductive Reasoner for Group 1:
Combines OWL-RL transitive inference with 7 explicit forward-chaining logical rules
and generates an auditable proof trace + subgraph edges for explainability.
"""

from pathlib import Path
from rdflib import Graph, Literal, RDF, RDFS, OWL, XSD
import owlrl

from src.schema_contract import BSAI
from src.sparql_queries import (
    query_student_profile,
    query_passed_courses,
    query_failed_core_courses,
    query_current_enrolled_credits,
    query_course_details,
    query_all_prerequisites,
)


class AcademicReasoner:
    def __init__(self, ttl_path: str | Path | None = None, graph: Graph | None = None):
        self.g = Graph()
        self.g.bind("bsai", BSAI)
        self.g.bind("owl", OWL)

        if graph is not None:
            self.g = graph
        elif ttl_path and Path(ttl_path).exists():
            self.g.parse(str(ttl_path), format="turtle")
        else:
            raise FileNotFoundError(
                f"Knowledge base not found at {ttl_path}. Provide a valid .ttl path or Graph."
            )

        # Ensure ontology axioms are asserted before OWL-RL closure
        self._assert_ontology_axioms()
        self._run_owl_closure()

    def _assert_ontology_axioms(self) -> None:
        """Declare transitive and sub-property axioms so owlrl infers multi-hop chains."""
        self.g.add((BSAI.hasPrerequisite, RDF.type, OWL.TransitiveProperty))
        self.g.add((BSAI.hasDirectPrerequisite, RDFS.subPropertyOf, BSAI.hasPrerequisite))
        self.g.add((BSAI.CoreCourse, RDFS.subClassOf, BSAI.Course))
        self.g.add((BSAI.ElectiveCourse, RDFS.subClassOf, BSAI.Course))

    def _run_owl_closure(self) -> None:
        """Materialize inferred triples (e.g., transitive prerequisites) via OWL-RL."""
        owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(self.g)

    def evaluate_enrollment(self, student_id: str, target_course_code: str) -> dict:
        """
        Execute all 7 logical rules for a student requesting enrollment in target_course_code.
        Returns retrieved facts, inferred facts, fired rules, decision, and subgraph edges.
        """
        target_course_code = target_course_code.strip().upper()
        retrieved_facts: list[str] = []
        inferred_facts: list[str] = []
        rules_fired: list[dict] = []
        subgraph_edges: list[tuple[str, str, str]] = []

        # --- Fetch Base Facts via SPARQL ---
        student_rows = list(self.g.query(query_student_profile(student_id)))
        course_rows = list(self.g.query(query_course_details(target_course_code)))

        # RULE 7: Missing Entity / Incomplete Data Guard
        if not student_rows or not course_rows:
            missing = []
            if not student_rows:
                missing.append(f"Student '{student_id}'")
            if not course_rows:
                missing.append(f"Course '{target_course_code}'")
            msg = f"Missing required entity in Knowledge Base: {', '.join(missing)}."
            rules_fired.append({
                "rule_id": "R7_MISSING_DATA_GUARD",
                "name": "Incomplete Knowledge Base Guard",
                "explanation": msg,
            })
            return {
                "decision": "INSUFFICIENT_DATA",
                "sparql_query": query_course_details(target_course_code).strip(),
                "retrieved_facts": retrieved_facts,
                "inferred_facts": inferred_facts,
                "rules_fired": rules_fired,
                "subgraph_edges": subgraph_edges,
            }

        s_name = str(student_rows[0].name)
        cgpa = float(student_rows[0].cgpa)
        s_sem = int(student_rows[0].semester)
        student_uri = BSAI[student_id]

        c_uri = course_rows[0].course
        c_title = str(course_rows[0].title)
        c_credits = int(course_rows[0].credits)
        c_sem = int(course_rows[0].semester)
        c_type = "CoreCourse" if course_rows[0].courseType == BSAI.CoreCourse else "ElectiveCourse"

        retrieved_facts.extend([
            f"bsai:{student_id} bsai:studentName \"{s_name}\"",
            f"bsai:{student_id} bsai:hasCGPA {cgpa}",
            f"bsai:{student_id} bsai:currentSemester {s_sem}",
            f"bsai:{target_course_code} bsai:courseTitle \"{c_title}\" ({c_type}, {c_credits} Cr, Sem {c_sem})",
        ])

        # Fetch passed, failed core, enrolled, and prerequisite courses
        passed_rows = list(self.g.query(query_passed_courses(student_id)))
        passed_codes = {str(r.courseCode) for r in passed_rows}
        for r in passed_rows:
            retrieved_facts.append(f"bsai:{student_id} bsai:passedCourse bsai:{r.courseCode}")
            subgraph_edges.append((student_id, "passedCourse", str(r.courseCode)))

        failed_core_rows = list(self.g.query(query_failed_core_courses(student_id)))
        failed_core_codes = {str(r.courseCode) for r in failed_core_rows}
        for r in failed_core_rows:
            retrieved_facts.append(f"bsai:{student_id} bsai:failedCourse bsai:{r.courseCode} (Core)")
            subgraph_edges.append((student_id, "failedCourse", str(r.courseCode)))

        enrolled_rows = list(self.g.query(query_current_enrolled_credits(student_id)))
        current_credits = sum(int(r.credits) for r in enrolled_rows)
        for r in enrolled_rows:
            retrieved_facts.append(
                f"bsai:{student_id} bsai:enrolledIn bsai:{r.courseCode} ({r.credits} Cr)"
            )

        prereq_rows = list(self.g.query(query_all_prerequisites(target_course_code)))
        required_prereqs = {str(r.prereqCode): str(r.prereqTitle) for r in prereq_rows}
        for p_code, p_title in required_prereqs.items():
            retrieved_facts.append(
                f"bsai:{target_course_code} bsai:hasPrerequisite bsai:{p_code} (\"{p_title}\")"
            )
            subgraph_edges.append((target_course_code, "hasPrerequisite", p_code))

        # --- Deductive Rule Execution ---
        blocking_reasons: list[str] = []

        # RULE 1: Transitive Prerequisite Chain Closure (Materialized by OWL-RL)
        if required_prereqs:
            rules_fired.append({
                "rule_id": "R1_TRANSITIVE_PREREQ",
                "name": "Transitive Prerequisite Closure (OWL-RL)",
                "explanation": (
                    f"Resolved complete prerequisite chain for {target_course_code}: "
                    f"{', '.join(sorted(required_prereqs.keys()))}."
                ),
            })

        # RULE 2: Academic Standing Classification (CGPA < 2.0 -> Probation)
        if cgpa < 2.0:
            standing = "ProbationStanding"
            self.g.add((student_uri, BSAI.hasStanding, BSAI.ProbationStanding))
            inferred_facts.append(f"bsai:{student_id} bsai:hasStanding bsai:ProbationStanding")
            rules_fired.append({
                "rule_id": "R2_PROBATION_CLASSIFICATION",
                "name": "Academic Probation Classification",
                "explanation": f"CGPA ({cgpa}) is below 2.00; student classified under ProbationStanding.",
            })
        else:
            standing = "GoodStanding"
            self.g.add((student_uri, BSAI.hasStanding, BSAI.GoodStanding))
            inferred_facts.append(f"bsai:{student_id} bsai:hasStanding bsai:GoodStanding")
            rules_fired.append({
                "rule_id": "R2_GOOD_STANDING",
                "name": "Good Academic Standing Classification",
                "explanation": f"CGPA ({cgpa}) meets or exceeds 2.00; student classified under GoodStanding.",
            })

        # RULE 3: Semester Credit Hour Cap Enforcement
        max_credits = 12 if standing == "ProbationStanding" else 18
        self.g.add((student_uri, BSAI.maxAllowedCredits, Literal(max_credits, datatype=XSD.integer)))
        inferred_facts.append(f"bsai:{student_id} bsai:maxAllowedCredits {max_credits}")

        projected_credits = current_credits + c_credits
        if projected_credits > max_credits:
            blocking_reasons.append(
                f"Credit limit exceeded: {current_credits} enrolled + {c_credits} requested = "
                f"{projected_credits} Cr (max allowed under {standing} is {max_credits} Cr)."
            )
            rules_fired.append({
                "rule_id": "R3_CREDIT_CAP_EXCEEDED",
                "name": "Semester Credit Cap Violation",
                "explanation": blocking_reasons[-1],
            })
        else:
            rules_fired.append({
                "rule_id": "R3_CREDIT_CAP_OK",
                "name": "Semester Credit Cap Check Passed",
                "explanation": (
                    f"Projected load ({projected_credits} Cr) is within {standing} limit ({max_credits} Cr)."
                ),
            })

        # RULE 4: Direct & Transitive Prerequisite Satisfaction
        missing_prereqs = sorted(set(required_prereqs.keys()) - passed_codes)
        if missing_prereqs:
            blocking_reasons.append(
                f"Unmet prerequisites for {target_course_code}: {', '.join(missing_prereqs)}."
            )
            rules_fired.append({
                "rule_id": "R4_MISSING_PREREQUISITES",
                "name": "Prerequisite Satisfaction Failed",
                "explanation": blocking_reasons[-1],
            })
        else:
            rules_fired.append({
                "rule_id": "R4_PREREQUISITES_MET",
                "name": "All Prerequisites Satisfied",
                "explanation": (
                    f"Student has passed all prerequisites for {target_course_code}."
                    if required_prereqs
                    else f"{target_course_code} has no prerequisites."
                ),
            })

        # RULE 5: Failed Core Course Repeat-First Policy (Blocks new electives)
        if failed_core_codes and c_type == "ElectiveCourse" and target_course_code not in failed_core_codes:
            for fc in sorted(failed_core_codes):
                self.g.add((student_uri, BSAI.mustRepeat, BSAI[fc]))
                inferred_facts.append(f"bsai:{student_id} bsai:mustRepeat bsai:{fc}")
            blocking_reasons.append(
                f"Failed core course(s) ({', '.join(sorted(failed_core_codes))}) must be repeated "
                f"before registering for a new elective ({target_course_code})."
            )
            rules_fired.append({
                "rule_id": "R5_REPEAT_CORE_PRIORITY",
                "name": "Core Repeat Priority Policy",
                "explanation": blocking_reasons[-1],
            })

        # RULE 6: Final Enrollment Eligibility Synthesis
        if not blocking_reasons:
            decision = "ELIGIBLE"
            self.g.add((student_uri, BSAI.eligibleFor, c_uri))
            inferred_facts.append(f"bsai:{student_id} bsai:eligibleFor bsai:{target_course_code}")
            subgraph_edges.append((student_id, "eligibleFor", target_course_code))
            rules_fired.append({
                "rule_id": "R6_ELIGIBILITY_APPROVED",
                "name": "Final Enrollment Eligibility Approved",
                "explanation": f"{s_name} satisfies all academic rules to enroll in {target_course_code}.",
            })
        else:
            decision = "INELIGIBLE"
            self.g.add((student_uri, BSAI.ineligibleFor, c_uri))
            inferred_facts.append(f"bsai:{student_id} bsai:ineligibleFor bsai:{target_course_code}")
            subgraph_edges.append((student_id, "ineligibleFor", target_course_code))
            rules_fired.append({
                "rule_id": "R6_ELIGIBILITY_DENIED",
                "name": "Final Enrollment Eligibility Denied",
                "explanation": " | ".join(blocking_reasons),
            })

        return {
            "decision": decision,
            "sparql_query": query_all_prerequisites(target_course_code).strip(),
            "retrieved_facts": retrieved_facts,
            "inferred_facts": inferred_facts,
            "rules_fired": rules_fired,
            "subgraph_edges": subgraph_edges,
        }


# --- Inline Mock Graph Self-Test (Run standalone before Ali's dataset is ready) ---
def _build_mock_graph() -> Graph:
    g = Graph()
    g.bind("bsai", BSAI)

    # Courses: CS101 -> CS201 -> CS320 (Transitive chain) + ELECT401
    courses = [
        ("CS101", "Programming Fundamentals", 4, 1, BSAI.CoreCourse, None),
        ("CS201", "Data Structures & Algorithms", 4, 3, BSAI.CoreCourse, "CS101"),
        ("CS320", "Artificial Neural Networks & DL", 3, 5, BSAI.CoreCourse, "CS201"),
        ("AI405", "Reinforcement Learning", 3, 6, BSAI.ElectiveCourse, "CS201"),
    ]
    for code, title, cr, sem, ctype, prereq in courses:
        uri = BSAI[code]
        g.add((uri, RDF.type, BSAI.Course))
        g.add((uri, RDF.type, ctype))
        g.add((uri, BSAI.courseCode, Literal(code)))
        g.add((uri, BSAI.courseTitle, Literal(title)))
        g.add((uri, BSAI.hasCreditHours, Literal(cr, datatype=XSD.integer)))
        g.add((uri, BSAI.offeredInSemester, Literal(sem, datatype=XSD.integer)))
        if prereq:
            g.add((uri, BSAI.hasDirectPrerequisite, BSAI[prereq]))

    # Student 1: Good standing (3.4 CGPA), passed CS101 & CS201 -> Eligible for CS320
    g.add((BSAI.STU01, RDF.type, BSAI.Student))
    g.add((BSAI.STU01, BSAI.studentName, Literal("Ayesha Khan")))
    g.add((BSAI.STU01, BSAI.hasCGPA, Literal(3.40, datatype=XSD.float)))
    g.add((BSAI.STU01, BSAI.currentSemester, Literal(5, datatype=XSD.integer)))
    g.add((BSAI.STU01, BSAI.passedCourse, BSAI.CS101))
    g.add((BSAI.STU01, BSAI.passedCourse, BSAI.CS201))

    # Student 2: Probation (1.85 CGPA), failed CS201 -> Ineligible for AI405
    g.add((BSAI.STU02, RDF.type, BSAI.Student))
    g.add((BSAI.STU02, BSAI.studentName, Literal("Bilal Ahmed")))
    g.add((BSAI.STU02, BSAI.hasCGPA, Literal(1.85, datatype=XSD.float)))
    g.add((BSAI.STU02, BSAI.currentSemester, Literal(5, datatype=XSD.integer)))
    g.add((BSAI.STU02, BSAI.passedCourse, BSAI.CS101))
    g.add((BSAI.STU02, BSAI.failedCourse, BSAI.CS201))

    return g


if __name__ == "__main__":
    reasoner = AcademicReasoner(graph=_build_mock_graph())
    for sid, cid in [("STU01", "CS320"), ("STU02", "AI405"), ("STU01", "UNKNOWN99")]:
        res = reasoner.evaluate_enrollment(sid, cid)
        print(f"\n=== {sid} -> {cid} | DECISION: {res['decision']} ===")
        for rule in res["rules_fired"]:
            print(f"  [{rule['rule_id']}] {rule['explanation']}")