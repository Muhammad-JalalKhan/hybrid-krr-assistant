"""
Shared Ontology & Interface Contract for Group 1:
Hybrid AI Knowledge Assistant Using Knowledge Graphs and Logic-Based Reasoning.
Both Track A (KB & UI) and Track B (Reasoner & LLM) import directly from this file.
"""

from rdflib import Namespace

# 1. Core RDF Namespace
BSAI = Namespace("http://nust.edu.pk/krr/bsai#")

# 2. Ontology Classes
CLASSES = {
    "Student": BSAI.Student,
    "Course": BSAI.Course,
    "CoreCourse": BSAI.CoreCourse,
    "ElectiveCourse": BSAI.ElectiveCourse,
    "PolicyRule": BSAI.PolicyRule,
    "AcademicStanding": BSAI.AcademicStanding,
    "GoodStanding": BSAI.GoodStanding,
    "ProbationStanding": BSAI.ProbationStanding,
}

# 3. Object & Data Properties
PROPERTIES = {
    "hasPrerequisite": BSAI.hasPrerequisite,
    "hasDirectPrerequisite": BSAI.hasDirectPrerequisite,
    "hasCorequisite": BSAI.hasCorequisite,
    "hasCreditHours": BSAI.hasCreditHours,
    "offeredInSemester": BSAI.offeredInSemester,
    "courseCode": BSAI.courseCode,
    "courseTitle": BSAI.courseTitle,
    "studentName": BSAI.studentName,
    "hasCGPA": BSAI.hasCGPA,
    "currentSemester": BSAI.currentSemester,
    "passedCourse": BSAI.passedCourse,
    "failedCourse": BSAI.failedCourse,
    "enrolledIn": BSAI.enrolledIn,
    "hasStanding": BSAI.hasStanding,
    "maxAllowedCredits": BSAI.maxAllowedCredits,
    "eligibleFor": BSAI.eligibleFor,
    "ineligibleFor": BSAI.ineligibleFor,
    "mustRepeat": BSAI.mustRepeat,
}

# 4. Standard Output Dictionary returned by hybrid_qa.answer_student_query()
def build_empty_response() -> dict:
    return {
        "final_answer": "",
        "decision": "INFO",
        "sparql_query": "",
        "retrieved_facts": [],
        "inferred_facts": [],
        "rules_fired": [],
        "subgraph_edges": [],
    }