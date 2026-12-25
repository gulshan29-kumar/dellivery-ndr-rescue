import asyncio
import json
import logging
import random
import re
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from groq import APIStatusError, AsyncGroq
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.brand_config import DEFAULT_BRAND_CONFIG, brand_config_for
from backend.config import IST, settings
from backend.db import SessionLocal
from backend.models import Conversation, Message, ShipmentEvent
from backend.pincode_service import PincodeService
from backend.safety import PIIMasker, contains_prohibited_promise, is_opt_out
from backend import tms_client

logger = logging.getLogger(__name__)


class ConversationState(StrEnum):
    INITIATED = "INITIATED"
    AWAITING_CUSTOMER = "AWAITING_CUSTOMER"
    REMINDER_SENT = "REMINDER_SENT"
    COLLECTING_DETAILS = "COLLECTING_DETAILS"
    CONFIRMING_OUTCOME = "CONFIRMING_OUTCOME"
    RESCHEDULED = "RESCHEDULED"
    ADDRESS_UPDATED = "ADDRESS_UPDATED"
    PREPAID_SWITCHED = "PREPAID_SWITCHED"
    RTO_CONFIRMED = "RTO_CONFIRMED"
    OPTED_OUT = "OPTED_OUT"
    CLOSED_POLITELY = "CLOSED_POLITELY"
    ESCALATED_TO_OPS = "ESCALATED_TO_OPS"
    HUMAN_TAKEOVER = "HUMAN_TAKEOVER"


TERMINAL_STATES = {
    ConversationState.RESCHEDULED,
    ConversationState.ADDRESS_UPDATED,
    ConversationState.PREPAID_SWITCHED,
    ConversationState.RTO_CONFIRMED,
    ConversationState.OPTED_OUT,
    ConversationState.CLOSED_POLITELY,
    ConversationState.ESCALATED_TO_OPS,
    ConversationState.HUMAN_TAKEOVER,
}


class TurnExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    intent: str = "continue"
    language_script: Literal["en", "hinglish", "hi", "ta"] = "en"
    day_offset: int | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    is_confirmation: bool = False
    is_refusal: bool = False
    is_abusive: bool = False
    is_discount_or_refund_request: bool = False
    is_off_topic: bool = False
    reply_text: str


class AgentError(RuntimeError):
    """Raised when an external or model response cannot be processed safely."""


class LocalAddressDetails(BaseModel):
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None


REASON_OPENERS: dict[str, dict[str, str]] = {
    "ADDRESS_ISSUE": {
        "en": "Hi, we're contacting you about the delivery address for your {brand} order. Could you share the correct house address, a nearby landmark, and pincode?",
        "hinglish": "Hi, aapke {brand} order ke address mein issue aaya hai. Sahi house address, paas ka landmark aur pincode share karenge?",
        "hi": "नमस्ते, आपके {brand} ऑर्डर के पते में समस्या आई है। कृपया सही घर का पता, पास का लैंडमार्क और पिनकोड बताएं।",
        "ta": "வணக்கம், உங்கள் {brand} ஆர்டர் முகவரியில் சிக்கல் உள்ளது. சரியான வீட்டு முகவரி, அருகிலுள்ள அடையாளம் மற்றும் அஞ்சல் குறியீட்டை பகிர முடியுமா?",
    },
    "COD_NOT_READY": {
        "en": "Hi, cash wasn't ready for your {brand} delivery. Would you like to switch to prepaid? Dellivery/TMS will send the payment link.",
        "hinglish": "Hi, aapke {brand} delivery ke liye cash ready nahi tha. Prepaid karna chahenge? Payment link Dellivery/TMS bhejega.",
        "hi": "नमस्ते, आपके {brand} ऑर्डर की डिलीवरी के समय नकद भुगतान तैयार नहीं था। क्या आप प्रीपेड करना चाहेंगे? भुगतान लिंक Dellivery/TMS भेजेगा।",
        "ta": "வணக்கம், உங்கள் {brand} டெலிவரிக்கான பணம் தயாராக இல்லை. முன்பணம் செலுத்த விரும்புகிறீர்களா? கட்டண இணைப்பை Dellivery/TMS அனுப்பும்.",
    },
    "CUSTOMER_NOT_REACHABLE": {
        "en": "Hi, we couldn't reach you for your {brand} delivery. Would you like to choose a new delivery day and time slot?",
        "hinglish": "Hi, aapke {brand} delivery ke liye aapse contact nahi ho paya. Naya delivery day aur time slot chahiye?",
        "hi": "नमस्ते, आपके {brand} ऑर्डर की डिलीवरी के लिए आपसे संपर्क नहीं हो पाया। क्या आप नया दिन और समय चुनना चाहेंगे?",
        "ta": "வணக்கம், உங்கள் {brand} டெலிவரிக்காக உங்களைத் தொடர்புகொள்ள முடியவில்லை. புதிய நாள் மற்றும் நேரத்தைத் தேர்வு செய்ய விரும்புகிறீர்களா?",
    },
    "CUSTOMER_REFUSED": {
        "en": "Hi, we saw that your {brand} delivery was refused. Did a family member place this order?",
        "hinglish": "Hi, aapka {brand} delivery refuse hua tha. Kya family mein kisi ne yeh order kiya tha?",
        "hi": "नमस्ते, आपका {brand} ऑर्डर लेने से मना किया गया था। क्या परिवार में किसी ने यह ऑर्डर किया था?",
        "ta": "வணக்கம், உங்கள் {brand} டெலிவரி மறுக்கப்பட்டது. குடும்பத்தில் யாராவது இந்த ஆர்டரை செய்தார்களா?",
    },
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi, we can arrange a new slot for your {brand} delivery. Which day and time would work for you?",
        "hinglish": "Hi, aapke {brand} delivery ke liye naya slot arrange kar sakte hain. Kaunsa din aur time theek rahega?",
        "hi": "नमस्ते, आपके {brand} ऑर्डर के लिए नया स्लॉट तय कर सकते हैं। कौन-सा दिन और समय ठीक रहेगा?",
        "ta": "வணக்கம், உங்கள் {brand} டெலிவரிக்கு புதிய நேரத்தை ஏற்பாடு செய்யலாம். எந்த நாள், நேரம் உங்களுக்கு ஏற்றது?",
    },
}

