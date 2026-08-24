# See app/modules/user/models.py for why request bodies here use plain
# `dict`/Form fields instead of strict Pydantic models: several endpoints
# accept dual key names (jobRole/job_role, questionId/question_id, ...) and
# multipart-or-JSON bodies exactly as the old Flask controllers did.
