# Hidden acceptance tests

The reviewer agent runs these against each spec. The developer agents **never
see them**, so passing them shows the agent really solved the problem rather
than writing code that only passes its own tests.

One folder per spec `key` (set by the planner). `reset_api_rate_limit/` is not
used at first. Class 10 adds it through the eval flywheel, after a human
rejected a PR for having no rate limit.