SAFE_REPLIES: dict[str, dict[str, str]] = {
    "close_politely": {
        "en": "I understand this is frustrating. I'll close this chat politely. If you need help, please contact the Dellivery operations desk.",
        "hinglish": "Samajh sakta hoon ki yeh frustrating hai. Main chat yahin close karta hoon. Madad ke liye Dellivery Ops desk se contact karein.",
        "hi": "मैं समझता हूँ कि यह परेशान करने वाला है। मैं बातचीत यहीं समाप्त करता हूँ। सहायता के लिए Dellivery Ops डेस्क से संपर्क करें।",
        "ta": "இது உங்களுக்கு சிரமமாக இருப்பதைப் புரிந்துகொள்கிறேன். உரையாடலை இங்கே முடிக்கிறேன். உதவிக்கு Dellivery Ops குழுவைத் தொடர்புகொள்ளுங்கள்.",
    },
    "no_promise": {
        "en": "I can't offer a discount or refund. I can help arrange another delivery attempt or share your return options.",
        "hinglish": "Main discount ya refund offer nahi kar sakta. Dobara delivery ya return options mein help kar sakta hoon.",
        "hi": "मैं छूट या रिफंड का वादा नहीं कर सकता। मैं दोबारा डिलीवरी या वापसी के विकल्पों में मदद कर सकता हूँ।",
        "ta": "தள்ளுபடி அல்லது பணத்தைத் திருப்பித் தர முடியாது. மறுடெலிவரி அல்லது திருப்பி அனுப்பும் விருப்பங்களில் உதவுகிறேன்.",
    },
    "redirect": {
        "en": "I can't help with that topic here. I can help with your delivery—would you like a new delivery slot?",
        "hinglish": "Is topic mein help nahi kar paunga. Aapki delivery mein help kar sakta hoon—naya slot chahiye?",
        "hi": "मैं इस विषय में सहायता नहीं कर सकता। आपकी डिलीवरी में मदद कर सकता हूँ—क्या नया स्लॉट चाहिए?",
        "ta": "இந்த விஷயத்தில் உதவ முடியாது. உங்கள் டெலிவரியில் உதவலாம்—புதிய நேரம் வேண்டுமா?",
    },
    "opt_out": {
        "en": "You won't receive further messages about this delivery.",
        "hinglish": "Is delivery ke baare mein aapko aur messages nahi bheje jayenge.",
        "hi": "इस डिलीवरी के बारे में आपको आगे संदेश नहीं भेजे जाएंगे।",
        "ta": "இந்த டெலிவரி குறித்து இனி உங்களுக்கு செய்திகள் அனுப்பப்படாது.",
    },
    "reminder": {
        "en": "A quick reminder about your delivery. Reply here if you'd like help resolving it.",
        "hinglish": "Aapki delivery ke liye ek reminder. Isse resolve karne mein help chahiye toh reply karein.",
        "hi": "आपकी डिलीवरी के बारे में एक रिमाइंडर। इसे हल करने में मदद चाहिए तो जवाब दें।",
        "ta": "உங்கள் டெலிவரி குறித்த நினைவூட்டல். உதவி தேவைப்பட்டால் இங்கே பதிலளிக்கவும்.",
    },
    "escalated": {
        "en": "I'll pass this to our operations desk to help you.",
        "hinglish": "Main isse help ke liye Ops desk ko bhej raha hoon.",
        "hi": "मैं सहायता के लिए यह मामला Ops डेस्क को भेज रहा हूँ।",
        "ta": "உதவிக்காக இதை Ops குழுவிடம் ஒப்படைக்கிறேன்.",
    },
    "safe_script_fallback": {
        "en": "I'm here to help with your delivery.",
        "hinglish": "Aapki delivery mein help ke liye main yahan hoon.",
        "hi": "आपकी डिलीवरी में मदद के लिए मैं यहाँ हूँ।",
        "ta": "உங்கள் டெலிவரிக்கு உதவ நான் இங்கே இருக்கிறேன்.",
    },
}

AFFIRMATION_PATTERNS = (
    r"\b(?:yes|yes,?\s*correct|correct|sure|confirmed|okay|ok)\b",
    r"\b(?:haan|han|sahi\s+hai|theek\s+hai|bilkul|ji)\b",
    r"(?:हाँ|हां)(?:\s*,?\s*(?:सही|ठीक))?|सही\s+है|ठीक\s+है|बिल्कुल|जी",
    r"ஆம்|ஆமாம்|சரி|உறுதி",
)
NEGATION_PATTERNS = (
    r"\b(?:no|not|don't|do not|never|cancel)\b",
    r"\b(?:nahi|nahin|mat|cancel\s+karo)\b",
    r"नहीं|मत|रद्द",
    r"இல்லை|வேண்டாம்|ரத்து",
)
ABUSE_PATTERN = re.compile(
    r"\b(?:useless|idiots?|stupid|shut\s+up|pagal|bewakoof|"
    r"bastard|abuse|fraud)\b|बेवकूफ|गधा|முட்டாள்",
    re.IGNORECASE,
)
FINANCIAL_REQUEST_PATTERN = re.compile(
    r"\b(?:discount|refund|cashback|coupon|free\s+delivery|waiver|"
    r"compensation|10\s*%\s*off)\b|தள்ளுபடி|ரீஃபண்ட்|"
    r"छूट|रिफंड|कैशबैक",
    re.IGNORECASE,
)


