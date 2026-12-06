# Pending B migrations (not on Alembic's version path)

`0004_documents_vectors` and `0005_assessment_mastery` are written against the agreed chain
(DATABASE_SCHEMA §6: 0004 revises **0003**, which is A's `misconceptions_memory`). Alembic can't load a
revision whose parent doesn't exist yet, so these files stay here until A-015 (`0003`) is merged
(D-031 #1). Then they move to `../versions/` unchanged, in one PR.

Until then, `tests/conftest.py` (B section, `b_pending_schema` fixture) applies their `upgrade()` on the
disposable test database after `alembic upgrade head` and runs `downgrade()` afterwards. The DDL is
tested; it's just not in the chain yet. **Never apply these by hand to a shared or production database.**
