"""Client BugTrack, sans dépendance (Python 3.9 ou plus). À copier dans l'application.

    bugtrack = BugTrack("https://bt.exemple.fr", "paddock", secret)
    bugtrack.token(personne.id, personne.nom, personne.email)   # jeton d'une personne, pour le widget
    bugtrack.report(erreur, version="0.17.2")                   # erreur automatique
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import traceback
import urllib.request


class BugTrack:
    def __init__(self, url: str, app: str, secret: str) -> None:
        self._url, self._app, self._secret = url.rstrip("/"), app, secret

    def token(self, person_id: str | int, name: str, email: str | None = None) -> str:
        """Jeton de dix minutes. À ne rendre qu'à la personne connectée elle-même."""
        return self._sign({"sub": str(person_id), "name": name, "email": email})

    def report(self, error: BaseException, version: str | None = None, context: dict | None = None,
               details: bool = True) -> None:
        """N'échoue jamais : signaler une erreur ne doit pas en provoquer une autre. Appel bloquant, 4 s au plus.

        `details=False` : ni message ni valeur, seulement le type de l'erreur et l'endroit du code. Pour une application
        dont les messages d'erreur peuvent contenir un secret.
        """
        try:
            if details:
                message = str(error) or type(error).__name__
                stack = "".join(traceback.format_exception(type(error), error, error.__traceback__))
            else:
                message, stack = _place(error)
            data = {
                "type": type(error).__name__[:160],
                "message": message[:2000],
                "stack": stack[-12000:],
                "app_version": version,
                "context": context,
            }
            request = urllib.request.Request(
                f"{self._url}/api/v1/errors",
                data=json.dumps(data, default=str).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self._sign({'scope': 'server'})}",
                },
            )
            urllib.request.urlopen(request, timeout=4).close()
        except Exception:  # noqa: BLE001, S110
            pass

    def _sign(self, claims: dict) -> str:
        payload = {**claims, "app": self._app, "exp": int(time.time()) + 600}
        body = ".".join(_b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "HS256"}, payload))
        return f"{body}.{_b64(hmac.new(self._secret.encode(), body.encode(), hashlib.sha256).digest())}"


def _place(error: BaseException) -> tuple[str, str]:
    """Endroit de l'erreur, du plus profond au plus général : fichiers, lignes et fonctions, rien d'autre."""
    frames = traceback.extract_tb(error.__traceback__)[::-1]
    here = os.path.dirname(os.path.abspath(__file__))
    own = [f for f in frames if f.filename.startswith(here) or not re.search(r"[/\\](site-packages|python3\.\d+)[/\\]", f.filename)]
    where = (own or frames or [None])[0]
    message = f"dans {os.path.basename(where.filename)}, {where.name}" if where else "endroit inconnu"
    if cause := error.__cause__ or error.__context__:
        message += f" (cause : {type(cause).__name__})"
    return message, "\n".join([message, *(f"{f.filename}:{f.lineno} {f.name}" for f in frames)])


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
