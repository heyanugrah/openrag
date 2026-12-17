import os
import json
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain_ollama import ChatOllama
from portkey_ai import createHeaders
from rag.tools import get_all_tools
from mongoDb.mongo_connect import mongo_memory_saver
from rag_security.pii_middleware import create_pii_middleware
from rag_security.pii_vault import PIITokenVault

load_dotenv()
portkey_config = {
    "cache": {
        "mode": "semantic",  # Tells Gateway to run Exact-Match -> Semantic -> LLM
    }
}

portkey_headers = createHeaders(

    provider= os.getenv("LLM_PROVIDER"),
    custom_host=os.getenv("OLLAMA_INTERNAL_URL", "http://host.docker.internal:11434"),
    config=json.dumps(portkey_config)
)

async def get_rag_agent(vault: PIITokenVault,tenant_id,user_id):

    provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    if provider == "ollama":
        llm = ChatOllama(
            model=os.getenv("LLM_MODEL", "qwen2.5:0.5b"),
            base_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
            temperature=0,
        )
    else:
        llm = ChatOpenAI(
            model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
            base_url=os.getenv("PORTKEY_GATEWAY_URL"),
            api_key=os.getenv("PROVIDER_API_KEY"),
            default_headers=portkey_headers,
            temperature=0,
        )
    tools = await get_all_tools(tenant_id=tenant_id,user_id=user_id)

    agent = create_agent(
        model=llm,
        tools=tools,
        middleware=create_pii_middleware(vault),
        checkpointer=mongo_memory_saver,
    )
    return agent
