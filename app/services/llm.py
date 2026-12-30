from functools import lru_cache
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage
from app.config import get_settings


@lru_cache(maxsize=1)
def chat_model():
    settings = get_settings()
    return ChatGroq(
        model=settings.chat_model,
        api_key=settings.groq_api_key,
    )


def respond(system, question):
    output = (
        chat_model()
        .invoke([SystemMessage(content=system), HumanMessage(content=question)])
        .content
    )
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        return "".join(
            x if isinstance(x, str) else x.get("text", "") for x in output
        ).strip()
    return str(output)
