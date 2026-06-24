"""GIVEN — thin AWS Bedrock wrapper. Working code; do not modify for the crux.

Exposes the calls the crux needs (`embed_text`, `complete`) and degrades gracefully:

* No AWS creds present  -> raises a clear, actionable error.
* BEDROCK_OFFLINE=1      -> returns DETERMINISTIC fake embeddings (hash-seeded,
  unit-normalized, at the configured dimension) so the whole pipeline + contract
  tests run with zero creds and zero token spend.

The offline embeddings are *deterministic* (same text -> same vector) and live in the
same cosine space the store expects, so a known-answer retrieval test is meaningful
offline. They are NOT semantically meaningful — final quality checks need real Bedrock.

Titan Text Embeddings V2 request body shape (verified against the AWS model card):
    {"inputText": "...", "dimensions": 256|512|1024, "normalize": true}
Response body shape:
    {"embedding": [float, ...], "inputTextTokenCount": int}
"""
from __future__ import annotations

import hashlib
import json
import math
import struct

from .config import Settings, get_settings

_SETUP_HINT = "see README §Setup"


class BedrockCredentialsError(RuntimeError):
    """Raised when a real Bedrock call is attempted without usable credentials."""


def _hash_seeded_vector(text: str, dims: int) -> list[float]:
    """Deterministic, unit-normalized pseudo-embedding for offline mode.

    Expands a SHA-256 digest of `text` into `dims` floats via successive hashing,
    centers them, then L2-normalizes so the vector lives on the unit sphere — exactly
    what `normalize: true` would give from Titan, so cosine == dot product downstream.
    """
    vals: list[float] = []
    counter = 0
    seed = text.encode("utf-8")
    while len(vals) < dims:
        digest = hashlib.sha256(seed + struct.pack(">I", counter)).digest()
        # 8 floats per 32-byte digest (4 bytes each -> uint32 -> [-0.5, 0.5))
        for i in range(0, len(digest), 4):
            (u,) = struct.unpack(">I", digest[i : i + 4])
            vals.append(u / 0xFFFFFFFF - 0.5)
            if len(vals) >= dims:
                break
        counter += 1
    norm = math.sqrt(sum(v * v for v in vals)) or 1.0
    return [v / norm for v in vals]


def _has_aws_creds() -> bool:
    import os

    if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
        return True
    if os.getenv("AWS_BEARER_TOKEN_BEDROCK"):
        return True
    # Fall back to the boto3 default credential chain (profiles, SSO, instance role).
    try:
        import boto3

        return boto3.Session().get_credentials() is not None
    except Exception:
        return False


class BedrockClient:
    """Minimal Bedrock client. Construct once and reuse across the pipeline."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._runtime = None  # lazy boto3 client

    # -- embeddings -------------------------------------------------------------
    def embed_text(self, texts: list[str], dims: int | None = None) -> list[list[float]]:
        """Embed a list of texts -> list of vectors, each of length `dims`.

        Titan v2 embeds one `inputText` per call, so this loops. In OFFLINE mode it
        returns deterministic hash-seeded vectors instead of calling AWS.
        """
        dims = dims or self.settings.embed_dims
        if self.settings.bedrock_offline:
            return [_hash_seeded_vector(t, dims) for t in texts]

        if not _has_aws_creds():
            raise BedrockCredentialsError(
                "BEDROCK creds missing and BEDROCK_OFFLINE!=1 — cannot embed. "
                f"Set AWS creds or export BEDROCK_OFFLINE=1 ({_SETUP_HINT})."
            )
        runtime = self._get_runtime()
        out: list[list[float]] = []
        for text in texts:
            resp = runtime.invoke_model(
                modelId=self.settings.embed_model,
                body=json.dumps(
                    {"inputText": text, "dimensions": dims, "normalize": True}
                ),
            )
            payload = json.loads(resp["body"].read())
            out.append(payload["embedding"])
        return out

    # -- LLM completion (provided for teach-back / answer synthesis, not the crux) --
    def complete(self, prompt: str, system: str | None = None) -> str:
        if self.settings.bedrock_offline:
            return f"[OFFLINE completion] {prompt[:120]}"
        if not _has_aws_creds():
            raise BedrockCredentialsError(
                f"BEDROCK creds missing — cannot complete() ({_SETUP_HINT})."
            )
        runtime = self._get_runtime()
        messages = [{"role": "user", "content": [{"text": prompt}]}]
        kwargs = {"modelId": self.settings.llm_model, "messages": messages}
        if system:
            kwargs["system"] = [{"text": system}]
        resp = runtime.converse(**kwargs)
        return resp["output"]["message"]["content"][0]["text"]

    def _get_runtime(self):
        if self._runtime is None:
            import boto3

            self._runtime = boto3.client(
                "bedrock-runtime", region_name=self.settings.aws_region
            )
        return self._runtime
