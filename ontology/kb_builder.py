"""Track A: builds the OWL schema and the RDF knowledge graph from the JSON data.
Run from the project root:  python -m ontology.kb_builder
"""
import json
from pathlib import Path

from rdflib import Graph, Literal, OWL, RDF, RDFS, XSD

from src.schema_contract import BSAI, CLASSES, PROPERTIES as P

ROOT = Path(__file__).resolve().parent.parent

SUBCLASSES = {"CoreCourse": "Course", "ElectiveCourse": "Course",
              "GoodStanding": "AcademicStanding", "ProbationStanding": "AcademicStanding"}

# property -> (domain class, range: class name or XSD datatype)
SIGNATURES = {
    "hasPrerequisite": ("Course", "Course"), "hasDirectPrerequisite": ("Course", "Course"),
    "hasCorequisite": ("Course", "Course"), "hasCreditHours": ("Course", XSD.integer),
    "offeredInSemester": ("Course", XSD.integer), "courseCode": ("Course", XSD.string),
    "courseTitle": ("Course", XSD.string), "studentName": ("Student", XSD.string),
    "hasCGPA": ("Student", XSD.float), "currentSemester": ("Student", XSD.integer),
    "passedCourse": ("Student", "Course"), "failedCourse": ("Student", "Course"),
    "enrolledIn": ("Student", "Course"), "hasStanding": ("Student", "AcademicStanding"),
    "maxAllowedCredits": ("Student", XSD.integer), "eligibleFor": ("Student", "Course"),
    "ineligibleFor": ("Student", "Course"), "mustRepeat": ("Student", "Course"),
}


def new_graph() -> Graph:
    g = Graph()
    g.bind("bsai", BSAI)
    g.bind("owl", OWL)
    return g


def build_schema() -> Graph:
    g = new_graph()
    for uri in CLASSES.values():
        g.add((uri, RDF.type, OWL.Class))
    for child, parent in SUBCLASSES.items():
        g.add((CLASSES[child], RDFS.subClassOf, CLASSES[parent]))
    for name, (domain, rng) in SIGNATURES.items():
        is_object = isinstance(rng, str) and rng in CLASSES
        g.add((P[name], RDF.type, OWL.ObjectProperty if is_object else OWL.DatatypeProperty))
        g.add((P[name], RDFS.domain, CLASSES[domain]))
        g.add((P[name], RDFS.range, CLASSES[rng] if is_object else rng))
    g.add((P["hasPrerequisite"], RDF.type, OWL.TransitiveProperty))
    g.add((P["hasDirectPrerequisite"], RDFS.subPropertyOf, P["hasPrerequisite"]))
    return g


def load(name: str) -> list:
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def add_courses(g: Graph, courses: list) -> None:
    codes = {c["course_code"] for c in courses}
    for c in courses:
        uri = BSAI[c["course_code"]]
        g.add((uri, RDF.type, CLASSES["Course"]))
        g.add((uri, RDF.type, CLASSES[c["type"]]))
        g.add((uri, P["courseCode"], Literal(c["course_code"])))
        g.add((uri, P["courseTitle"], Literal(c["title"])))
        g.add((uri, P["hasCreditHours"], Literal(c["credits"], datatype=XSD.integer)))
        g.add((uri, P["offeredInSemester"], Literal(c["semester"], datatype=XSD.integer)))
        for pre in c["direct_prerequisites"]:
            if pre not in codes:
                raise ValueError(f"{c['course_code']}: unknown prerequisite {pre}")
            g.add((uri, P["hasDirectPrerequisite"], BSAI[pre]))


def add_students(g: Graph, students: list, codes: set) -> None:
    links = {"passed_courses": "passedCourse", "failed_courses": "failedCourse",
             "enrolled_courses": "enrolledIn"}
    for s in students:
        uri = BSAI[s["student_id"]]
        g.add((uri, RDF.type, CLASSES["Student"]))
        g.add((uri, P["studentName"], Literal(s["name"])))
        g.add((uri, P["currentSemester"], Literal(s["current_semester"], datatype=XSD.integer)))
        if s["cgpa"] is not None:  # a missing fact stays missing, we never guess it
            g.add((uri, P["hasCGPA"], Literal(s["cgpa"], datatype=XSD.float)))
        for field, prop in links.items():
            for code in s[field]:
                if code not in codes:
                    raise ValueError(f"{s['student_id']}: unknown course {code}")
                g.add((uri, P[prop], BSAI[code]))


def main() -> None:
    courses, students = load("bsai_curriculum.json"), load("student_profiles.json")
    schema = build_schema()
    schema.serialize(ROOT / "ontology" / "university_schema.owl", format="xml")

    g = build_schema()
    add_courses(g, courses)
    add_students(g, students, {c["course_code"] for c in courses})
    g.serialize(ROOT / "ontology" / "university_kb.ttl", format="turtle")
    print(f"{len(courses)} courses, {len(students)} students, {len(g)} triples written.")


if __name__ == "__main__":
    main()
