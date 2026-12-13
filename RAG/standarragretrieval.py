import os

from langchain_core.prompts import PromptTemplate
from langchain_classic.chains import create_retrieval_chain
from langchain_classic.chains.combine_documents import create_stuff_documents_chain
from langchain_qdrant import QdrantVectorStore
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama
from rag_security.provider_policy import get_local_ollama_url, get_local_qdrant_url

'''
This is to showcase standard RAG retrieval not using inside the project
'''

def get_standard_rag_chain(llm, retriever):

    # 1. Create a strict instruction template
    prompt = PromptTemplate.from_template("""
    
    You are a document assistant. Use ONLY the following context to answer the question.
    If the answer is not in the context, say "I don't know."

    Context:
    {context}

    Question: {input}
    """)

    # 2. Create a chain that stuffs the retrieved chunks into the {context} variable
    document_chain = create_stuff_documents_chain(llm, prompt)

    # 3. Create the final chain that automatically runs the retriever first
    rag_chain = create_retrieval_chain(retriever, document_chain)

    return rag_chain

def connect():

    # 1. Initialize LLM
    llm = ChatOllama(
        model="qwen2.5:7b",
        base_url=get_local_ollama_url(),
        temperature=0
    )

    # 2. Initialize embedding model
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )

    # 3. Connect to existing Qdrant database
    vector_store = QdrantVectorStore.from_existing_collection(
        embedding=embeddings,
        collection_name=os.getenv("COLLECTION_NAME", "knowledge_base"),
        url=get_local_qdrant_url()
    )

    # 4. Create retriever
    retriever = vector_store.as_retriever(
        search_type="similarity",
        search_kwargs={"k": 4}
    )

    # 5. Create RAG chain
    rag_chain = get_standard_rag_chain(llm, retriever)

    # 6. Ask a question
    question = "What are the key points in the uploaded documents?"

    response = rag_chain.invoke({
        "input": question
    })

    # 7. Print answer
    print("Question:", question)
    print("Answer:", response["answer"])

    # 8. Print retrieved documents
    print("\nRetrieved Documents:")

    for doc in response["context"]:
        print(doc.page_content)
        print("--------------------")


