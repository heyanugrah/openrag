from langchain_text_splitters import RecursiveCharacterTextSplitter
from RAG.load_document import DocumentExtractionError

def chunk_documents(docs):
    if not docs or not any(doc.page_content.strip() for doc in docs):
        raise DocumentExtractionError(
            "Document extraction produced no text to index."
        )

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
        separators=["\n\n","\n"," ",""]
    )
    chunks = text_splitter.split_documents(docs)
    if not chunks or any(not chunk.page_content.strip() for chunk in chunks):
        raise DocumentExtractionError(
            "Document chunking produced empty content; the file was not indexed."
        )
    return chunks