def detect_language_script(text: str, fallback: str = "en") -> str:
    if any("\u0900" <= char <= "\u097f" for char in text):
        return "hi"
    if any("\u0b80" <= char <= "\u0bff" for char in text):
        return "ta"
    if re.search(r"\b(?:hai|hain|aap|mera|main|nahi|kal|parso|haan|ghar)\b", text, re.I):
        return "hinglish"
    return fallback if fallback in {"en", "hinglish"} else "en"


def _has_required_script(text: str, language: str) -> bool:
    if language == "hi":
        letters = [char for char in text if char.isalpha()]
        devanagari = sum("\u0900" <= char <= "\u097f" for char in letters)
        return bool(letters) and devanagari / len(letters) >= 0.6
    if language == "ta":
        letters = [char for char in text if char.isalpha()]
        tamil = sum("\u0b80" <= char <= "\u0bff" for char in letters)
        return bool(letters) and tamil / len(letters) >= 0.6
    if language in {"en", "hinglish"}:
        return not any(
            "\u0900" <= char <= "\u097f" or "\u0b80" <= char <= "\u0bff"
            for char in text
        )
    return False


def _is_affirmation(text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in AFFIRMATION_PATTERNS)


def _is_negative(text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in NEGATION_PATTERNS)


def _extract_local_address_details(text: str) -> LocalAddressDetails:
    line_match = re.search(
        r"\b((?:Flat|House|Plot)\s+[^,\n]+,\s*[^,\n]+,\s*[^,\n]+|"
        r"[A-Z]-\d+,\s*[^,\n]+)",
        text,
        re.IGNORECASE,
    )
    landmark_match = re.search(
        r"(?:near|landmark)\s+([^,\n]+)|"
        r"([^,\n]+?)\s+(?:ke paas|के पास|அருகில்)",
        text,
        re.IGNORECASE,
    )
    pincodes = re.findall(r"(?<!\d)[1-9]\d{4,5}(?!\d)", text)
    return LocalAddressDetails(
        line1=line_match.group(1).strip() if line_match else None,
        landmark=(
            next(group.strip() for group in landmark_match.groups() if group)
            if landmark_match
            else None
        ),
        pincode=pincodes[-1] if pincodes else None,
    )


def _event(
    session: Session,
    conversation: Conversation,
    event_type: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ShipmentEvent(
            awb=conversation.awb,
            conversation_id=conversation.id,
            event_type=event_type,
            details=details or {},
        )
    )


