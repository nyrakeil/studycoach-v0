# Owner: A
"""Model selection and per-model parameters. Single source: app/services/claude_models.py
(kept there so the v0 code path is unchanged; this module is the v1 import path)."""
from app.services.claude_models import (  # noqa: F401
    ModelProfile,
    build_request_params,
    get_model_profile,
    resolve_model,
)
