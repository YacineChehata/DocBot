"""Client LLM unique (API compatible OpenAI : Groq, Gemini, OpenAI, Ollama) + mode démo.

Consigne du projet : « gestion des erreurs d'appel API (timeout, quota, clé absente) ».
Chaque cas d'erreur est converti en exception typée, puis en réponse HTTP claire
(voir main.py). Les erreurs temporaires (429, 5xx, timeout) sont relancées avec
un délai croissant (backoff exponentiel).
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import Settings, get_settings

log = logging.getLogger("docbot.llm")
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    status_code = 502
    code = "llm_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class LLMConfigError(LLMError):
    status_code = 503
    code = "llm_not_configured"


class LLMAuthError(LLMError):
    status_code = 502
    code = "llm_auth_failed"


class LLMQuotaError(LLMError):
    status_code = 429
    code = "llm_quota_exceeded"


class LLMTimeoutError(LLMError):
    status_code = 504
    code = "llm_timeout"


class LLMUnavailableError(LLMError):
    status_code = 503
    code = "llm_unavailable"


class LLMRequestError(LLMError):
    """Requête refusée par le fournisseur (modèle retiré ou inconnu, paramètre invalide...)."""
    status_code = 502
    code = "llm_request_refused"


class LLMOutputError(LLMError):
    status_code = 502
    code = "llm_invalid_output"


# Erreurs qui rendent inutile la poursuite d'une génération (toutes les requêtes échoueraient).
FATAL_ERRORS = (LLMConfigError, LLMAuthError, LLMQuotaError, LLMUnavailableError, LLMRequestError)


def _provider_message(resp: httpx.Response) -> str:
    """Extrait le message d'erreur lisible renvoyé par le fournisseur."""
    try:
        err = resp.json().get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or err)[:400]
        if err:
            return str(err)[:400]
    except (ValueError, AttributeError):
        pass
    return resp.text[:400]


def extract_json(raw: str) -> dict:
    """Extrait l'objet JSON d'une réponse (tolère ```json ... ``` et texte autour)."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("aucun objet JSON trouvé dans la réponse")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("la réponse JSON n'est pas un objet")
    return data


class LLMClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.settings = settings or get_settings()
        self._transport = transport
        self._sleep = sleep

    @property
    def is_mock(self) -> bool:
        return self.settings.is_mock

    def _check_config(self) -> None:
        s = self.settings
        if s.llm_provider != "ollama" and not s.llm_api_key:
            raise LLMConfigError(
                "Aucune clé API n'est configurée pour le fournisseur "
                f"« {s.llm_provider} ». Renseignez LLM_API_KEY dans backend/.env "
                "ou utilisez LLM_PROVIDER=mock pour le mode démo."
            )

    def chat(self, messages: list[dict], temperature: float = 0.2, json_mode: bool | None = None) -> str:
        """Appel brut à /chat/completions avec relances et erreurs typées."""
        self._check_config()
        s = self.settings
        payload: dict = {"model": s.llm_model, "messages": messages, "temperature": temperature,
                         "max_tokens": s.llm_max_tokens}
        if s.llm_reasoning_effort:
            payload["reasoning_effort"] = s.llm_reasoning_effort
        if s.llm_json_mode if json_mode is None else json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if s.llm_api_key:
            headers["Authorization"] = f"Bearer {s.llm_api_key}"

        last_error: LLMError | None = None
        for attempt in range(s.llm_max_retries + 1):
            if attempt:
                delay = s.llm_retry_base_delay * (2 ** (attempt - 1))
                log.warning("Nouvelle tentative LLM %s dans %.1fs", attempt, delay)
                self._sleep(delay)
            try:
                with httpx.Client(timeout=s.llm_timeout, transport=self._transport) as http:
                    resp = http.post(f"{s.llm_base_url}/chat/completions", json=payload, headers=headers)
            except httpx.TimeoutException:
                last_error = LLMTimeoutError(
                    f"Le fournisseur IA n'a pas répondu dans le délai imparti ({s.llm_timeout:.0f} s).")
                continue
            except httpx.TransportError as exc:
                last_error = LLMUnavailableError(f"Impossible de joindre le fournisseur IA ({exc.__class__.__name__}).")
                continue

            if resp.status_code in (401, 403):
                raise LLMAuthError("La clé API a été refusée par le fournisseur IA (clé invalide ou expirée).")
            if resp.status_code == 429:
                last_error = LLMQuotaError(
                    "Quota ou limite de débit du fournisseur IA atteint. Réessayez dans quelques instants.")
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit() and attempt < s.llm_max_retries:
                    self._sleep(min(float(retry_after), 10.0))
                continue
            if resp.status_code >= 500:
                last_error = LLMUnavailableError(f"Le fournisseur IA est indisponible (HTTP {resp.status_code}).")
                continue
            if resp.status_code >= 400:
                detail = _provider_message(resp)
                if "json_validate_failed" in resp.text or "failed_generation" in resp.text:
                    # Le mode JSON du fournisseur a rejeté la génération : traité comme une sortie invalide.
                    raise LLMOutputError(f"Le fournisseur IA n'a pas produit de JSON valide : {detail}")
                raise LLMRequestError(
                    f"Le fournisseur IA a refusé la requête (HTTP {resp.status_code}, modèle « {s.llm_model} ») : "
                    f"{detail}. Vérifiez LLM_MODEL dans backend/.env.")

            try:
                content = resp.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                raise LLMOutputError("Réponse du fournisseur IA dans un format inattendu.")
            if not content or not content.strip():
                raise LLMOutputError("Le fournisseur IA a renvoyé une réponse vide.")
            return content

        assert last_error is not None
        raise last_error

    def complete_json(self, system: str, user: str, model_cls: type[T],
                      mock: Callable[[], dict] | None = None,
                      validate: Callable[[T], T] | None = None,
                      temperature: float = 0.2,
                      fallback: Callable[[str], T] | None = None) -> T:
        """Appel LLM + parsing JSON + validation Pydantic, avec une relance corrective."""
        if self.is_mock:
            if mock is None:
                raise LLMConfigError("Mode démo : aucune réponse simulée disponible pour cette tâche.")
            obj = model_cls.model_validate(mock())
            return validate(obj) if validate else obj

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        error = ""
        raw = ""
        for attempt in range(2):
            try:
                # 2e tentative sans le mode JSON du fournisseur (certains modèles le gèrent mal).
                raw = self.chat(messages, temperature=temperature, json_mode=None if attempt == 0 else False)
            except LLMOutputError as exc:
                error = exc.message
                log.warning("Génération JSON rejetée (tentative %s) : %s", attempt + 1, error)
                continue
            try:
                obj = model_cls.model_validate(extract_json(raw))
                return validate(obj) if validate else obj
            except (ValueError, ValidationError) as exc:
                error = str(exc)[:500]
                log.warning("Sortie LLM invalide (tentative %s) : %s | début de la réponse : %r",
                            attempt + 1, error, raw[:300])
                messages += [
                    {"role": "assistant", "content": raw[:4000]},
                    {"role": "user", "content": (
                        "Ta réponse ne respecte pas le schéma JSON demandé. Erreur de validation :\n"
                        f"{error}\nRéponds à nouveau avec UNIQUEMENT l'objet JSON corrigé, sans texte autour.")},
                ]
        if fallback and raw.strip():
            # Repli : le texte libre est accepté tel quel (puis validé par le schéma).
            try:
                obj = fallback(raw)
                return validate(obj) if validate else obj
            except (ValueError, ValidationError):
                pass
        raise LLMOutputError(f"La réponse de l'IA reste invalide après correction : {error}")
