from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class SmileIdentityConfig:
    partner_id: str
    api_key: str
    base_url: str


class SmileIdentityClient:
    """
    Thin provider client. The rest of the backend talks to kyc_service.py, not
    this class directly, so the provider can be replaced without route changes.
    """

    def __init__(self, config: SmileIdentityConfig):
        self.config = config

    async def submit_ghana_card_verification(
        self,
        *,
        reference: str,
        user_id: str,
        ghana_card_number: str,
        document_bytes: bytes,
        selfie_bytes: bytes,
        document_content_type: str,
        selfie_content_type: str,
    ) -> dict:
        if not self.config.partner_id or not self.config.api_key:
            raise ValueError("Smile Identity credentials are not configured.")

        files = {
            "id_card_image": ("ghana-card", document_bytes, document_content_type),
            "selfie_image": ("selfie", selfie_bytes, selfie_content_type),
        }
        data = {
            "partner_id": self.config.partner_id,
            "user_id": user_id,
            "job_id": reference,
            "id_type": "GHANA_CARD",
            "id_number": ghana_card_number,
        }
        headers = {"Authorization": f"Bearer {self.config.api_key}"}

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{self.config.base_url.rstrip('/')}/verify",
                data=data,
                files=files,
                headers=headers,
            )
            response.raise_for_status()
            return response.json()
