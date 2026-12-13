import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from pymongo import MongoClient
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase
from deepeval.metrics import ContextualRelevancyMetric
from rag_security.provider_policy import get_local_ollama_url


'''
Create RAG/retrieval_eval.py to evaluate your Qdrant and reranker chunks (or MCP database outputs)
asynchronously using ContextualRelevancyMetric and store the score in your MongoDB container
 (mongodb://localhost:27017/):
'''

load_dotenv()

# Connect to your running MongoDB container
mongo_client = MongoClient(os.getenv("MONGODB_URL", "mongodb://localhost:27017/"))
retrieval_eval_collection = mongo_client["openrag"]["retrieval_evaluations"]

# Initialize local Ollama (qwen2.5:7b) as the DeepEval Judge
local_judge = OllamaModel(
    model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
    base_url=get_local_ollama_url(),
    temperature=0.0
)

async def evaluate_retrieval_async(
    thread_id: str,
    query:str,
    actual_output:str,
    retrieval_context: list[str]
):
    """
        Step 1: Asynchronously evaluates whether the chunks retrieved from Qdrant/Reranker
        or MCP tools are relevant to the user's query, then logs to MongoDB.
    """
    if not retrieval_context:
        return

    try:
        test_case = LLMTestCase(
            input=query,
            actual_output=actual_output,
            retrieval_context=retrieval_context
        )

        contextual_relevancy = ContextualRelevancyMetric(
            threshold=0.7,
            model=local_judge,
            include_reason=True
        )

        # Non-blocking async evaluation
        await contextual_relevancy.a_measure(test_case)

        retrieval_eval_collection.insert_one({
            "thread_id": thread_id,
            "query": query,
            "retrieval_context": retrieval_context,
            "contextual_relevancy_score": contextual_relevancy.score,
            "passed": contextual_relevancy.is_successful(),
            "reason": contextual_relevancy.reason,
            "timestamp": datetime.now(timezone.utc)
        })
        print(f"[Step 1: Retrieval Eval Saved] Thread: {thread_id} | Score: {contextual_relevancy.score}")

    except Exception as e:
        print(f"[Step 1: Retrieval Eval Error] {e}")