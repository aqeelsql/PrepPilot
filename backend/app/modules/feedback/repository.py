# `feedback` owns no MongoDB collection of its own — dashboard/history/
# insights/summary/report are all read-only views over `interview`'s data,
# fetched exclusively through `interview.service` (see service.py), never by
# querying interviewsessions/questions/answers directly here. This file
# exists for structural parity with the other modules' repository.py.
