# app/memory/facts.py

import re
from typing import Literal

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

load_dotenv()

llm = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0,
    max_retries=2,
)


class Fact(BaseModel):
    key: str = Field(description="Short snake_case name for the fact")
    value: str = Field(description="The fact explicitly stated by the user")
    evidence: str = Field(description="Exact supporting text from the user's message")


class ExtractedFacts(BaseModel):
    facts: list[Fact] = Field(default_factory=list)


class MemoryIntent(BaseModel):
    intent: Literal["MEMORY", "GENERAL"]


fact_extractor = llm.with_structured_output(ExtractedFacts)

intent_classifier = llm.with_structured_output(MemoryIntent)


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def extract_facts(text: str) -> dict[str, str]:
    """
    Extract only facts explicitly stated by the user.
    """

    prompt = f"""
    Extract personal facts explicitly stated in the user's message.

    Rules:
    1. Extract only information directly stated by the user.
    2. Never guess or infer information.
    3. Do not extract questions as facts.
    4. Do not extract facts stated by the assistant.
    5. Return exact supporting text as evidence.
    6. Use short snake_case keys.
    7. If no facts are present, return an empty list.

    User message:
    {text}
    """

    result = fact_extractor.invoke(prompt)

    found = {}

    for fact in result.facts:
        key = fact.key.strip().lower()
        value = fact.value.strip()
        evidence = fact.evidence.strip()

        if not key or not value or not evidence:
            continue

        if normalize_text(evidence) not in normalize_text(text):
            continue

        if not re.fullmatch(r"[a-z][a-z0-9_]{0,49}", key):
            continue

        found[key] = value

    return found


def memory_question(question: str) -> bool:
    """
    Check whether a question requires retrieving
    previous personal facts or conversation history.
    """

    prompt = f"""
    Determine whether the user's question requires
    retrieving previously stored personal facts
    or conversation history.

    MEMORY:
    The answer requires information the user shared previously.

    GENERAL:
    The question can be answered without retrieving
    previous personal information or conversation history.

    User question:
    {question}
    """

    result = llm.invoke(
     f"{prompt}\n\nReply with only one word: MEMORY or OTHER. Do not call any tool.")
    return result.content.strip().upper().startswith("MEMORY")



def save_user_facts(thread_id: str, text: str) -> dict[str, str]:
    """
    Extract user facts and save them to Pinecone.
    """

    from app.services.vector import upsert_fact

    facts = extract_facts(text)

    for key, value in facts.items():
        upsert_fact(
            thread_id=thread_id,
            key=key,
            value=value,
        )

    return facts
