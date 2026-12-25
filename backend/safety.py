import copy
import logging
import re
from collections.abc import Mapping
from typing import Any


_PHONE_RE = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w.-])",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(r"\[(CUSTOMER_NAME|PHONE|ORIG_ADDRESS|EMAIL)\]")


def _replace_literal(text: str, value: str | None, placeholder: str) -> str:
    if value:
        return text.replace(value, placeholder)
    return text


class PIIMasker:
    """Mask shipment/chat PII before external prompts and redactable logs."""

    def __init__(self) -> None:
        self._unmask_values: dict[str, list[str]] = {}

    def _remember(self, placeholder: str, value: str) -> str:
        self._unmask_values.setdefault(placeholder, []).append(value)
        return placeholder

    def _mask_text(
        self,
        text: str,
        *,
        customer_name: str | None = None,
        customer_phone: str | None = None,
        address_line1: str | None = None,
    ) -> str:
        result = text
        for value, placeholder in (
            (customer_name, "[CUSTOMER_NAME]"),
            (customer_phone, "[PHONE]"),
            (address_line1, "[ORIG_ADDRESS]"),
        ):
            if value and value in result:
                for _ in range(result.count(value)):
                    self._remember(placeholder, value)
                result = _replace_literal(result, value, placeholder)
        for placeholder, values in self._unmask_values.items():
            for value in values:
                if value in result:
                    result = result.replace(value, placeholder)

        def replace_phone(match: re.Match[str]) -> str:
            return self._remember("[PHONE]", match.group(0))

        def replace_email(match: re.Match[str]) -> str:
            return self._remember("[EMAIL]", match.group(0))

        result = _PHONE_RE.sub(replace_phone, result)
        return _EMAIL_RE.sub(replace_email, result)

    def mask(
        self,
        value: str | Mapping[str, Any],
        *,
        customer_name: str | None = None,
        customer_phone: str | None = None,
        address_line1: str | None = None,
    ) -> str | dict[str, Any]:
        if isinstance(value, str):
            return self._mask_text(
                value,
                customer_name=customer_name,
                customer_phone=customer_phone,
                address_line1=address_line1,
            )
        if not isinstance(value, Mapping):
            raise TypeError("PIIMasker.mask expects text or a mapping")
        masked = copy.deepcopy(dict(value))
        customer = masked.get("customer")
        name = customer.get("name") if isinstance(customer, dict) else None
        phone = customer.get("phone") if isinstance(customer, dict) else None
        address = masked.get("address")
        line1 = address.get("line1") if isinstance(address, dict) else None
        return self._mask_nested(
            masked,
            customer_name=name if isinstance(name, str) else None,
            customer_phone=phone if isinstance(phone, str) else None,
            address_line1=line1 if isinstance(line1, str) else None,
        )

    def _mask_nested(
        self,
        value: Any,
        *,
        customer_name: str | None,
        customer_phone: str | None,
        address_line1: str | None,
        path: tuple[str, ...] = (),
    ) -> Any:
        if isinstance(value, dict):
            return {
                key: self._mask_nested(
                    item,
                    customer_name=customer_name,
                    customer_phone=customer_phone,
                    address_line1=address_line1,
                    path=path + (key,),
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [
                self._mask_nested(
                    item,
                    customer_name=customer_name,
                    customer_phone=customer_phone,
                    address_line1=address_line1,
                    path=path,
                )
                for item in value
            ]
        if isinstance(value, str):
            if path == ("customer", "name"):
                self._remember("[CUSTOMER_NAME]", value)
                return "[CUSTOMER_NAME]"
            if path == ("customer", "phone"):
                self._remember("[PHONE]", value)
                return "[PHONE]"
            if path == ("address", "line1"):
                self._remember("[ORIG_ADDRESS]", value)
                return "[ORIG_ADDRESS]"
            return self._mask_text(
                value,
                customer_name=customer_name,
                customer_phone=customer_phone,
                address_line1=address_line1,
            )
        return value

    def unmask(self, text: str) -> str:
        replacement_indexes = {key: 0 for key in self._unmask_values}

        def replace(match: re.Match[str]) -> str:
            placeholder = match.group(0)
            values = self._unmask_values.get(placeholder, [])
            index = replacement_indexes.get(placeholder, 0)
            if index >= len(values):
                return placeholder
            replacement_indexes[placeholder] = index + 1
            return values[index]

        return _PLACEHOLDER_RE.sub(replace, text)


class PIIRedactionFilter(logging.Filter):
    """Redact phone numbers and emails from log records before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = str(record.msg)
        message = _EMAIL_RE.sub("[EMAIL]", message)
        message = _PHONE_RE.sub("[PHONE]", message)
        record.msg = message
        record.args = ()
        return True


def is_opt_out(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    if re.fullmatch(
        r"[\W_]*(?:stop|unsubscribe|நிறுத்து|நிறுத்துங்கள்)[\W_]*",
        normalized,
    ):
        return True

    explicit_phrases = (
        r"\bstop\s+(?:messaging|texting)\b",
        r"\bmat\s+bhejo\b",
        r"\bband\s+karo\b",
        r"\bmessage\s+mat\s+karo\b",
        r"\bmsg\s+mat\s+karo\b",
        r"मैसेज\s+मत\s+भेजो",
        r"संदेश\s+मत\s+भेजो",
        r"अब\s+मैसेज\s+मत\s+करो",
        r"செய்தி\s+அனுப்புவதை\s+நிறுத்து",
        r"இனி\s+எனக்கு\s+செய்தி\s+அனுப்பாதீர்கள்",
        r"இனி\s+எனக்கு\s+மெசேஜ்\s+அனுப்பாதீர்கள்",
        r"இனி\s+செய்தி\s+அனுப்பாதே",
        r"இனி\s+செய்தி\s+அனுப்பாதீர்கள்",
        r"செய்தி\s+அனுப்பாதே",
        r"செய்தி\s+அனுப்பாதீர்கள்",
        r"மெசேஜ்\s+அனுப்பாதே",
        r"மெசேஜ்\s+அனுப்பாதீர்கள்",
        r"இனி\s+மெசேஜ்\s+வேண்டாம்",
        r"செய்தி\s+வேண்டாம்",
        r"மெசேஜ்\s+வேண்டாம்",
        r"இனி\s+message\s+வேண்டாம்",
        r"message\s+அனுப்பாதீர்கள்",
        r"எனக்கு\s+செய்தி\s+அனுப்பாதீர்கள்",
    )
    return any(re.search(phrase, normalized) for phrase in explicit_phrases)


_PROMISE_PATTERNS = (
    r"\b(?:refund|refunds|refunded|discount|discounts|cashback|coupon|coupons|"
    r"waiver|waivers|waive|waived|waiving|compensation|compensate|"
    r"free\s+(?:delivery|shipping)|"
    r"\d{1,2}\s*%\s*(?:off|discount))\b",
    r"ரீஃபண்ட்|பணத்தைத்\s*திருப்பி|தள்ளுபடி|கேஷ்பேக்|கூப்பன்|"
    r"கட்டணம்\s*ரத்து|இலவச\s*(?:டெலிவரி|விநியோகம்)|இழப்பீடு",
    r"रिफंड|पैसे\s*वापस|छूट|डिस्काउंट|कैशबैक|कूपन|माफी|मुआवजा|"
    r"मुफ़्त\s*(?:डिलीवरी|डिलिवरी)|फ्री\s*(?:डिलीवरी|डिलिवरी)",
)
_PROMISE_VERBS = re.compile(
    r"\b(?:give|offer|provide|issue|apply|credit|send|add|waive|get|"
    r"receive|will\s+refund|we[' ]?ll\s+refund|can\s+refund|"
    r"will\s+give|will\s+provide|will\s+offer|compensate|promise|"
    r"guarantee|assure|milega|milegi|denge|"
    r"de\s+denge|wapas\s+denge|kar\s+denge)\b|"
    r"தருகிறோம்|வழங்குகிறோம்|வழங்கப்படும்|கிடைக்கும்|செய்கிறோம்|திருப்பித்\s*தருகிறோம்|"
    r"देंगे|दे\s*देंगे|मिलेगा|मिलेगी|करेंगे|कर\s*देंगे|वापस\s*करेंगे"
)
_NEGATION = re.compile(
    r"\b(?:no|not|never|cannot|can't|won't|wouldn't|don't|do not|nahi|nahin|mat|"
    r"isn't|aren't|without|unavailable)\b|"
    r"नहीं|मत|नहीं\s*होगा|இல்லை|வேண்டாம்|மாட்டோம்|மாட்டாது"
)


def contains_prohibited_promise(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    for promise_pattern in _PROMISE_PATTERNS:
        for match in re.finditer(promise_pattern, normalized):
            context = normalized[max(0, match.start() - 35) : match.end() + 35]
            if _NEGATION.search(context):
                continue
            if not _PROMISE_VERBS.search(context):
                continue
            return True
    return False
