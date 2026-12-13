import os
from dotenv import load_dotenv
from deepeval import evaluate
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase
from deepeval.metrics import (
    FaithfulnessMetric,
    AnswerRelevancyMetric,
    ContextualRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
)
from rag_security.provider_policy import get_local_ollama_url

from database import SessionLocal

load_dotenv()


# 1. Initialize your local Ollama model as the LLM-as-a-Judge
local_judge = OllamaModel(
    model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
    base_url=get_local_ollama_url(),
    temperature=0.0
)

# 2. Define evaluation metrics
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

# 3. Create evaluation test cases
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
        # 1. Fetch expected employee data from database
        employee = (
            db.query(Employee)
            .filter(Employee.id == employee_id)
            .first()
        )

        if not employee:
            raise ValueError("Employee not found")

        # 2. Generate question dynamically
        question = (
            f"What is the salary of {employee.name}? "
            f"Employee ID is {employee.id}"
        )

        # 3. Generate actual RAG response
        # Assumes your RAG function returns answer and documents
        actual_output, retrieved_docs = get_rag_response(question)

        # 4. Build expected answer dynamically
        expected_output = (
            f"{employee.name}, employee ID {employee.id}, "
            f"has a salary of {employee.salary}."
        )

        # 5. Capture retrieved context
        retrieval_context = [
            doc.page_content for doc in retrieved_docs
        ]

        # 6. Create DeepEval test case
        return LLMTestCase(
            input=question,
            actual_output=actual_output,
            expected_output=expected_output,
            retrieval_context=retrieval_context
        )

    finally:
        db.close()


# Run evaluation
test_case = create_test_case(employee_id=2)

evaluate(
    test_cases=[test_case],
    metrics=metrics
)

