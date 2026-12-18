
import json
import re


def extract_sources(documents):
    sources = []
    seen_chunks = set()

    for doc in documents:
        document_id = doc.metadata.get("document_id")
        chunk_id = doc.metadata.get("chunk_id")

        chunk_key = (document_id, chunk_id)

        if chunk_key in seen_chunks:
            continue

        seen_chunks.add(chunk_key)

        source = {
            "source_id": len(sources) + 1,
            "document_id": document_id,
            "chunk_id": chunk_id,
            "filename": doc.metadata.get("filename"),
            "tenant_id": doc.metadata.get("tenant_id"),
            "user_id": doc.metadata.get("user_id"),
        }

        sources.append(source)

    return sources


def validate_citations(answer: str, sources: list):
    valid_source_ids = {
        source["source_id"]
        for source in sources
    }

    cited_source_ids = {
        int(citation)
        for citation in re.findall(r"\[(\d+)\]", answer)
    }

    if not cited_source_ids:
        return False

    invalid_citations = cited_source_ids - valid_source_ids

    return not invalid_citations


def extract_claims(llm, answer: str):
    prompt = f"""
    Extract every factual claim from the following answer.

    A factual claim is any statement that can be verified
    using evidence.

    Rules:
    1. Extract every factual claim separately.
    2. Include the citation IDs associated with each claim.
    3. If a factual claim has no citation, use an empty list.
    4. Do not omit any factual claim.
    5. Ignore greetings and non-factual opinions.

    Return ONLY valid JSON in this format:

    {{
        "claims": [
            {{
                "claim": "Factual claim",
                "citations": [1]
            }}
        ]
    }}

    Answer:
    {answer}
    """

    try:
        response = llm.invoke(prompt)

        content = str(response.content).strip()

        # Remove JSON markdown fences if present.
        content = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            content,
            flags=re.IGNORECASE
        )

        data = json.loads(content)

        claims = data.get("claims")

        if not isinstance(claims, list):
            return None

        validated_claims = []

        for item in claims:
            if not isinstance(item, dict):
                return None

            claim = item.get("claim")
            citations = item.get("citations")

            if not isinstance(claim, str) or not claim.strip():
                return None

            if not isinstance(citations, list):
                return None

            if not all(
                isinstance(citation, int) and not isinstance(citation, bool)
                for citation in citations
            ):
                return None

            validated_claims.append({
                "claim": claim.strip(),
                "citations": list(set(citations))
            })

        return validated_claims

    except Exception as e:
        print(f"Claim extraction failed: {e}")
        return None


def verify_individual_claim(llm, claim: str, source_context: str):
    prompt = f"""
    Verify whether the following claim is supported by
    the provided source evidence.

    Claim:
    {claim}

    Source evidence:
    {source_context}

    Rules:
    1. Use ONLY the provided source evidence.
    2. Do not use general knowledge.
    3. The evidence must directly support the claim.
    4. If the evidence is insufficient, return UNSUPPORTED.

    Return ONLY one of these labels:
    SUPPORTED
    UNSUPPORTED
    """

    try:
        response = llm.invoke(prompt)

        decision = str(response.content).strip().upper()
        decision = decision.rstrip(".")

        return decision == "SUPPORTED"

    except Exception as e:
        print(f"Individual claim verification failed: {e}")
        return False


def verify_claims_supported(
    llm,
    answer: str,
    sources: list,
    documents: list
):
    # Reject if required data is missing.
    if not answer or not sources or not documents:
        return False

    # Extract factual claims from the generated answer.
    claims = extract_claims(llm, answer)

    if not claims:
        return False

    # Create source ID lookup.
    source_lookup = {
        source["source_id"]: source
        for source in sources
    }

    # Map document and chunk IDs to retrieved documents.
    # setdefault preserves the first occurrence.
    document_lookup = {}

    for doc in documents:
        chunk_key = (
            doc.metadata.get("document_id"),
            doc.metadata.get("chunk_id")
        )

        document_lookup.setdefault(chunk_key, doc)

    # Verify every factual claim independently.
    for item in claims:

        claim = item["claim"]
        citations = item["citations"]

        # Reject factual claims without citations.
        if not citations:
            return False

        source_context_parts = []

        for citation_id in citations:

            source = source_lookup.get(citation_id)

            # Reject unknown citation IDs.
            if source is None:
                return False

            chunk_key = (
                source["document_id"],
                source["chunk_id"]
            )

            doc = document_lookup.get(chunk_key)

            # Reject if the cited document cannot be found.
            if doc is None:
                return False

            source_context_parts.append(
                f"Source [{citation_id}]:\n"
                f"{doc.page_content}"
            )

        source_context = "\n\n".join(source_context_parts)

        # Verify the claim against its cited evidence.
        is_supported = verify_individual_claim(
            llm,
            claim,
            source_context
        )

        if not is_supported:
            return False

    return True
