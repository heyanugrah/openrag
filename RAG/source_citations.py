import re

def extract_sources(documents):

    sources = []
    for index, doc in enumerate(documents, start=1):

        source = {
            "source_id": index,
            "document_id": doc.metadata.get("document_id"),
            "chunk_id": doc.metadata.get("chunk_id"),
            "filename": doc.metadata.get("filename"),
            "tenant_id": doc.metadata.get("tenant_id"),
            "user_id": doc.metadata.get("user_id"),
        }

        if source not in sources:
            sources.append(source)

    return sources

# Example: answer = "Employees receive 20 days of leave [1]."
# and sources = [{"source_id": 1}, {"source_id": 2}] → Output: True; if the answer contains [3], output: False.
def validate_citations(answer: str, sources: list):

    valid_source_ids = {
        source["source_id"]
        for source in sources
    }

    cited_source_ids = {
        int(citation)
        for citation in re.findall(r"\[(\d+)\]", answer)
    }

    invalid_citations = cited_source_ids - valid_source_ids

    if invalid_citations:
        return False

    return True