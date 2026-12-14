import os
from DSEmp.employee_details import Employee
from dotenv import load_dotenv
from deepeval import evaluate
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase
from rag_security.provider_policy import get_local_ollama_url
from database import SessionLocal
from deepeval.metrics import (
    FaithfulnessMetric,
    AnswerRelevancyMetric,
    ContextualRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
)

load_dotenv()

local_judge = OllamaModel(
    model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
    base_url=get_local_ollama_url(),
    temperature=0.0
)

metrics = [
    FaithfulnessMetric(
        threshold=0.7,
        model=local_judge,
        include_reason=True
    ),

    AnswerRelevancyMetric(
        threshold=0.7,
        model=local_judge,
        include_reason=True
    ),

    ContextualRelevancyMetric(
        threshold=0.7,
        model=local_judge,
        include_reason=True
    ),

    ContextualPrecisionMetric(
        threshold=0.7,
        model=local_judge,
        include_reason=True
    ),

    ContextualRecallMetric(
        threshold=0.7,
        model=local_judge,
        include_reason=True
    )
]

test_case_1 = LLMTestCase(
    input="What is the minimum balance required for a Platinum account?",

    actual_output=(
        "The minimum daily balance required "
        "for a Platinum account is $10,000."
    ),

    expected_output=(
        "A minimum daily balance of $10,000 "
        "is required for Platinum accounts."
    ),

    retrieval_context=[
        "Platinum Tier Policy: Requires a minimum "
        "daily balance of $10,000 to waive monthly "
        "maintenance fees."
    ]
)


def create_test_case(employee_id):

    db = SessionLocal()
    try:
        employee = (
            db.query(Employee)
            .filter(Employee.id == employee_id)
            .first()
        )

        if not employee:
            raise ValueError("Employee not found")

        question = (
            f"What is the salary of {employee.name}? "
            f"Employee ID is {employee.id}"
        )
        actual_output, retrieved_docs = get_rag_response(question)
        expected_output = (
            f"{employee.name}, employee ID {employee.id}, "
            f"has a salary of {employee.salary}."
        )

        retrieval_context = [
            doc.page_content for doc in retrieved_docs
        ]
        return LLMTestCase(
            input=question,
            actual_output=actual_output,
            expected_output=expected_output,
            retrieval_context=retrieval_context
        )

    finally:
        db.close()

test_case = create_test_case(employee_id=2)
evaluate(
    test_cases=[test_case],
    metrics=metrics
)