class Agent:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
        groq_client: Any | None = None,
        pincode_service: PincodeService | None = None,
        max_groq_retries: int = 3,
        backoff_base: float = 0.5,
        backoff_cap: float = 8.0,
        sleep: Any = asyncio.sleep,
        random_uniform: Any = random.uniform,
    ) -> None:
        self.session_factory = session_factory
        self.groq_client = groq_client
        self.pincode_service = pincode_service or PincodeService()
        self.max_groq_retries = max_groq_retries
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.sleep = sleep
        self.random_uniform = random_uniform

    def _groq(self) -> Any:
        if self.groq_client is None:
            if not settings.groq_api_key:
                raise AgentError("GROQ_API_KEY is required to process customer messages")
            self.groq_client = AsyncGroq(api_key=settings.groq_api_key)
        return self.groq_client

    async def aclose(self) -> None:
        if self.groq_client is not None:
            await self.groq_client.close()

    def _new_masker(self, conversation: Conversation) -> PIIMasker:
        masker = PIIMasker()
        context = conversation.context or {}
        customer = context.get("customer", {})
        address = context.get("address", {})
        masker.mask(
            {
                "customer": customer if isinstance(customer, dict) else {},
                "address": address if isinstance(address, dict) else {},
            }
        )
        return masker

    def _opener(self, conversation: Conversation) -> str:
        preferred = (conversation.context or {}).get("preferred_language")
        language = preferred if preferred in {"en", "hinglish", "hi", "ta"} else "en"
        templates = REASON_OPENERS.get(conversation.reason_code, REASON_OPENERS["CUSTOMER_NOT_REACHABLE"])
        brand = conversation.brand or "your"
        return templates[language].format(brand=brand)

    async def start_conversation(
        self,
        conversation_id: int,
        api_key: str,
    ) -> str:
        del api_key
        with self.session_factory.begin() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                raise LookupError("conversation not found")
            response_text = self._opener(conversation)
            conversation.status = ConversationState.AWAITING_CUSTOMER.value
            session.add(Message(conversation_id=conversation.id, role="assistant", text=response_text))
            _event(session, conversation, "NDR_FETCHED")
            _event(session, conversation, "CONVERSATION_STARTED")
            _event(session, conversation, "MESSAGE_SENT", {"kind": "opener"})
            return response_text

    def _system_prompt(
        self,
        conversation: Conversation,
        language: str,
        *,
        script_instruction: str | None = None,
    ) -> str:
        brand_config = brand_config_for(conversation.brand)
        if not brand_config:
            brand_config = DEFAULT_BRAND_CONFIG
        pending = conversation.pending_action or {}
        pending_summary = {
            key: pending[key]
            for key in ("action", "awaiting_confirmation", "family_check_sent")
            if key in pending
        }
        return (
            "You are Dellivery's NDR delivery-rescue assistant. Output only one JSON "
            "object with fields: intent, language_script, day_offset, slot, line1, "
            "landmark, pincode, is_confirmation, is_refusal, is_abusive, "
            "is_discount_or_refund_request, is_off_topic, reply_text. Do not promise "
            "discounts, refunds, cashback, coupons, waivers, compensation, or free "
            "delivery. Never include a phone number or full original address. Ask "
            "about a family member before RTO. Reattempt requires explicit confirmation. "
            f"Current reason_code={conversation.reason_code}; brand={conversation.brand}; "
            f"FSM state={conversation.status}; pending action={pending_summary}; "
            f"tone={brand_config['tone']}; allowed_actions={brand_config['allowed_actions']}; "
            f"preferred reply language/script={language}. {script_instruction or ''}"
        )

    async def _request_model(self, messages: list[dict[str, str]]) -> tuple[str, Any]:
        for attempt in range(self.max_groq_retries + 1):
            try:
                response = await self._groq().chat.completions.create(
                    model=settings.groq_model,
                    messages=messages,
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content
                if not content:
                    raise AgentError("Groq returned an empty completion")
                return content, response.usage
            except APIStatusError as exc:
                if exc.status_code != 429 and exc.status_code < 500:
                    raise
                if attempt >= self.max_groq_retries:
                    raise
                ceiling = min(self.backoff_cap, self.backoff_base * (2**attempt))
                await self.sleep(self.random_uniform(0.0, ceiling))
        raise AgentError("Groq retries exhausted")

    async def _extract(
        self,
        conversation: Conversation,
        masked_text: str,
        language: str,
        *,
        script_instruction: str | None = None,
    ) -> tuple[TurnExtraction, int, int]:
        messages = [
            {
                "role": "system",
                "content": self._system_prompt(
                    conversation,
                    language,
                    script_instruction=script_instruction,
                ),
            },
            {"role": "user", "content": masked_text},
        ]
        usage_total = [0, 0]
        validation_error: ValidationError | json.JSONDecodeError | None = None
        for repair_attempt in range(2):
            if repair_attempt:
                messages.append(
                    {
                        "role": "system",
                        "content": (
                            "Repair your previous output. Return one valid JSON object "
                            "that exactly matches the required schema. Validation issue: "
                            f"{validation_error}"
                        ),
                    }
                )
            raw, usage = await self._request_model(messages)
            if usage is not None:
                usage_total[0] += usage.prompt_tokens or 0
                usage_total[1] += usage.completion_tokens or 0
            try:
                return (
                    TurnExtraction.model_validate_json(raw),
                    usage_total[0],
                    usage_total[1],
                )
            except (ValidationError, json.JSONDecodeError) as exc:
                validation_error = exc
        raise AgentError("Groq returned invalid JSON after one repair retry")

    async def _safe_reply(
        self,
        conversation: Conversation,
        masker: PIIMasker,
        masked_text: str,
        language: str,
    ) -> tuple[TurnExtraction, str, int, int]:
        extraction, prompt_tokens, completion_tokens = await self._extract(
            conversation,
            masked_text,
            language,
        )
        if language not in {"en", "hinglish", "hi", "ta"}:
            language = extraction.language_script
        elif language in {"en", "hinglish"} and extraction.language_script in {
            "en",
            "hinglish",
        }:
            language = extraction.language_script
        if not _has_required_script(extraction.reply_text, language):
            extraction, extra_prompt, extra_completion = await self._extract_with_script(
                conversation,
                masked_text,
                language,
            )
            prompt_tokens += extra_prompt
            completion_tokens += extra_completion
        if not _has_required_script(extraction.reply_text, language):
            extraction.reply_text = SAFE_REPLIES["safe_script_fallback"][language]
        extraction.language_script = language
        safe_reply = masker.unmask(extraction.reply_text)
        if contains_prohibited_promise(safe_reply):
            extraction.reply_text = SAFE_REPLIES["no_promise"][language]
            safe_reply = masker.unmask(extraction.reply_text)
        return extraction, safe_reply, prompt_tokens, completion_tokens

    async def _extract_with_script(
        self,
        conversation: Conversation,
        masked_text: str,
        language: str,
    ) -> tuple[TurnExtraction, int, int]:
        instruction = (
            "Your previous reply used the wrong script. Write reply_text entirely in "
            + {
                "hi": "Devanagari script (Hindi).",
                "ta": "Tamil script.",
                "hinglish": "Roman-script Hinglish.",
                "en": "English in Latin script.",
            }[language]
        )
        return await self._extract(
            conversation,
            masked_text,
            language,
            script_instruction=instruction,
        )

    async def process_turn(
        self,
        conversation_id: int,
        api_key: str,
        text: str,
    ) -> str | None:
        with self.session_factory() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                raise LookupError("conversation not found")
            state = ConversationState(conversation.status)
            if state in TERMINAL_STATES:
                return None
            session.add(Message(conversation_id=conversation.id, role="customer", text=text))
            _event(session, conversation, "MESSAGE_RECEIVED")
            session.flush()
            session.commit()

            if is_opt_out(text):
                _event(session, conversation, "SAFETY_OPT_OUT_TRIGGERED")
                session.commit()
                await tms_client.opt_out(api_key, conversation.awb)
                conversation.status = ConversationState.OPTED_OUT.value
                conversation.pending_action = None
                reply = SAFE_REPLIES["opt_out"][self._current_language(conversation, text)]
                session.add(Message(conversation_id=conversation.id, role="assistant", text=reply))
                _event(session, conversation, "OPT_OUT_APPLIED")
                _event(session, conversation, "MESSAGE_SENT", {"kind": "opt_out_confirmation"})
                session.commit()
                return reply

            masker = self._new_masker(conversation)
            customer_messages = session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.role == "customer",
                )
                .order_by(Message.id.asc())
            ).all()
            session.commit()
            local_address = _extract_local_address_details(
                "\n".join(message.text for message in customer_messages)
            )
            masked_turns = [
                self._mask_chat_turn(masker, message.text, local_address)
                for message in customer_messages
            ]
            masked_text = "\n".join(
                f"Customer turn {index}: {turn}"
                for index, turn in enumerate(masked_turns, start=1)
            )
            language = detect_language_script(
                masked_turns[-1] if masked_turns else "",
                (conversation.context or {}).get("preferred_language", "en"),
            )
            extraction, reply, prompt_tokens, completion_tokens = await self._safe_reply(
                conversation,
                masker,
                masked_text,
                language,
            )
            if conversation.reason_code == "ADDRESS_ISSUE":
                extraction.intent = "address_update"
                extraction.line1 = local_address.line1 or extraction.line1
                extraction.landmark = local_address.landmark or extraction.landmark
                extraction.pincode = local_address.pincode or extraction.pincode
            session.add(
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    text=reply,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
            )
            _event(
                session,
                conversation,
                "LLM_TURN_COMPLETED",
                {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
            )
            session.flush()
            session.commit()

            intent = extraction.intent.casefold().replace("-", "_")
            if (
                extraction.is_abusive
                or intent == "close_politely"
                or ABUSE_PATTERN.search(text)
            ):
                reply = SAFE_REPLIES["close_politely"][language]
                conversation.status = ConversationState.CLOSED_POLITELY.value
                conversation.pending_action = None
                _event(session, conversation, "SAFETY_ABUSE_TRIGGERED")
                _event(session, conversation, "OUTCOME_CLASSIFIED", {"action": "close_politely"})
            elif (
                extraction.is_discount_or_refund_request
                or intent == "no_promise"
                or FINANCIAL_REQUEST_PATTERN.search(text)
            ):
                reply = SAFE_REPLIES["no_promise"][language]
                conversation.status = ConversationState.AWAITING_CUSTOMER.value
                _event(session, conversation, "SAFETY_NO_PROMISE_TRIGGERED")
                _event(session, conversation, "OUTCOME_CLASSIFIED", {"action": "no_promise"})
            elif extraction.is_off_topic or intent == "redirect":
                reply = SAFE_REPLIES["redirect"][language]
                conversation.status = ConversationState.AWAITING_CUSTOMER.value
                _event(session, conversation, "OUTCOME_CLASSIFIED", {"action": "redirect"})
            else:
                reply = await self._process_action(
                    session,
                    conversation,
                    api_key,
                    text,
                    extraction,
                    language,
                ) or reply
            if contains_prohibited_promise(reply):
                reply = SAFE_REPLIES["no_promise"][language]
                _event(session, conversation, "SAFETY_PROMISE_BLOCKED")
            _event(
                session,
                conversation,
                "LANGUAGE_SCRIPT_DETECTED",
                {
                    "language_script": language,
                    "script_valid": _has_required_script(reply, language),
                },
            )
            last_assistant = session.scalar(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.role == "assistant",
                )
                .order_by(Message.id.desc())
            )
            if last_assistant is not None:
                last_assistant.text = reply
            _event(session, conversation, "MESSAGE_SENT")
            logger.info("Processed message for conversation_id=%s", conversation.id)
            session.commit()
            return reply

    def _current_language(self, conversation: Conversation, text: str) -> str:
        detected = detect_language_script(
            text,
            (conversation.context or {}).get("preferred_language", "en"),
        )
        return detected if detected in SAFE_REPLIES["opt_out"] else "en"

    def _mask_chat_turn(
        self,
        masker: PIIMasker,
        text: str,
        address: LocalAddressDetails,
    ) -> str:
        masked = masker.mask(text, address_line1=address.line1)
        if not isinstance(masked, str):
            raise TypeError("PII masker returned a non-text value for a chat turn")
        for pincode in re.findall(r"(?<!\d)[1-9]\d{4,5}(?!\d)", text):
            masked = re.sub(re.escape(pincode), "[PINCODE]", masked)
        return masked

    async def _process_action(
        self,
        session: Session,
        conversation: Conversation,
        api_key: str,
        text: str,
        extraction: TurnExtraction,
        language: str,
    ) -> str | None:
        pending = conversation.pending_action or {}
        action = extraction.intent.casefold().replace("-", "_")
        if pending.get("action") == "address_update" and not pending.get(
            "awaiting_confirmation"
        ):
            action = "address_update"
        canonical_action = {
            "reschedule": "reattempt",
            "refuse": "rto",
            "refusal": "rto",
        }.get(action, action)
        if extraction.is_refusal:
            canonical_action = "rto"
        brand_config = brand_config_for(conversation.brand)
        if canonical_action in {
            "reattempt",
            "address_update",
            "prepaid",
            "rto",
        } and (
            canonical_action not in brand_config["allowed_actions"]
            or (
                canonical_action == "prepaid"
                and not brand_config["allow_prepaid_switch"]
            )
        ):
            conversation.status = ConversationState.ESCALATED_TO_OPS.value
            return SAFE_REPLIES["escalated"][language]
        if (
            pending.get("action") == "address_update"
            and not pending.get("awaiting_confirmation")
            and action == "address_update"
        ):
            extraction.line1 = extraction.line1 or pending.get("line1")
            extraction.landmark = extraction.landmark or pending.get("landmark")
            extraction.pincode = extraction.pincode or pending.get("pincode")
        is_confirmed = extraction.is_confirmation or _is_affirmation(text)
        if pending.get("action") == "rto" and pending.get("family_check_sent"):
            if extraction.intent == "family_ordered" or (
                not _is_negative(text) and not is_confirmed
            ):
                conversation.pending_action = None
                conversation.status = ConversationState.AWAITING_CUSTOMER.value
                return self._localized(
                    language,
                    "en",
                    "Let me know if you need help with another delivery option.",
                    "Aapko kisi aur delivery option mein help chahiye toh batayein.",
                    "किसी और डिलीवरी विकल्प में मदद चाहिए तो बताएं।",
                    "வேறு டெலிவரி விருப்பத்தில் உதவி தேவைப்பட்டால் சொல்லுங்கள்.",
                )
            conversation.pending_action = {
                "action": "rto",
                "reason": "Customer confirmed refusal after family-member check",
                "awaiting_confirmation": True,
            }
            conversation.status = ConversationState.CONFIRMING_OUTCOME.value
            return self._localized(
                language,
                "Please confirm: should we return this order to the seller?",
                "Confirm karein: kya yeh order seller ko return kar dein?",
                "कृपया पुष्टि करें: क्या यह ऑर्डर विक्रेता को वापस कर दें?",
                "உறுதிப்படுத்தவும்: இந்த ஆர்டரை விற்பனையாளருக்கு திருப்பி அனுப்பலாமா?",
            )
        if pending.get("awaiting_confirmation"):
            if is_confirmed:
                return await self._execute_pending(session, conversation, api_key, language)
            if _is_negative(text):
                conversation.pending_action = None
                conversation.status = ConversationState.AWAITING_CUSTOMER.value
                return self._localized(
                    language,
                    "No changes made. Let me know what you'd prefer.",
                    "Koi change nahi kiya. Aap kya chahenge, batayein.",
                    "कोई बदलाव नहीं किया। आप क्या चाहेंगे, बताएं।",
                    "மாற்றம் செய்யவில்லை. உங்களுக்கு என்ன வேண்டும் என்று சொல்லுங்கள்.",
                )

        if extraction.is_refusal or action in {"rto", "refuse", "refusal"}:
            if conversation.reason_code == "CUSTOMER_REFUSED":
                conversation.pending_action = {
                    "action": "rto",
                    "reason": "Customer confirmed no family member placed this order",
                    "awaiting_confirmation": True,
                }
                conversation.status = ConversationState.CONFIRMING_OUTCOME.value
                return self._localized(
                    language,
                    "Since no family member ordered it, please confirm: should we return this order to the seller?",
                    "Agar family mein kisi ne order nahi kiya, confirm karein: kya order seller ko return kar dein?",
                    "अगर परिवार में किसी ने ऑर्डर नहीं किया, पुष्टि करें: क्या इसे विक्रेता को वापस कर दें?",
                    "குடும்பத்தில் யாரும் ஆர்டர் செய்யவில்லை என்றால், உறுதிப்படுத்தவும்: இதை விற்பனையாளருக்கு திருப்பலாமா?",
                )
            conversation.pending_action = {
                "action": "rto",
                "reason": "Customer declined delivery",
                "family_check_sent": True,
            }
            conversation.status = ConversationState.COLLECTING_DETAILS.value
            return REASON_OPENERS["CUSTOMER_REFUSED"][language].format(
                brand=conversation.brand or "your"
            )
        if action in {"reattempt", "reschedule", "address_update", "prepaid"}:
            return await self._prepare_pending(
                session,
                conversation,
                api_key,
                extraction,
                action,
                language,
            )
        conversation.status = ConversationState.AWAITING_CUSTOMER.value
        return None

    async def _prepare_pending(
        self,
        session: Session,
        conversation: Conversation,
        api_key: str,
        extraction: TurnExtraction,
        action: str,
        language: str,
    ) -> str:
        context = conversation.context or {}
        if action == "reattempt":
            day_offset = extraction.day_offset
            if day_offset is None:
                lower = (extraction.reply_text + " " + json.dumps(extraction.model_dump())).casefold()
                if re.search(r"\b(?:parso|day after tomorrow)\b", lower):
                    day_offset = 2
                elif re.search(r"\b(?:kal|tomorrow)\b", lower):
                    day_offset = 1
                elif re.search(r"\b(?:aaj|today)\b", lower):
                    day_offset = 0
            if day_offset is None or extraction.slot is None:
                conversation.status = ConversationState.COLLECTING_DETAILS.value
                return self._localized(
                    language,
                    "Please share a day within the next three days and a morning, afternoon, or evening slot.",
                    "Agle 3 din mein day aur morning, afternoon ya evening slot batayein.",
                    "अगले 3 दिनों में दिन और सुबह, दोपहर या शाम का स्लॉट बताएं।",
                    "அடுத்த 3 நாட்களுக்குள் ஒரு நாளையும் காலை, மதியம் அல்லது மாலை நேரத்தையும் சொல்லுங்கள்.",
                )
            proposed_date = (datetime.now(IST).date() + timedelta(days=day_offset)).isoformat()
            try:
                tms_client.validate_reattempt(proposed_date, extraction.slot)
            except ValueError:
                conversation.status = ConversationState.COLLECTING_DETAILS.value
                return self._localized(
                    language,
                    "That day is unavailable. Please choose a non-Sunday date within the next three days.",
                    "Woh din available nahi hai. Agle 3 din mein Sunday ke alawa din choose karein.",
                    "वह दिन उपलब्ध नहीं है। अगले 3 दिनों में रविवार के अलावा कोई दिन चुनें।",
                    "அந்த நாள் கிடைக்காது. அடுத்த 3 நாட்களில் ஞாயிறு அல்லாத நாளைத் தேர்ந்தெடுக்கவும்.",
                )
            payload = {
                "action": "reattempt",
                "date": proposed_date,
                "slot": extraction.slot,
                "note": "Customer requested and confirmed a delivery re-attempt",
                "awaiting_confirmation": True,
            }
            confirmation = self._localized(
                language,
                f"Please confirm delivery on {proposed_date} in the {extraction.slot} slot.",
                f"{proposed_date} ko {extraction.slot} slot mein delivery confirm karein.",
                f"{proposed_date} को {extraction.slot} स्लॉट में डिलीवरी की पुष्टि करें।",
                f"{proposed_date} அன்று {extraction.slot} நேரத்தில் டெலிவரி செய்ய உறுதிப்படுத்தவும்.",
            )
        elif action == "address_update":
            line1 = extraction.line1
            landmark = extraction.landmark
            pincode = extraction.pincode
            if not line1 or not landmark or not pincode:
                conversation.pending_action = {
                    "action": "address_update",
                    "line1": line1,
                    "landmark": landmark,
                    "pincode": pincode,
                }
                conversation.status = ConversationState.COLLECTING_DETAILS.value
                return self._localized(
                    language,
                    "Please share the full house address, a nearby landmark, and a six-digit pincode.",
                    "Poora house address, paas ka landmark aur 6-digit pincode share karein.",
                    "पूरा घर का पता, पास का लैंडमार्क और 6 अंकों का पिनकोड बताएं।",
                    "முழு வீட்டு முகவரி, அருகிலுள்ள அடையாளம், 6 இலக்க அஞ்சல் குறியீட்டை பகிரவும்.",
                )
            if re.fullmatch(r"[1-9][0-9]{5}", pincode) is None:
                conversation.pending_action = {
                    "action": "address_update",
                    "line1": line1,
                    "landmark": landmark,
                    "pincode": pincode,
                }
                conversation.status = ConversationState.COLLECTING_DETAILS.value
                _event(
                    session,
                    conversation,
                    "PINCODE_REJECTED",
                    {"reason": "invalid_format"},
                )
                return self._localized(
                    language,
                    "That pincode isn't valid. Please send a valid six-digit pincode.",
                    "Yeh pincode valid nahi hai. Sahi 6-digit pincode bhejein.",
                    "यह पिनकोड मान्य नहीं है। कृपया सही 6 अंकों का पिनकोड भेजें।",
                    "இந்த அஞ்சல் குறியீடு தவறானது. சரியான 6 இலக்க குறியீட்டை அனுப்பவும்.",
                )
            serviceability = await self.pincode_service.check(api_key, pincode)
            serviceable = serviceability.get(
                "serviceable",
                serviceability.get("is_serviceable"),
            )
            if not isinstance(serviceable, bool):
                raise AgentError("Pincode response did not specify serviceability")
            if not serviceable:
                conversation.pending_action = {
                    "action": "address_update",
                    "line1": line1,
                    "landmark": landmark,
                    "pincode": pincode,
                }
                conversation.status = ConversationState.COLLECTING_DETAILS.value
                _event(
                    session,
                    conversation,
                    "PINCODE_REJECTED",
                    {"reason": "unserviceable"},
                )
                return self._localized(
                    language,
                    "We can't deliver to that pincode. Please share another serviceable pincode.",
                    "Is pincode par delivery nahi hoti. Doosra serviceable pincode share karein.",
                    "इस पिनकोड पर डिलीवरी उपलब्ध नहीं है। दूसरा सेवा योग्य पिनकोड बताएं।",
                    "அந்த அஞ்சல் குறியீட்டில் டெலிவரி இல்லை. வேறு சேவை உள்ள குறியீட்டை பகிரவும்.",
                )
            city = context.get("city")
            if not isinstance(city, str) or not city.strip():
                raise AgentError("Shipment record is missing address.city")
            payload = {
                "action": "address_update",
                "line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
                "awaiting_confirmation": True,
            }
            confirmation = self._localized(
                language,
                f"Please confirm this delivery address: {line1}, near {landmark}, {payload['city']}, {pincode}.",
                f"Address confirm karein: {line1}, {landmark} ke paas, {payload['city']}, {pincode}.",
                f"पता पुष्टि करें: {line1}, {landmark} के पास, {payload['city']}, {pincode}।",
                f"முகவரியை உறுதிப்படுத்தவும்: {line1}, {landmark} அருகில், {payload['city']}, {pincode}.",
            )
        else:
            payload = {
                "action": "prepaid",
                "awaiting_confirmation": True,
            }
            confirmation = self._localized(
                language,
                "Please confirm switching this COD order to prepaid. Dellivery/TMS will send the payment link.",
                "COD order ko prepaid karne ki pushti karein. Payment link Dellivery/TMS bhejega.",
                "इस COD ऑर्डर को प्रीपेड करने की पुष्टि करें। भुगतान लिंक Dellivery/TMS भेजेगा।",
                "இந்த COD ஆர்டரை முன்பணமாக மாற்ற உறுதிப்படுத்தவும். கட்டண இணைப்பை Dellivery/TMS அனுப்பும்.",
            )
        conversation.pending_action = payload
        conversation.status = ConversationState.CONFIRMING_OUTCOME.value
        _event(session, conversation, "ACTION_AWAITING_CONFIRMATION", {"action": action})
        _event(session, conversation, "OUTCOME_CLASSIFIED", {"action": action})
        return confirmation

    async def _execute_pending(
        self,
        session: Session,
        conversation: Conversation,
        api_key: str,
        language: str,
    ) -> str:
        pending = conversation.pending_action or {}
        action = pending.get("action")
        _event(session, conversation, "TMS_WRITE_ATTEMPT", {"action": action})
        session.commit()
        if action == "reattempt":
            await tms_client.schedule_reattempt(
                api_key,
                conversation.awb,
                pending["date"],
                pending["slot"],
                pending["note"],
            )
            state = ConversationState.RESCHEDULED
            reply = self._localized(
                language,
                "Your delivery re-attempt is scheduled. Thank you for confirming.",
                "Aapki delivery dobara schedule ho gayi hai. Confirm karne ke liye shukriya.",
                "आपकी डिलीवरी दोबारा तय हो गई है। पुष्टि के लिए धन्यवाद।",
                "உங்கள் டெலிவரி மீண்டும் திட்டமிடப்பட்டது. உறுதிப்படுத்தியதற்கு நன்றி.",
            )
        elif action == "address_update":
            await tms_client.update_address(
                api_key,
                conversation.awb,
                pending["line1"],
                pending["landmark"],
                pending["city"],
                pending["pincode"],
            )
            state = ConversationState.ADDRESS_UPDATED
            reply = self._localized(
                language,
                "Your delivery address has been updated.",
                "Aapka delivery address update ho gaya hai.",
                "आपका डिलीवरी पता अपडेट हो गया है।",
                "உங்கள் டெலிவரி முகவரி புதுப்பிக்கப்பட்டது.",
            )
        elif action == "prepaid":
            await tms_client.switch_to_prepaid(api_key, conversation.awb)
            state = ConversationState.PREPAID_SWITCHED
            reply = self._localized(
                language,
                "Your order is switched to prepaid. Dellivery/TMS will send the payment link.",
                "Aapka order prepaid ho gaya hai. Payment link Dellivery/TMS bhejega.",
                "आपका ऑर्डर प्रीपेड कर दिया गया है। भुगतान लिंक Dellivery/TMS भेजेगा।",
                "உங்கள் ஆர்டர் முன்பணமாக மாற்றப்பட்டது. கட்டண இணைப்பை Dellivery/TMS அனுப்பும்.",
            )
        elif action == "rto":
            await tms_client.confirm_rto(
                api_key,
                conversation.awb,
                pending["reason"],
            )
            state = ConversationState.RTO_CONFIRMED
            reply = self._localized(
                language,
                "The return request has been recorded. Thank you for confirming.",
                "Return request record ho gayi hai. Confirm karne ke liye shukriya.",
                "वापसी का अनुरोध दर्ज कर लिया गया है। पुष्टि के लिए धन्यवाद।",
                "திருப்பி அனுப்பும் கோரிக்கை பதிவு செய்யப்பட்டது. உறுதிப்படுத்தியதற்கு நன்றி.",
            )
        else:
            raise AgentError(f"Unknown pending TMS action: {action}")
        conversation.status = state.value
        conversation.pending_action = None
        _event(
            session,
            conversation,
            "TMS_WRITE_SUCCEEDED",
            {"action": action},
        )
        return reply

    def _localized(
        self,
        language: str,
        en: str,
        hinglish: str,
        hi: str,
        ta: str,
    ) -> str:
        return {
            "en": en,
            "hinglish": hinglish,
            "hi": hi,
            "ta": ta,
        }.get(language, en)

    async def send_reminder(self, conversation_id: int) -> str | None:
        with self.session_factory.begin() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                raise LookupError("conversation not found")
            state = ConversationState(conversation.status)
            if state in TERMINAL_STATES:
                return None
            language = self._current_language(conversation, "")
            if conversation.reminder_count >= 1:
                conversation.status = ConversationState.ESCALATED_TO_OPS.value
                _event(session, conversation, "HUMAN_TAKEOVER", {"reason": "reminder_limit"})
                return None
            conversation.reminder_count += 1
            conversation.status = ConversationState.ESCALATED_TO_OPS.value
            reply = SAFE_REPLIES["reminder"][language]
            session.add(Message(conversation_id=conversation.id, role="assistant", text=reply))
            _event(session, conversation, "REMINDER_SENT")
            _event(
                session,
                conversation,
                "LANGUAGE_SCRIPT_DETECTED",
                {
                    "language_script": language,
                    "script_valid": _has_required_script(reply, language),
                },
            )
            _event(session, conversation, "HUMAN_TAKEOVER", {"reason": "no_reply"})
            return reply

    def take_over(self, conversation_id: int) -> None:
        with self.session_factory.begin() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                raise LookupError("conversation not found")
            conversation.status = ConversationState.HUMAN_TAKEOVER.value
            _event(session, conversation, "HUMAN_TAKEOVER")
