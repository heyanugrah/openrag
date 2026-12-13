import os
import json
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from portkey_ai import createHeaders
from RAG.tools import get_all_tools
from mongoDb.mongo_connect import mongo_memory_saver
from rag_security.pii_middleware import create_pii_middleware
from rag_security.pii_vault import PIITokenVault

load_dotenv()

# 1. Define caching rules for the Gateway
portkey_config = {
    "cache": {
        "mode": "semantic",  # Tells Gateway to run Exact-Match -> Semantic -> LLM
    }
}

# 1. Update the Portkey headers
portkey_headers = createHeaders(
    provider= os.getenv("LLM_PROVIDER"),
    custom_host=os.getenv("OLLAMA_INTERNAL_URL", "http://host.docker.internal:11434"),
    config=json.dumps(portkey_config) # Keep your caching config
)


async def get_rag_agent(vault: PIITokenVault):

    print("Port key Based Logic")
    
    # 3. Dynamic Gateway URL
    llm = ChatOpenAI(
        model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
        base_url=os.getenv("PORTKEY_GATEWAY_URL"),
        api_key=os.getenv("PROVIDER_API_KEY"),
        default_headers=portkey_headers,
        temperature=0
    )

    tools = await get_all_tools()

    # 4. Create the agent
    agent = create_agent(
        model=llm,
        tools=tools,
        middleware=create_pii_middleware(vault),
        checkpointer=mongo_memory_saver,
    )
    return agent