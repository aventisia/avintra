import threading
import time
import jwt as pyjwt
import requests
from fastapi import HTTPException
from app.core.http_clients import requests_session
from app.core.logger import logger
from typing import Dict, Any
from urllib.parse import quote
import hashlib
from app.core.config import settings, workspace_api_url

PLATFORM_CREDENTIAL_TIMEOUT = (2, 5)
PLATFORM_CREDENTIAL_CACHE_SECONDS = 30
PLATFORM_CREDENTIAL_FAILURE_CACHE_SECONDS = 5

_platform_credential_cache: dict[tuple, tuple[float, Dict[str, Any] | None]] = {}
_platform_credential_cache_lock = threading.Lock()


def clear_platform_credential_cache() -> None:
    with _platform_credential_cache_lock:
        _platform_credential_cache.clear()


VAULT_CACHE_TTL_SECONDS = 300.0
VAULT_CACHE_MAX_ENTRIES = 1000


class VaultCredentialManager:
    _cache: dict[tuple, tuple[float, Dict[str, Any]]] = {}
    _cache_lock = threading.Lock()

    # Constructor: To initialize API URL and key (if any)
    def __init__(self, api_url: str | None = None):
        self.api_url = api_url or f"{workspace_api_url()}/vault-credential"

    @classmethod
    def clear_cache(cls) -> None:
        """Drop every cached secret, e.g. between tests or after a rotation."""

        with cls._cache_lock:
            cls._cache.clear()

    @classmethod
    def _cached(cls, key: tuple) -> Dict[str, Any] | None:
        now = time.monotonic()
        with cls._cache_lock:
            entry = cls._cache.get(key)
            if entry is None:
                return None
            expires_at, data = entry
            if expires_at <= now:
                cls._cache.pop(key, None)
                return None
            return data

    @classmethod
    def _store(cls, key: tuple, data: Dict[str, Any]) -> None:
        with cls._cache_lock:
            if len(cls._cache) >= VAULT_CACHE_MAX_ENTRIES:
                now = time.monotonic()
                expired = [k for k, (exp, _) in cls._cache.items() if exp <= now]
                for k in expired:
                    cls._cache.pop(k, None)
                while len(cls._cache) >= VAULT_CACHE_MAX_ENTRIES:
                    cls._cache.pop(next(iter(cls._cache)), None)
            cls._cache[key] = (time.monotonic() + VAULT_CACHE_TTL_SECONDS, data)

    @staticmethod
    def _cache_key(
        credential: str,
        jwt: str | None,
        env_type: str,
        tenant_id: str | None,
        space_id: str | None,
        api_url: str | None = None,
        list_models: bool = False,
        provider: str | None = None,
        model: str | None = None,
        capability: str | None = None,
    ) -> tuple:
        # IMPORTANT NOTE: the token is part of the key, so a cached secret never
        # crosses users even though the vault itself scopes by tenant and space.
        # The model-call binding is part of the key because the backend only
        # authorizes a tenant credential for the bound provider/model/capability.
        token = hashlib.sha256((jwt or "").encode()).hexdigest()
        return (
            credential,
            token,
            env_type,
            str(tenant_id or ""),
            str(space_id or ""),
            api_url or "",
            list_models,
            (provider or "").strip().lower(),
            (model or "").strip().lower(),
            (capability or "").strip().lower(),
        )

    def get_vault_credential_secret_by_name(
        self,
        credential: str,
        jwt: str | None = None,
        env_type: str = "dev",
        tenant_id: str | None = None,
        space_id: str | None = None,
        model_call: bool = False,
        list_models: bool = False,
        provider: str | None = None,
        model: str | None = None,
        capability: str | None = None,
    ) -> Dict[str, Any] | None:
        """
        Fetches vault credential details by its NAME from the API.

        Runtime credential resolution is ALWAYS keyed by the credential NAME
        (never by id/GUID). The backend scopes the lookup by tenant_id + space_id
        + env_type, so the credential_name + tenant_id combination must be unique.
        A successful lookup is cached for ``VAULT_CACHE_TTL_SECONDS``; failures
        are never cached. Model-call and model-listing lookups are never cached
        so every call revalidates provider, model and credential state with the
        workspace.

        :param credential: The NAME of the vault credential to retrieve.
        :param jwt: Optional JWT token for authorization.
        :param env_type: The deployment environment ("dev" or "prod") forwarded as X-Env-Type.
        :param tenant_id: The tenant id used to scope the credential lookup (X-Tenant-Id header).
        :param space_id: The space id used to scope the credential lookup (X-Space-Id header).
        :param model_call: True only at sites that run or attribute a model call; it attaches a short-lived token that lets the backend also resolve tenant-level credentials.
        :param list_models: True only when an admin lists a provider's models, before the credential is used by an enabled provider; the token then also reaches any tenant-level credential, and the backend still requires a tenant admin.
        :param provider: The provider bound to the model call, claimed as `prv` for tenant-credential authorization.
        :param model: The model bound to the model call, claimed as `mdl` for tenant-credential authorization.
        :param capability: The capability bound to the model call, claimed as `cap` for tenant-credential authorization.
        :return: A dictionary containing vault credential data or an error message.
        """
        if not credential:
            return None
        cacheable = not (model_call or list_models)
        key = None
        if cacheable:
            key = self._cache_key(
                credential,
                jwt,
                env_type,
                tenant_id,
                space_id,
                self.api_url,
                list_models,
                provider,
                model,
                capability,
            )
            cached = self._cached(key)
            if cached is not None:
                return dict(cached)
        data = self._get_vault_credential_secret_by_name(
            credential,
            jwt,
            env_type=env_type,
            tenant_id=tenant_id,
            space_id=space_id,
            model_call=model_call,
            list_models=list_models,
            provider=provider,
            model=model,
            capability=capability,
        )
        if data:
            if key is not None:
                self._store(key, data)
            return dict(data)
        return data

    def get_platform_model_credential(
        self,
        provider: str,
        jwt: str = None,
        env_type: str = "dev",
        tenant_id: str = None,
        space_id: str = None,
    ) -> Dict[str, Any] | None:
        """
        Fetches the platform-level credential for a model provider, or None when
        the platform has none or the lookup fails, so the caller falls back to
        the environment keys instead of failing the model call.
        """
        if not provider:
            return None

        cache_key = (self.api_url, provider, str(tenant_id or ""), env_type)
        now = time.monotonic()
        with _platform_credential_cache_lock:
            cached = _platform_credential_cache.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]

        credential, cache_seconds = self._fetch_platform_model_credential(
            provider, jwt, env_type, tenant_id, space_id
        )
        with _platform_credential_cache_lock:
            _platform_credential_cache[cache_key] = (now + cache_seconds, credential)
        return credential

    def _fetch_platform_model_credential(
        self,
        provider: str,
        jwt: str | None,
        env_type: str,
        tenant_id: str | None,
        space_id: str | None,
    ) -> tuple[Dict[str, Any] | None, int]:
        headers = {
            "Content-Type": "application/json",
            "X-Env-Type": env_type,
            "X-Model-Call-Token": self._issue_model_call_token(f"platform:{provider}", tenant_id),
        }
        if tenant_id:
            headers["X-Tenant-Id"] = str(tenant_id)
        if space_id:
            headers["X-Space-Id"] = str(space_id)
        if jwt:
            headers["Authorization"] = f"Bearer {jwt}"

        try:
            response = requests.get(
                f"{self.api_url}/platform-model-credential/{quote(provider, safe='')}",
                headers=headers,
                timeout=PLATFORM_CREDENTIAL_TIMEOUT,
                verify=settings.SSL_VERIFY,
            )
            if response.status_code == 404:
                return None, PLATFORM_CREDENTIAL_CACHE_SECONDS
            if not response.ok:
                logger.warning(
                    f"Platform credential lookup for provider '{provider}' failed with status {response.status_code}."
                )
                return None, PLATFORM_CREDENTIAL_FAILURE_CACHE_SECONDS
            return response.json().get("data") or None, PLATFORM_CREDENTIAL_CACHE_SECONDS
        except Exception as ex:
            logger.warning(f"Platform credential lookup for provider '{provider}' failed: {ex}")
            return None, PLATFORM_CREDENTIAL_FAILURE_CACHE_SECONDS

    def _issue_model_call_token(
        self,
        credential_name: str,
        tenant_id: str | None = None,
        list_models: bool = False,
        provider: str | None = None,
        model: str | None = None,
        capability: str | None = None,
    ) -> str:
        base = f"https://{settings.APP_BASE_URL}"
        now = int(time.time())
        claims = {"cred": credential_name, "iss": base, "aud": f"{base}/model-credential", "iat": now, "exp": now + 30}
        if tenant_id:
            claims["tid"] = str(tenant_id)
        if list_models:
            claims["lst"] = True
        if provider and str(provider).strip():
            claims["prv"] = str(provider).strip()
        if model and str(model).strip():
            claims["mdl"] = str(model).strip()
        if capability and str(capability).strip():
            claims["cap"] = str(capability).strip()
        return pyjwt.encode(
            claims,
            settings.JWT_SECRET_KEY,
            algorithm="HS512",
        )

    def _get_vault_credential_secret_by_name(
        self,
        vault_credential_name: str,
        jwt: str | None = None,
        env_type: str = "dev",
        tenant_id: str | None = None,
        space_id: str | None = None,
        model_call: bool = False,
        list_models: bool = False,
        provider: str | None = None,
        model: str | None = None,
        capability: str | None = None,
    ) -> Dict[str, Any] | None:
        """Fetches vault credential details by its NAME from the API."""
        try:
            if not vault_credential_name:
                return None

            # Prepare request headers
            headers = {"Content-Type": "application/json", "X-Env-Type": env_type}

            # Include tenant/space scoping headers so the backend resolves the
            # credential by (name + tenant_id [+ space_id]) for uniqueness.
            if tenant_id:
                headers["X-Tenant-Id"] = str(tenant_id)
            if space_id:
                headers["X-Space-Id"] = str(space_id)

            if model_call or list_models:
                headers["X-Model-Call-Token"] = self._issue_model_call_token(
                    vault_credential_name,
                    tenant_id,
                    list_models,
                    provider,
                    model,
                    capability,
                )

            # Include Authorization header if JWT is provided
            if jwt:
                headers["Authorization"] = f"Bearer {jwt}"

            # Make the request to fetch vault credential data by name
            response = requests_session().get(
                f"{self.api_url}/decrypted-data/by-name/{quote(vault_credential_name, safe='')}",
                headers=headers,
                timeout=60,
                verify=settings.SSL_VERIFY,
            )

            # Surface the backend's real reason on failure instead of hiding it.
            if not response.ok:
                detail = self._error_detail(response, vault_credential_name, env_type)
                logger.error(detail)
                raise HTTPException(status_code=response.status_code, detail=detail)

            # Parse the response JSON
            vault_credential_data = response.json()

            # The backend wraps the secret inside a ServiceResponse -> "data" field
            data = vault_credential_data.get("data")

            # Check if 'data' is present in the response
            if not data:
                detail = (
                    f"No credentials found for name '{vault_credential_name}' in the "
                    f"'{env_type}' environment."
                )
                logger.warning(detail)
                raise HTTPException(status_code=404, detail=detail)

            # Successful retrieval of vault credential data
            logger.info(f"Successfully retrieved vault credential for name: {vault_credential_name}")
            return data

        except HTTPException:
            raise
        except Exception as ex:
            # Log the exception if something goes wrong and raise an actionable error
            # so callers don't report a generic "invalid credentials" message.
            detail = f"Error retrieving vault credential for name '{vault_credential_name}' in the '{env_type}' environment: {ex}"
            logger.error(detail)
            raise HTTPException(status_code=500, detail=detail)

    def _error_detail(self, response, credential_ref: str, env_type: str) -> str:
        """Builds an actionable error message from a failed vault backend response.

        The backend returns a plain-text message for non-2xx responses (e.g.
        "Credential not found." or "You do not have access to view this
        credential."). We forward that reason verbatim so the caller can tell a
        wrong name apart from a missing value or a permissions problem.
        """
        backend_reason = (response.text or "").strip()
        base = (
            f"Failed to load credential '{credential_ref}' in the "
            f"'{env_type}' environment"
        )
        if backend_reason:
            return f"{base}: {backend_reason}"
        return f"{base}. Status code: {response.status_code}."
