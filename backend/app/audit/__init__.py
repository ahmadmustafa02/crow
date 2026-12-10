"""Hash-chained, append-only audit log.

Every module that changes state records it here::

    from app import audit

    await audit.write(session, actor="agent:investigator", action="diagnosis.recorded",
                      case_id=case.id, detail={"labels": ["stuck"], "confidence": "0.94"})
"""

from app.audit.writer import write

__all__ = ["write"]
