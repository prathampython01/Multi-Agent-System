# Multi-Agent-System

adding .env

install requirements.txt

# creating config file 

using env variable with help of pydantic setting

# connect and store data into database

writing python script for database

# init the llm

set llm for embedding and chat

# add guardrails

# set Backend and observability

using fastapi set up the backend and use langfuse for observability

# frontend 

adding index.html  style.css  app.js

# Multi-Agent Customer Support System

An e-commerce support chatbot built with LangGraph. It answers order and policy questions, remembers facts the customer states, and pauses refunds until a human approves them.

## Features

- **Agent workflow:** supervisor, order, policy, approval and answer agents
- **Human in the loop:** refunds wait for Approve or Reject
- **Policy search:** Gemini embeddings stored in Pinecone
- **Memory:** customer facts in PostgreSQL and Pinecone, scoped to a thread
- **Guardrails:** regex checks plus NeMo Guardrails on input
- **Observability:** Langfuse traces and an event panel in the web page

## Tech stack

FastAPI, LangGraph, Groq (`openai/gpt-oss-120b`), Gemini embeddings (`gemini-embedding-2`), Pinecone, PostgreSQL, NeMo Guardrails, Langfuse, plain HTML/CSS/JavaScript.

## How it works

```mermaid
flowchart TD
    A[User message] --> B[Guardrails]
    B --> C[Fact extraction and save]
    C --> D[Supervisor]
    D -->|status| E[Order agent]
    D -->|refund| E
    D -->|policy| F[Policy agent]
    D -->|memory or general| G[Answer agent]
    E -->|status| G
    E -->|refund| F
    F -->|refund with order| H[Approval agent: waits for human]
    F -->|otherwise| G
    H --> G
```

## Project structure

```text
app/
  main.py              API endpoints
  config.py            Settings from .env
  db.py                PostgreSQL tables and queries
  agents/workflow.py   LangGraph workflow
  services/            llm, guardrails, facts, vector
  templates/           index.html
  static/              app.js, style.css
data/                  Sample orders and policies
rails/                 NeMo Guardrails configuration
```

## Setup

### Requirements

- Python 3.10 or newer
- A PostgreSQL database
- API keys for Groq, Google AI (Gemini), Pinecone and Langfuse

### Install

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows

pip install -r requirements.txt
pip install "psycopg[binary]" langgraph-checkpoint-postgres jinja2 pydantic-settings
```

### Configure

Create a `.env` file in the project root. Never commit it.

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME

GROQ_API_KEY=your_groq_key
GOOGLE_API_KEY=your_google_key
PINECONE_API_KEY=your_pinecone_key

LANGFUSE_PUBLIC_KEY=your_public_key
LANGFUSE_SECRET_KEY=your_secret_key
LANGFUSE_BASE_URL=https://us.cloud.langfuse.com
```

Optional settings and their defaults:

| Variable | Default |
|---|---|
| `CHAT_MODEL` | `openai/gpt-oss-120b` |
| `EMBEDDING_MODEL` | `gemini-embedding-2` |
| `PINECONE_INDEX_NAME` | `multi-agent-support` |
| `PINECONE_CLOUD` | `aws` |
| `PINECONE_REGION` | `us-east-1` |
| `ENABLE_NEMO` | `true` |

### Run

From the project root:

```bash
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. On startup the app creates the database tables, loads the sample data and indexes the policies in Pinecone (creating the index if needed).

## Try it

| Message | What happens |
|---|---|
| `Where is ORD-1002?` | Shows order status and amount |
| `What is your refund policy?` | Answers from the policy documents |
| `I want a refund for ORD-1002` | Waits for human approval |
| `My name is Ravi`, then `What is my name?` | Recalls the saved fact |

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Web page |
| POST | `/api/chat` | Send `{"question": "...", "thread_id": null}` |
| POST | `/api/approve` | Send `{"thread_id": "...", "approved": true}` |
| GET | `/api/events/{thread_id}` | Agent events |
| GET | `/api/history/{thread_id}` | Recent messages |
| GET | `/api/memory/{thread_id}` | Saved facts |
| GET | `/api/refund-requests/{thread_id}` | Refund requests |
| GET | `/api/orders` | All orders |
| GET | `/api/knowledge` | Policy titles |
| GET | `/api/health` | Health check |

## Known limitations

- This is a demo. The API has no authentication.
- No real payment is made. Approval only updates the database.
- `Refund ORD-1002` is treated as a general message. Write `I want a refund for ORD-1002`.
- The return window for delivered orders is not checked.
