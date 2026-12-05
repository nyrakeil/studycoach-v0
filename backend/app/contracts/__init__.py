"""
Shared Pydantic contracts between the intelligence engine (A) and the
knowledge/learning engine (B). Canonical description: docs/API_CONTRACTS.md §3-§4.

Ownership (docs/TEAM_WORKSPACE.md §2):
  common.py                                   A (P), B (S)
  llm.py, diagnosis.py, memory.py,
  orchestration.py, trace.py                  A
  retrieval.py, knowledge.py, mastery.py,
  assessment.py                               B

Rules: import contracts, never another engine's internals. Changing a contract
needs the other developer's 👍 and an API_CONTRACTS.md update in the same PR.
"""
