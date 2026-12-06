"""
Neuro-Symbolic Hybrid QA Pipeline for Group 1 (Resilient Edition):
1. Parses natural-language student queries into structured intents via Pydantic schema,
   with automatic model fallback (gemini-2.5-flash -> gemini-2.5-flash-lite) and regex backup.
2. Executes deterministic SPARQL retrieval + OWL/Rule-based deduction (AcademicReasoner).
3. Generates an explanation strictly grounded in retrieved facts and fired rules.
"""

import os
import re
import time
from pathlib import Path
from typing import Literal, Optional
from dotenv import load_dotenv
from google import genai
from google.genai.errors import APIError
from pydantic import BaseModel, Field
from rdflib import Graph

from src.schema_contract import build_empty_response
from src.reasoner import AcademicReasoner, _build_mock_graph
from src.sparql_queries import (
    query_student_profile,
    query_passed_courses,
    query_failed_core_courses,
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
        self.models = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
        self.reasoner = AcademicReasoner(ttl_path=ttl_path, graph=graph)

    def _parse_intent(self, question: str) -> QueryIntent:
        """Stage 1: Translate natural language into structured intent with model + regex fallback."""
        prompt = (
            "Extract the academic advising intent and target course code (if mentioned) "
            f"from this student question:\n\nQuestion: \"{question}\""
        )
        for model_name in self.models:
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_schema": QueryIntent,
                        "temperature": 0.0,
                    },
                )
                return QueryIntent.model_validate_json(response.text)
            except APIError:
                time.sleep(0.5)
                continue

        # Deterministic fallback if Gemini API returns 503 across all models
        match = re.search(r"\b([A-Z]{2,4}\d{2,3})\b", question.upper())
        course_code = match.group(1) if match else None
        intent = "check_eligibility" if course_code else "academic_standing"
        return QueryIntent(intent=intent, target_course_code=course_code)

    def _generate_grounded_answer(self, question: str, reasoning_result: dict) -> str:
        """Stage 2: Generate explanation bounded by KRR proof traces with deterministic fallback."""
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
        for model_name in self.models:
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=evidence_block,
                    config={
                        "system_instruction": system_instruction,
                        "temperature": 0.1,
                    },
                )
                return response.text.strip()
            except APIError:
                time.sleep(0.5)
                continue

        # Deterministic proof summary fallback if LLM service is temporarily unavailable
        rules_summary = "\n".join(
            f"- **[{r['rule_id']}] {r['name']}:** {r['explanation']}"
            for r in reasoning_result["rules_fired"]
        )
        return (
            f"**Decision: {reasoning_result['decision']}** *(Generated via Symbolic Rule Fallback)*\n\n"
            f"{rules_summary}"
        )

    def answer_student_query(self, student_id: str, question: str) -> dict:
        """Main entry point matching src/schema_contract.py for Streamlit UI."""
        output = build_empty_response()
        parsed = self._parse_intent(question)

        if parsed.target_course_code:
            reasoning = self.reasoner.evaluate_enrollment(student_id, parsed.target_course_code)
            output.update(reasoning)
            output["final_answer"] = self._generate_grounded_answer(question, reasoning)
            return output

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