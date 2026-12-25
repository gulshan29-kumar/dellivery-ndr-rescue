import logging
from typing import Any

import pytest

from backend.pincode_service import PincodeService
from backend.safety import PIIMasker, PIIRedactionFilter, contains_prohibited_promise, is_opt_out


def test_pii_masking_handles_structured_fields_phones_emails_and_unmasking() -> None:
    record = {
        "customer": {"name": "Kavya Sharma", "phone": "9167021521"},
        "address": {"line1": "108, Civil Lines", "city": "Mumbai"},
        "message": "Call 9876543210 or kavya@example.com",
    }
    masker = PIIMasker()
    masked = masker.mask(record)

    assert masked["customer"]["name"] == "[CUSTOMER_NAME]"
    assert masked["customer"]["phone"] == "[PHONE]"
    assert masked["address"]["line1"] == "[ORIG_ADDRESS]"
    assert masked["address"]["city"] == "Mumbai"
    assert masked["message"] == "Call [PHONE] or [EMAIL]"
    assert masker.unmask(
        "Hi [CUSTOMER_NAME], we have [ORIG_ADDRESS] and [PHONE], email [EMAIL]"
    ) == (
        "Hi Kavya Sharma, we have 108, Civil Lines and 9167021521, "
        "email kavya@example.com"
    )
    text_masker = PIIMasker()
    masked_text = text_masker.mask(
        "Kavya Sharma lives at 108, Civil Lines",
        customer_name="Kavya Sharma",
        address_line1="108, Civil Lines",
    )
    assert masked_text == "[CUSTOMER_NAME] lives at [ORIG_ADDRESS]"
    assert text_masker.unmask(masked_text) == "Kavya Sharma lives at 108, Civil Lines"


def test_log_filter_redacts_phone_and_email(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("test.pii_redaction")
    pii_filter = PIIRedactionFilter()
    logger.addFilter(pii_filter)
    with caplog.at_level(logging.INFO, logger="test.pii_redaction"):
        logger.info("Contact 9167021521 at kavya@example.com")
    logger.removeFilter(pii_filter)

    assert "9167021521" not in caplog.text
    assert "kavya@example.com" not in caplog.text
    assert "[PHONE]" in caplog.text
    assert "[EMAIL]" in caplog.text


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "unsubscribe!",
        "Please stop messaging me",
        "message mat karo",
        "mat bhejo",
        "band karo",
        "இனி செய்தி அனுப்பாதே",
        "மெசேஜ் அனுப்பாதீர்கள்",
    ],
)
def test_explicit_opt_out_commands(text: str) -> None:
    assert is_opt_out(text)


def test_abusive_incidental_stop_is_not_opt_out() -> None:
    assert not is_opt_out("You people are useless idiots, stop wasting my time")


@pytest.mark.parametrize(
    "text",
    [
        "We will give you a 10% discount.",
        "We can offer a refund.",
        "We will compensate you.",
        "We will waive the fee.",
        "Aapko cashback milega.",
        "हम आपको पैसे वापस देंगे।",
        "இலவச டெலிவரி வழங்குகிறோம்",
        "இலவச டெலிவரி வழங்கப்படும்",
    ],
)
def test_prohibited_promises_are_detected(text: str) -> None:
    assert contains_prohibited_promise(text)


@pytest.mark.parametrize(
    "text",
    [
        "We cannot promise a refund or discount.",
        "No cashback will be offered.",
        "இலவச டெலிவரி இல்லை",
    ],
)
def test_negated_prohibited_terms_are_not_promises(text: str) -> None:
    assert not contains_prohibited_promise(text)


@pytest.mark.asyncio
async def test_pincode_validation_precedes_tms_call() -> None:
    calls: list[tuple[str, str]] = []

    async def checker(api_key: str, pincode: str) -> dict[str, Any]:
        calls.append((api_key, pincode))
        return {"serviceable": True}

    service = PincodeService(checker)
    with pytest.raises(ValueError, match="six digits"):
        await service.check("tenant-key", "41102")
    assert calls == []

    assert await service.check("tenant-key", "411021") == {"serviceable": True}
    assert calls == [("tenant-key", "411021")]


@pytest.mark.asyncio
async def test_pincode_offline_fallback_is_injectable() -> None:
    async def fallback(api_key: str, pincode: str) -> dict[str, Any]:
        return {"source": "fixture", "api_key": api_key, "pincode": pincode}

    service = PincodeService(fallback_checker=fallback, offline=True)
    assert await service.check("offline", "560038") == {
        "source": "fixture",
        "api_key": "offline",
        "pincode": "560038",
    }
