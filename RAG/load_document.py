import os
from langchain_community.document_loaders import TextLoader, PyPDFLoader, Docx2txtLoader

def load_files(filepath):
    ext = os.path.splitext(filepath)[-1].lower()

    if ext == '.txt':
        loader = TextLoader(filepath)
    elif ext == ".pdf":
        loader = PyPDFLoader(filepath)
    elif ext in [".doc", ".docx"]:
        loader = Docx2txtLoader(filepath)
    else:
        raise ValueError(f"Unsupported file type: {ext}. Only TXT, PDF, and DOCX are supported.")

    return loader.load()