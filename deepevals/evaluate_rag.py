import asyncio
import os
from dotenv import load_dotenv
from deepeval import evaluate
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase
from rag_security.provider_policy import get_local_ollama_url
from database import SessionLocal
from sqlalchemy import text
from langchain_core.messages import ToolMessage
from agent.agent import get_rag_agent
from rag_security.pii_vault import PIITokenVault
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

async def get_rag_response(question: str,tenant_id:str,user_id:str) -> tuple[str, list]:
    """Run one question through the active RAG agent for evaluation."""
    vault = PIITokenVault(
        user_id="deepeval",
        tenant_id=tenant_id,
        thread_id="deepeval",
    )
    agent = await get_rag_agent(vault,tenant_id,user_id)
    masked_question = await vault.mask_text(question)
    result = await agent.ainvoke(
        {"messages": [("user", masked_question)]},
        config={"configurable": {"thread_id": "deepeval"}},
    )
    messages = result["messages"]
    actual_output = await vault.mask_text(messages[-1].content)
    retrieved_docs = [
        str(message.content)
        for message in messages
        if isinstance(message, ToolMessage)
    ]
    return actual_output, retrieved_docs


def create_test_case(employee_id,tenant_id):
    db = SessionLocal()
    try:
        result = db.execute(
            text(
                "SELECT id, name, email, department, salary "
                "FROM employees WHERE id = :employee_id"
            ),
            {"employee_id": employee_id},
        )
        employee = result.mappings().first()

        if not employee:
            raise ValueError("Employee not found")

        question = (
            f"What is the salary of {employee.name}? "
            f"Employee ID is {employee.id}"
        )
        actual_output, retrieved_docs = asyncio.run(
            get_rag_response(question,user_id=employee_id,tenant_id=tenant_id)
        )
        expected_output = (
            f"{employee.name}, employee ID {employee.id}, "
            f"has a salary of {employee.salary}."
        )

        retrieval_context = [
            doc for doc in retrieved_docs
        ]
        return LLMTestCase(
            input=question,
            actual_output=actual_output,
            expected_output=expected_output,
            retrieval_context=retrieval_context
        )

    finally:
        db.close()

if __name__ == "__main__":
    test_case = create_test_case(employee_id=2,tenant_id="ABCcompany")
    evaluate(
        test_cases=[test_case],
        metrics=metrics,
    )

