"""The math worker process: one JSON request per line in, one JSON answer per line out.

Run as ``python -m stem_tutor.tools.mathematics.worker``; see ``client.py``.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from stem_tutor.tools.mathematics.engine import OPERATIONS
from stem_tutor.tools.mathematics.parser import MathError


def handle(request: dict[str, Any]) -> dict[str, Any]:
    try:
        answer, data = OPERATIONS[request["op"]](**request["args"])
        return {"answer": answer, "data": data}
    except MathError as e:
        return {"error": str(e)}
    except Exception as e:
        # SymPy raises many different errors on input it can't handle. The type goes
        # back for the log; the student gets a plain message.
        return {"error": "I couldn't work that one out.", "detail": f"{type(e).__name__}: {e}"}


def main() -> None:
    # Anything SymPy prints must not end up between the answers.
    out, sys.stdout = sys.stdout, sys.stderr
    for line in sys.stdin:
        out.write(json.dumps(handle(json.loads(line))) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
