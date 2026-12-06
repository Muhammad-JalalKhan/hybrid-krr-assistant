"""
Neuro-Symbolic Hybrid QA Pipeline for Group 1:
1. Parses natural-language student queries into structured intents via Pydantic schema.
2. Executes deterministic SPARQL retrieval + OWL/Rule-based deduction (AcademicReasoner).
3. Generates an explanation strictly grounded in retrieved facts and fired rules.
"""

import os
from pathlib import Path
from typing import Literal, Optional
from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field
from rdflib import Graph

from src.schema_contract import build_empty_response
from src.reasoner import AcademicReasoner, _build_mock_graph
from src.sparql_queries import (
    query_student_profile,
    query_passed_courses,
    query_failed_core_courses,
    query_all_prerequisites,
)

load_dotenv()


class QueryIntent(BaseModel):
    intent: Literal[
        "check_eligibility",
        "missing_prerequisites",
        "academic_standing",
        "unknown_or_out_of_scope",
    ] = Field(description="Classified academic advising intent of the student question.")
    target_course_code: Optional[str] = Field(
        default=None,
        description="Normalized uppercase course code mentioned in the query (e.g., 'CS320', 'AI405'), if any.",
    )


class HybridAcademicAssistant:
    def __init__(self, ttl_path: str | Path | None = None, graph: Graph | None = None):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key == "your_api_key_here":
            raise ValueError("Missing valid GEMINI_API_KEY in .env file.")

        self.client = genai.Client(api_key=api_key)
        self.model_name = "gemini-2.5-flash"
        self.reasoner = AcademicReasoner(ttl_path=ttl_path, graph=graph)

    def _parse_intent(self, question: str) -> QueryIntent:
        """Stage 1: Translate messy natural language into a structured KRR query intent."""
        prompt = (
            "Extract the academic advising intent and target course code (if mentioned) "
            f"from this student question:\n\nQuestion: \"{question}\""
        )
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": QueryIntent,
                "temperature": 0.0,
            },
        )
        return QueryIntent.model_validate_json(response.text)

    def _generate_grounded_answer(self, question: str, reasoning_result: dict) -> str:
        """Stage 2: Generate a natural-language explanation strictly bounded by KRR proof traces."""
        system_instruction = (
            "You are a strict Neuro-Symbolic University Academic Advisor. "
            "Answer the student's question using ONLY the verified Knowledge Graph facts, "
            "inferred triples, and fired logical rules provided below. "
            "Cite the specific Rule IDs (e.g., [R2_PROBATION_CLASSIFICATION], [R4_MISSING_PREREQUISITES]) "
            "in your explanation. Do NOT invent university policies or assume facts not listed."
        )
        evidence_block = (
            f"Student Question: {question}\n"
            f"Deterministic Decision: {reasoning_result['decision']}\n\n"
            f"Retrieved Base Facts:\n- " + "\n- ".join(reasoning_result["retrieved_facts"] or ["None"]) + "\n\n"
            f"Inferred Facts:\n- " + "\n- ".join(reasoning_result["inferred_facts"] or ["None"]) + "\n\n"
            f"Logical Rules Fired:\n"
            + "\n".join(
                f"- [{r['rule_id']}] {r['name']}: {r['explanation']}"
                for r in reasoning_result["rules_fired"]
            )
        )
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=evidence_block,
            config={
                "system_instruction": system_instruction,
                "temperature": 0.1,
            },
        )
        return response.text.strip()

    def answer_student_query(self, student_id: str, question: str) -> dict:
        """Main entry point matching src/schema_contract.py for Ali Murad's Streamlit UI."""
        output = build_empty_response()
        parsed = self._parse_intent(question)

        if parsed.target_course_code:
            reasoning = self.reasoner.evaluate_enrollment(student_id, parsed.target_course_code)
            output.update(reasoning)
            output["final_answer"] = self._generate_grounded_answer(question, reasoning)
            return output

        # Handle profile / standing queries when no specific target course is named
        profile_rows = list(self.reasoner.g.query(query_student_profile(student_id)))
        if not profile_rows:
            output["decision"] = "INSUFFICIENT_DATA"
            output["rules_fired"] = [{
                "rule_id": "R7_MISSING_DATA_GUARD",
                "name": "Incomplete Knowledge Base Guard",
                "explanation": f"Student '{student_id}' was not found in the Knowledge Base.",
            }]
            output["final_answer"] = self._generate_grounded_answer(question, output)
            return output

        name = str(profile_rows[0].name)
        cgpa = float(profile_rows[0].cgpa)
        sem = int(profile_rows[0].semester)
        standing = "ProbationStanding" if cgpa < 2.0 else "GoodStanding"
        max_cr = 12 if cgpa < 2.0 else 18

        passed = [str(r.courseCode) for r in self.reasoner.g.query(query_passed_courses(student_id))]
        failed = [str(r.courseCode) for r in self.reasoner.g.query(query_failed_core_courses(student_id))]

        output["decision"] = "INFO"
        output["sparql_query"] = query_student_profile(student_id).strip()
        output["retrieved_facts"] = [
            f"bsai:{student_id} bsai:studentName \"{name}\"",
            f"bsai:{student_id} bsai:hasCGPA {cgpa}",
            f"bsai:{student_id} bsai:currentSemester {sem}",
            f"Passed Courses: {', '.join(passed) if passed else 'None'}",
            f"Failed Core Courses: {', '.join(failed) if failed else 'None'}",
        ]
        output["inferred_facts"] = [
            f"bsai:{student_id} bsai:hasStanding bsai:{standing}",
            f"bsai:{student_id} bsai:maxAllowedCredits {max_cr}",
        ]
        output["rules_fired"] = [{
            "rule_id": "R2_R3_STANDING_AND_CAP",
            "name": "Academic Standing & Credit Cap Inference",
            "explanation": f"CGPA {cgpa} assigns {standing} with a maximum semester load of {max_cr} credit hours.",
        }]
        output["final_answer"] = self._generate_grounded_answer(question, output)
        return output


# --- Module-level helper imported by src/app.py ---
_DEFAULT_TTL = Path(__file__).resolve().parent.parent / "ontology" / "university_kb.ttl"
_ASSISTANT_INSTANCE: HybridAcademicAssistant | None = None


def answer_student_query(student_id: str, question: str) -> dict:
    global _ASSISTANT_INSTANCE
    if _ASSISTANT_INSTANCE is None:
        if _DEFAULT_TTL.exists():
            _ASSISTANT_INSTANCE = HybridAcademicAssistant(ttl_path=_DEFAULT_TTL)
        else:
            _ASSISTANT_INSTANCE = HybridAcademicAssistant(graph=_build_mock_graph())
    return _ASSISTANT_INSTANCE.answer_student_query(student_id, question)


if __name__ == "__main__":
    print("Testing HybridAcademicAssistant on mock graph...")
    res = answer_student_query(
        "STU02",
        "My CGPA is low and I failed CS201 earlier. Can I register for AI405 Reinforcement Learning?",
    )
    print(f"\nDecision: {res['decision']}")
    print(f"Grounded Answer:\n{res['final_answer']}")