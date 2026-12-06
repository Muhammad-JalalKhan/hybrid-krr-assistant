"""
Parameterized SPARQL Queries for the BS-AI Academic Advising Knowledge Graph.
Satisfies the CS-348 requirement of 5+ meaningful domain queries.
"""

PREFIXES = """
PREFIX bsai: <http://nust.edu.pk/krr/bsai#>
PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX xsd:  <http://www.w3.org/2001/XMLSchema#>
"""


def query_student_profile(student_id: str) -> str:
    """Q1: Retrieve student's name, CGPA, and current semester."""
    return PREFIXES + f"""
SELECT ?name ?cgpa ?semester
WHERE {{
    bsai:{student_id} rdf:type bsai:Student ;
                      bsai:studentName ?name ;
                      bsai:hasCGPA ?cgpa ;
                      bsai:currentSemester ?semester .
}}
"""


def query_passed_courses(student_id: str) -> str:
    """Q2: Retrieve all courses passed by the student."""
    return PREFIXES + f"""
SELECT ?courseCode ?courseTitle ?credits
WHERE {{
    bsai:{student_id} bsai:passedCourse ?course .
    ?course bsai:courseCode ?courseCode ;
            bsai:courseTitle ?courseTitle ;
            bsai:hasCreditHours ?credits .
}}
ORDER BY ?courseCode
"""


def query_failed_core_courses(student_id: str) -> str:
    """Q3: Retrieve any CoreCourse instances failed by the student."""
    return PREFIXES + f"""
SELECT ?courseCode ?courseTitle ?credits
WHERE {{
    bsai:{student_id} bsai:failedCourse ?course .
    ?course rdf:type bsai:CoreCourse ;
            bsai:courseCode ?courseCode ;
            bsai:courseTitle ?courseTitle ;
            bsai:hasCreditHours ?credits .
}}
ORDER BY ?courseCode
"""


def query_current_enrolled_credits(student_id: str) -> str:
    """Q4: Retrieve currently enrolled courses and their credit hours."""
    return PREFIXES + f"""
SELECT ?courseCode ?courseTitle ?credits
WHERE {{
    bsai:{student_id} bsai:enrolledIn ?course .
    ?course bsai:courseCode ?courseCode ;
            bsai:courseTitle ?courseTitle ;
            bsai:hasCreditHours ?credits .
}}
"""


def query_course_details(course_code: str) -> str:
    """Q5: Retrieve course metadata, type (Core/Elective), credits, and semester."""
    return PREFIXES + f"""
SELECT ?course ?title ?credits ?semester ?courseType
WHERE {{
    ?course bsai:courseCode "{course_code}" ;
            bsai:courseTitle ?title ;
            bsai:hasCreditHours ?credits ;
            bsai:offeredInSemester ?semester ;
            rdf:type ?courseType .
    FILTER(?courseType IN (bsai:CoreCourse, bsai:ElectiveCourse))
}}
"""


def query_all_prerequisites(course_code: str) -> str:
    """Q6: Retrieve both direct and OWL-inferred transitive prerequisites."""
    return PREFIXES + f"""
SELECT DISTINCT ?prereqCode ?prereqTitle
WHERE {{
    ?course bsai:courseCode "{course_code}" ;
            bsai:hasPrerequisite ?prereq .
    ?prereq bsai:courseCode ?prereqCode ;
            bsai:courseTitle ?prereqTitle .
}}
ORDER BY ?prereqCode
"""


def query_direct_prerequisites(course_code: str) -> str:
    """Q7: Retrieve strictly direct prerequisites (for graph visualization)."""
    return PREFIXES + f"""
SELECT DISTINCT ?prereqCode ?prereqTitle
WHERE {{
    ?course bsai:courseCode "{course_code}" ;
            bsai:hasDirectPrerequisite ?prereq .
    ?prereq bsai:courseCode ?prereqCode ;
            bsai:courseTitle ?prereqTitle .
}}
ORDER BY ?prereqCode
"""