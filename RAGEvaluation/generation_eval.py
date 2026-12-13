import os
import asyncio
from datetime import datetime, timezone
from dotenv import load_dotenv
from pymongo import MongoClient
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase
from deepeval.metrics import FaithfulnessMetric, AnswerRelevancyMetric
from rag_security.provider_policy import get_local_ollama_url

load_dotenv()

# Connect to your running MongoDB container
mongo_client = MongoClient(os.getenv("MONGODB_URL", "mongodb://localhost:27017/"))
generation_eval_collection = mongo_client["openrag"]["generation_evaluations"]

# Initialize local Ollama (qwen2.5:7b) as the DeepEval Judge
local_judge = OllamaModel(
    model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
    base_url=get_local_ollama_url(),
    temperature=0.0
)

async def evaluate_generation_async  (
    thread_id: str,
    query: str,
    actual_output: str,
    retrieval_context: list[str]
):
    """
    Step 2: Asynchronously evaluates LLM faithfulness (no hallucinations)
    and answer relevancy, then logs to MongoDB.
    """
    if not retrieval_context:
        return

    try:
        test_case = LLMTestCase(
            input=query,
            actual_output=actual_output,
            retrieval_context=retrieval_context
        )

        faithfulness = FaithfulnessMetric(
            threshold=0.7,
            model=local_judge,
            include_reason=True
        )
        answer_relevancy = AnswerRelevancyMetric(
            threshold=0.7,
            model=local_judge,
            include_reason=True
        )

        # Run both generation metrics concurrently
        await asyncio.gather(
            faithfulness.a_measure(test_case),
            answer_relevancy.a_measure(test_case)
        )

        generation_eval_collection.insert_one({
            "thread_id": thread_id,
            "query": query,
            "actual_output": actual_output,
            "retrieval_context": retrieval_context,
            "faithfulness": {
                "score": faithfulness.score,
                "passed": faithfulness.is_successful(),
                "reason": faithfulness.reason
            },
            "answer_relevancy": {
                "score": answer_relevancy.score,
                "passed": answer_relevancy.is_successful(),
                "reason": answer_relevancy.reason
            },
            "timestamp": datetime.now(timezone.utc)
        })
        print(
            f"[Step 2: Generation Eval Saved] Thread: {thread_id} | "
            f"Faithfulness: {faithfulness.score} | Relevancy: {answer_relevancy.score}"
        )

    except Exception as e:
        print(f"[Step 2: Generation Eval Error] {e}")