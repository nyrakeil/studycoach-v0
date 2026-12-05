"""
Interface stand-ins (S-003) so each engine can build against the other before
the real implementation exists (API_CONTRACTS §1 "Mocks", TEAM_WORKSPACE §3).

  stubs/llm.py            A  (call_structured)
  stubs/intelligence.py   A  (taxonomy, diagnosis, memory, traces)
  stubs/knowledge.py      B  (retrieval, citations, graph)      - shipped by B
  stubs/learning.py       B  (mastery, assessment, grading)     - shipped by B

Stubs have the exact §4 signatures, touch no database and call no API. They are
for tests and local integration only: production code must never import them
(enforced by tests/test_contracts.py).
"""
