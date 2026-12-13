
#not using native cachae support  shifted to PortKey inbuil caching suystem and llm providers for semantic caching

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.globals import set_llm_cache
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from RAG.tools import get_all_tools
from langchain_community.cache import RedisCache
import redis
import os
from portkey_ai import createHeaders
from rag_security.provider_policy import get_local_ollama_url

load_dotenv()

# 1. Connect to your local Redis Docker container
redis_client = redis.Redis.from_url(os.getenv("REDIS_URL"))
# 2. Enable Redis Caching globally (replace the SQLite line)
set_llm_cache(RedisCache(redis_=redis_client))

async def get_rag_agent():

    #1. Initialize the generative LLM
    llm = ChatOllama(
        model=os.getenv("LLM_MODEL"),
        base_url=get_local_ollama_url(),
        temperature=0
    )

    # 2. Load all tools from your new tools registry
    tools = await get_all_tools()

    # 3. Create and return the agent
    agent = create_agent(
        model=llm,
        tools=tools
    )
    return agent