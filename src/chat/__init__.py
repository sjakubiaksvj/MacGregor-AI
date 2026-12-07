"""Ask the audit: a grounded, tool-using chat over the Quote Audit findings.

The chat never computes numbers itself. Tools in ``tools.py`` read ``outputs/findings.json`` (the same data the page
shows), ``guardrails.py`` checks the question before the model sees it and the answer before the user sees it, and
``agent.py`` runs the loop. ``server.py`` serves the report and the ``/api/chat`` endpoint on localhost.
"""
