# See app/modules/user/models.py for why these stay plain dicts rather than
# strict Pydantic response models — several fields are computed/aggregated
# in shapes that must match the old Flask controllers exactly.
