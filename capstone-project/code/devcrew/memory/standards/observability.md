# Observability standard

## Logging
Use the standard logging module with a logger per module (logging.getLogger(__name__)).
No print statements in application code.

## Health checks
Every service exposes health() returning {"ok": True}. It must not call slow dependencies.
