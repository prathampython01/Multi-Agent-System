

import hashlib
import time
from functools import lru_cache

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pinecone import Pinecone, ServerlessSpec

from app.config import get_settings

DIM = 3072
POLICY = "company-policy"
MEMORY = "customer-memory"


def secret(value): #return plain text from setting
    """Return plain text for both str and SecretStr settings."""
    return value.get_secret_value() if hasattr(value, "get_secret_value") else value


@lru_cache(maxsize=1)
def client(): #create pinecone connection
    key = secret(get_settings().pinecone_api_key)
    if not key:
        raise RuntimeError("PINECONE_API_KEY is required")
    return Pinecone(api_key=key)


@lru_cache(maxsize=1)
def embedder():  # creates the Gemini embedding model
    s = get_settings()
    return GoogleGenerativeAIEmbeddings(
        model=s.embedding_model, api_key=secret(s.google_api_key)
    )


def embedding(text):  
    vector = embedder().embed_query(text, output_dimensionality=DIM)
    if len(vector) != DIM:
        raise RuntimeError("Embedding dimension mismatch")
    return vector


@lru_cache(maxsize=1)
def index():
    s = get_settings()
    pc = client()
    name = s.pinecone_index_name
    if name not in pc.list_indexes().names():
        pc.create_index(
            name=name,
            dimension=DIM,
            metric="cosine",
            spec=ServerlessSpec(cloud=s.pinecone_cloud, region=s.pinecone_region),
        )
    for _ in range(60):
        info = pc.describe_index(name)
        if info.dimension != DIM:
            raise RuntimeError(f"Index dimension is {info.dimension}; expected {DIM}")
        if info.status["ready"]:
            return pc.Index(name)
        time.sleep(2)
    raise RuntimeError("Pinecone index not ready within 120 seconds")


def policies(docs):
    vectors = []
    for doc in docs:
        content = f"{doc['title']}\n{doc['body']}"
        vectors.append(
            {
                "id": str(doc["id"]),
                "values": embedding(content),
                "metadata": {"text": content, "title": doc["title"]},
            }
        )
    if vectors:
        index().upsert(vectors=vectors, namespace=POLICY)
    return {"indexed": len(vectors), "namespace": POLICY}


def search(question, namespace, top_k, **kwargs):
    result = index().query(
        vector=embedding(question),
        top_k=top_k,
        include_metadata=True,
        namespace=namespace,
        **kwargs,
    )
    return [
        m.metadata["text"]
        for m in result.matches
        if m.metadata and m.metadata.get("text")
    ]


def search_policies(question, top_k=4):
    return search(question, POLICY, top_k)


def upsert_fact(thread_id, key, value):
    """A stable vector ID overwrites the old preference; scoped by thread."""
    text = f"{key}: {value}"
    vector_id = hashlib.sha256(f"{thread_id}:{key}".encode()).hexdigest()
    index().upsert(
        vectors=[
            {
                "id": vector_id,
                "values": embedding(text),
                "metadata": {"text": text, "thread_id": thread_id, "key": key},
            }
        ],
        namespace=MEMORY,
    )


def search_memories(thread_id, question, top_k=5):
    return search(question, MEMORY, top_k, filter={"thread_id": {"$eq": thread_id}})
