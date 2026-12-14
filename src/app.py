"""
Interactive 3-Tab Explainability Dashboard for Group 1:
Tab 1: Hybrid Academic Advisor Chat + Live Proof Trace Inspector
Tab 2: Interactive PyVis Subgraph Explorer
Tab 3: Logical Rules & Knowledge Base Sandbox Inspector
"""

import tempfile
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from src.hybrid_qa import answer_student_query, HybridAcademicAssistant
from src.reasoner import _build_mock_graph
from src.sparql_queries import query_student_profile

st.set_page_config(
    page_title="Hybrid AI Academic Advisor (KRR + LLM)",
    page_icon="🎓",
    layout="wide",
)

TTL_PATH = Path(__file__).resolve().parent.parent / "ontology" / "university_kb.ttl"


@st.cache_resource
def get_assistant() -> HybridAcademicAssistant:
    if TTL_PATH.exists():
        return HybridAcademicAssistant(ttl_path=TTL_PATH)
    return HybridAcademicAssistant(graph=_build_mock_graph())


def get_available_students(assistant: HybridAcademicAssistant) -> dict[str, str]:
    """Query the active RDF graph for all Student URIs and names."""
    query = """
    PREFIX bsai: <http://nust.edu.pk/krr/bsai#>
    PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
    SELECT ?s ?name ?cgpa WHERE {
        ?s rdf:type bsai:Student ;
           bsai:studentName ?name ;
           bsai:hasCGPA ?cgpa .
    } ORDER BY ?s
    """
    students = {}
    for row in assistant.reasoner.g.query(query):
        sid = str(row.s).split("#")[-1]
        students[sid] = f"{sid} — {row.name} (CGPA: {float(row.cgpa):.2f})"
    return students or {"STU01": "STU01 — Mock Student"}


def render_pyvis_subgraph(edges: list[tuple[str, str, str]]) -> str:
    """Render directed subgraph edges into standalone HTML for Streamlit."""
    net = Network(height="460px", width="100%", directed=True, bgcolor="#0e1117", font_color="white")
    net.barnes_hut(gravity=-3000, central_gravity=0.3, spring_length=140)

    added_nodes = set()
    for src, rel, dst in edges:
        if src not in added_nodes:
            color = "#4da6ff" if src.startswith("STU") else "#ffa64d"
            net.add_node(src, label=src, color=color, shape="dot", size=22)
            added_nodes.add(src)
        if dst not in added_nodes:
            color = "#ff6666" if rel in ("failedCourse", "ineligibleFor") else "#66cc99"
            net.add_node(dst, label=dst, color=color, shape="dot", size=20)
            added_nodes.add(dst)

        edge_color = "#ff4d4d" if rel in ("failedCourse", "ineligibleFor") else "#00cc88"
        net.add_edge(src, dst, label=rel, color=edge_color, arrows="to")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".html") as tmp:
        net.save_graph(tmp.name)
        return Path(tmp.name).read_text(encoding="utf-8")


# --- Header & Sidebar ---
st.title("🎓 Hybrid AI Academic Advisor")
st.caption("Neuro-Symbolic Question Answering Combining RDF/OWL Knowledge Graphs, Deductive Rules & Gemini LLM")

assistant = get_assistant()
kb_mode = "Full Knowledge Base (`university_kb.ttl`)" if TTL_PATH.exists() else "Built-in Mock Graph (Waiting for `university_kb.ttl`)"

with st.sidebar:
    st.header("Student Context")
    st.info(f"**Active KB:** {kb_mode}")
    student_map = get_available_students(assistant)
    selected_sid = st.selectbox(
        "Select Student Profile",
        options=list(student_map.keys()),
        format_func=lambda k: student_map[k],
    )

    st.markdown("---")
    st.subheader("Sample Prompts")
    sample_q = st.radio(
        "Quick-fill a test question:",
        [
            "Custom question...",
            "Can I enroll in CS320 Artificial Neural Networks this semester?",
            "My CGPA is low and I failed CS201. Can I register for AI405 Reinforcement Learning?",
            "What is my current academic standing and maximum allowed credit hours?",
            "Can I register for UNKNOWN99?",
        ],
    )

