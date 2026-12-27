export const ACTIONS = ["reattempt", "address_update", "prepaid", "rto"];
export const LANGUAGES = ["en", "hinglish", "hi", "ta"];
export const REASONS = [
  "ADDRESS_ISSUE",
  "COD_NOT_READY",
  "CUSTOMER_NOT_REACHABLE",
  "CUSTOMER_REFUSED",
  "FUTURE_DELIVERY_REQUESTED",
];

export const REASON_LABEL = {
  ADDRESS_ISSUE: "Address issue",
  COD_NOT_READY: "COD not ready",
  CUSTOMER_NOT_REACHABLE: "Not reachable",
  CUSTOMER_REFUSED: "Customer refused",
  FUTURE_DELIVERY_REQUESTED: "Future delivery",
};

export const LANG_LABEL = {
  en: "English",
  hinglish: "Hinglish",
  hi: "Hindi",
  ta: "Tamil",
};

export const LANG_SHORT = {
  en: "EN",
  hinglish: "HG",
  hi: "HI",
  ta: "TA",
};

export const STATUS_LABEL = {
  INITIATED: "New",
  AWAITING_CUSTOMER: "Awaiting reply",
  REMINDER_SENT: "Reminder sent",
  COLLECTING_DETAILS: "Collecting info",
  CONFIRMING_OUTCOME: "Confirming",
  RESCHEDULED: "Rescheduled",
  ADDRESS_UPDATED: "Address updated",
  PREPAID_SWITCHED: "Prepaid",
  RTO_CONFIRMED: "RTO confirmed",
  OPTED_OUT: "Opted out",
  CLOSED_POLITELY: "Closed",
  ESCALATED_TO_OPS: "Escalated",
  HUMAN_TAKEOVER: "Takeover",
};

export const STATUS_TONE = {
  RESCHEDULED: { pill: "bg-[#E7F1EC] text-[#154433] border-[#B8D7C8]", dot: "bg-[#1E5C45]" },
  ADDRESS_UPDATED: { pill: "bg-[#E7F1EC] text-[#154433] border-[#B8D7C8]", dot: "bg-[#1E5C45]" },
  PREPAID_SWITCHED: { pill: "bg-[#E7F1EC] text-[#154433] border-[#B8D7C8]", dot: "bg-[#1E5C45]" },
  RTO_CONFIRMED: { pill: "bg-[#FBECE7] text-[#9A2F14] border-[#ECC1B4]", dot: "bg-[#D94E28]" },
  OPTED_OUT: { pill: "bg-[#EFECE5] text-[#5F5A51] border-[#DBD5C9]", dot: "bg-[#8F877B]" },
  CLOSED_POLITELY: { pill: "bg-[#EFECE5] text-[#5F5A51] border-[#DBD5C9]", dot: "bg-[#8F877B]" },
  HUMAN_TAKEOVER: { pill: "bg-[#F9F0DE] text-[#835408] border-[#E7CFA2]", dot: "bg-[#B87B14]" },
  ESCALATED_TO_OPS: { pill: "bg-[#F9F0DE] text-[#835408] border-[#E7CFA2]", dot: "bg-[#B87B14]" },
  CONFIRMING_OUTCOME: { pill: "bg-[#EAEFF8] text-[#24325B] border-[#C6D2EA]", dot: "bg-[#2B3A67]" },
  COLLECTING_DETAILS: { pill: "bg-[#EAEFF8] text-[#24325B] border-[#C6D2EA]", dot: "bg-[#2B3A67]" },
  REMINDER_SENT: { pill: "bg-[#F3EFE8] text-[#49453E] border-[#DAD3C6]", dot: "bg-[#746E64]" },
};

export const RESCUED_SET = new Set(["RESCHEDULED", "ADDRESS_UPDATED", "PREPAID_SWITCHED"]);
export const OPS_SET = new Set(["HUMAN_TAKEOVER", "ESCALATED_TO_OPS"]);
export const ACTIVE_SET = new Set([
  "INITIATED",
  "AWAITING_CUSTOMER",
  "REMINDER_SENT",
  "COLLECTING_DETAILS",
  "CONFIRMING_OUTCOME",
]);

export const QUICK_SCENARIOS = [
  {
    id: "addr-en",
    code: "01",
    title: "Address Issue",
    badge: "English",
    customer_name: "Ananya Rao",
    reason_code: "ADDRESS_ISSUE",
    language: "en",
    swatch: "bg-[#2B3A67]",
  },
  {
    id: "cod-hg",
    code: "02",
    title: "COD Not Ready",
    badge: "Hinglish",
    customer_name: "Rohan Sharma",
    reason_code: "COD_NOT_READY",
    language: "hinglish",
    swatch: "bg-[#1E5C45]",
  },
  {
    id: "unreach-hi",
    code: "03",
    title: "Not Reachable",
    badge: "Hindi",
    customer_name: "Priya Verma",
    reason_code: "CUSTOMER_NOT_REACHABLE",
    language: "hi",
    swatch: "bg-[#D94E28]",
  },
  {
    id: "refuse-ta",
    code: "04",
    title: "Refused Order",
    badge: "Tamil",
    customer_name: "Karthik Nair",
    reason_code: "CUSTOMER_REFUSED",
    language: "ta",
    swatch: "bg-[#B87B14]",
  },
];

export const SAMPLE_REPLIES = {
  en: [
    "Please deliver tomorrow evening",
    "Yes, please confirm that slot",
    "Switch to prepaid please",
    "Can you give me a discount?",
  ],
  hinglish: [
    "Kal shaam ko deliver kar do please",
    "Haan confirm kar do",
    "Prepaid payment link bhej do",
    "Discount mil sakta hai kya?",
  ],
  hi: [
    "कल शाम को डिलीवर कर दीजिए",
    "हाँ, कन्फर्म कर दीजिए",
    "ऑनलाइन पेमेंट लिंक भेज दीजिए",
    "क्या कोई डिस्काउंट मिलेगा?",
  ],
  ta: [
    "நாளை மாலை டெலிவரி செய்யுங்கள்",
    "ஆம், உறுதி செய்யுங்கள்",
    "எனக்கு தள்ளுபடி தர முடியுமா?",
    "STOP",
  ],
};

export function nextValidIstDate() {
  const nowIst = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  const candidate = new Date(nowIst);
  candidate.setDate(candidate.getDate() + 1);
  if (candidate.getDay() === 0) candidate.setDate(candidate.getDate() + 1);
  const year = candidate.getFullYear();
  const month = String(candidate.getMonth() + 1).padStart(2, "0");
  const day = String(candidate.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function cx(...classes) {
  return classes.filter(Boolean).join(" ");
}

export function initials(name = "Customer") {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0])
      .join("")
      .toUpperCase() || "CU"
  );
}

export function shortTime(value) {
  if (!value) return "—";
  try {
    return new Intl.DateTimeFormat("en-IN", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Asia/Kolkata",
    }).format(new Date(value));
  } catch {
    return "—";
  }
}

export function safeError(error) {
  return error instanceof Error ? error.message : "Something went wrong";
}
