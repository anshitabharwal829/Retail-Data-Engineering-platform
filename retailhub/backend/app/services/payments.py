"""Mock payment providers. No real money and no real card details are involved."""

import asyncio
import re
from dataclasses import dataclass

from app.config import settings
from app.models import PaymentMethod

TEST_CARD_SUCCESS = "4111111111111111"
TEST_CARD_DECLINE = "4000000000000002"


def normalise_card(number: str) -> str | None:
    digits = re.sub(r"[\s-]", "", number)
    if not re.fullmatch(r"\d{12,19}", digits):
        return None
    total = 0  # Luhn checksum, the same check real card forms use
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return digits if total % 10 == 0 else None


@dataclass
class PaymentResult:
    ok: bool
    message: str


async def charge(method: PaymentMethod, card_number: str | None) -> PaymentResult:
    """Only for UPI and card. COD is paid on delivery; the wallet is charged in the order transaction."""
    if method == PaymentMethod.UPI:
        await asyncio.sleep(settings.upi_delay_seconds)  # waiting for approval in the UPI app
        return PaymentResult(True, "UPI payment approved")
    if method == PaymentMethod.CARD_MOCK:
        if card_number == TEST_CARD_SUCCESS:
            return PaymentResult(True, "Card payment approved")
        if card_number == TEST_CARD_DECLINE:
            return PaymentResult(False, "Card declined by the bank")
        return PaymentResult(False, f"Card declined. In this demo, use the test card {TEST_CARD_SUCCESS}.")
    raise ValueError(f"{method} is not charged here")