# --- 3-Tab Main Workspace ---
tab1, tab2, tab3 = st.tabs([
    "💬 1. Hybrid Advisor & Proof Trace",
    "🕸️ 2. Knowledge Subgraph Explorer",
    "📜 3. Rules & SPARQL Sandbox",
])

with tab1:
    default_text = "" if sample_q == "Custom question..." else sample_q
    question = st.text_area("Ask an academic advising or course eligibility question:", value=default_text, height=90)

    if st.button("Run Neuro-Symbolic Reasoning", type="primary") and question.strip():
        with st.spinner("Parsing intent, querying RDF graph, and executing deductive rules..."):
            result = answer_student_query(selected_sid, question)
            st.session_state["last_result"] = result

    if "last_result" in st.session_state:
        res = st.session_state["last_result"]
        decision = res["decision"]

        if decision == "ELIGIBLE":
            st.success(f"**Deterministic Decision:** {decision}")
        elif decision == "INELIGIBLE":
            st.error(f"**Deterministic Decision:** {decision}")
        elif decision == "INSUFFICIENT_DATA":
            st.warning(f"**Deterministic Decision:** {decision}")
        else:
            st.info(f"**Deterministic Decision:** {decision}")

        st.subheader("Grounded Advisor Response")
        st.markdown(res["final_answer"])

        st.markdown("---")
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("🔍 Retrieved Base Facts (KG)")
            for fact in res["retrieved_facts"] or ["No base facts retrieved."]:
                st.code(fact, language="turtle")

        with col2:
            st.subheader("⚡ Newly Inferred Facts (Rule Engine)")
            for inf in res["inferred_facts"] or ["No new triples inferred."]:
                st.code(inf, language="turtle")

        st.subheader("🧠 Auditable Logical Rule Trace")
        for rule in res["rules_fired"]:
            with st.expander(f"[{rule['rule_id']}] {rule['name']}", expanded=True):
                st.write(rule["explanation"])

with tab2:
    st.subheader("Traversed Knowledge Subgraph")
    if "last_result" in st.session_state and st.session_state["last_result"]["subgraph_edges"]:
        edges = st.session_state["last_result"]["subgraph_edges"]
        st.caption("Blue = Student | Orange = Course | Green = Passed / Eligible | Red = Failed / Ineligible")
        html_graph = render_pyvis_subgraph(edges)
        components.html(html_graph, height=480, scrolling=False)
    else:
        st.info("Run a course eligibility query in Tab 1 first to visualize the traversed prerequisite and student subgraph.")

with tab3:
    st.subheader("Executed SPARQL Query")
    if "last_result" in st.session_state and st.session_state["last_result"]["sparql_query"]:
        st.code(st.session_state["last_result"]["sparql_query"], language="sparql")
    else:
        st.code(query_student_profile(selected_sid).strip(), language="sparql")

    st.subheader("Implemented Deductive Rule Set (7 Rules)")
    st.markdown("""
    - **R1 (`R1_TRANSITIVE_PREREQ`):** Materializes multi-hop prerequisites via `owl:TransitiveProperty` closure (`owlrl`).
    - **R2 (`R2_PROBATION_CLASSIFICATION` / `R2_GOOD_STANDING`):** Classifies students with `CGPA < 2.00` into `bsai:ProbationStanding`.
    - **R3 (`R3_CREDIT_CAP_EXCEEDED` / `R3_CREDIT_CAP_OK`):** Enforces a 12-credit cap for probation students and 18-credit cap for good standing.
    - **R4 (`R4_MISSING_PREREQUISITES` / `R4_PREREQUISITES_MET`):** Verifies all direct and indirect prerequisites exist in `bsai:passedCourse`.
    - **R5 (`R5_REPEAT_CORE_PRIORITY`):** Blocks new `bsai:ElectiveCourse` enrollment if the student has any unrepeated failed `bsai:CoreCourse`.
    - **R6 (`R6_ELIGIBILITY_APPROVED` / `R6_ELIGIBILITY_DENIED`):** Synthesizes rule outcomes into `bsai:eligibleFor` or `bsai:ineligibleFor`.
    - **R7 (`R7_MISSING_DATA_GUARD`):** Gracefully halts inference and flags `INSUFFICIENT_DATA` when a student or course URI is absent from the KB.
    """)