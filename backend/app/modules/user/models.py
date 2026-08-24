# Request/response bodies for the `user` module.
#
# Deliberately NOT using strict Pydantic models for JSON request bodies here:
# the original Flask controllers accept multiple possible key names for the
# same field (e.g. "fullName" or "name", "jobRole" or "job_role" elsewhere)
# and return deliberately "loose" merged dicts (e.g. update_profile returns
# both a nested "user" object AND the same fields flattened at the top level,
# which the frontend or other future consumers may depend on). Pydantic
# response_model validation would silently strip that duplication. Router
# handlers accept `payload: dict = Body(...)` and services replicate the
# exact same `.get()` fallback chains the Flask controllers used, so the
# request/response contract is byte-for-byte unchanged.
