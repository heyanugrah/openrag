

def extract_sources(documents):

    sources = []
    for doc in documents:

        source = {
            "document_id": doc.metadata.get("document_id"),
            "chunk_id": doc.metadata.get("chunk_id"),
            "filename": doc.metadata.get("filename"),
        }

        if source not in sources:
            sources.append(source)

    return sources