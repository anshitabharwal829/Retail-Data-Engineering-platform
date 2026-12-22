import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import AddressLabel


def _phone(value: str) -> str:
    """Indian mobile numbers: 10 digits starting 6-9, with an optional +91 or 0 in front."""
    digits = re.sub(r"[\s\-()]", "", value)
    digits = re.sub(r"^(\+?91|0)(?=\d{10}$)", "", digits)
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ValueError("enter a 10-digit Indian mobile number")
    return digits


class AddressIn(BaseModel):
    label: AddressLabel = AddressLabel.HOME
    full_name: str = Field(min_length=2, max_length=200)
    phone: str
    address_line_1: str = Field(min_length=3, max_length=255)
    address_line_2: str | None = Field(default=None, max_length=255)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    pincode: str
    is_default: bool = False

    _phone = field_validator("phone")(_phone)

    @field_validator("pincode")
    @classmethod
    def _pincode(cls, value: str) -> str:
        value = value.replace(" ", "")
        if not re.fullmatch(r"[1-9]\d{5}", value):
            raise ValueError("a PIN code is 6 digits and does not start with 0")
        return value

    @field_validator("full_name", "address_line_1", "city", "state")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("address_line_2")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return " ".join(value.split()) or None if value else None


class AddressUpdate(AddressIn):
    pass


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: AddressLabel
    full_name: str
    phone: str
    address_line_1: str
    address_line_2: str | None
    city: str
    state: str
    pincode: str
    country: str
    is_default: bool


class WalletOut(BaseModel):
    balance: Decimal
