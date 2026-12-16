"""Make the service usable without knowing any command.

1. A numbered menu. HELP, MENU, MADAD, मदत, hi, namaste, ? or 0 all show it, and replying 1-5
   explains that service with an example. A first-time missed call also gets the menu.
2. Free text in Hindi, Marathi or English, typed in Latin or Devanagari, is turned into the
   commands the rest of the system understands, without needing Bedrock. For example
   "कांदा भाव लासलगाव" becomes KANDA LASALGAON, and "kal nashik mein baarish hogi kya"
   becomes MAUSAM NASHIK. Anything it does not recognise is passed on unchanged.
"""

from __future__ import annotations

import re

from community import INDIC_DIGITS

MENU_WORDS = {"HELP", "MENU", "MADAD", "MADAT", "START", "HI", "HELLO", "HII", "NAMASTE", "NAMASKAR", "INFO",
              "?", "0", "मदत", "मदद", "नमस्ते", "नमस्कार", "मेनू", "हेल्प"}
MENU = ("Reply 1 Bhav/MSP, 2 Mausam/Hava/Alert, 3 Dakhla, 4 Yojana/Ration, 5 Fraud/Majuri, 6 Pani/train, 7 SOS. "
        "Or ask in Hindi/Marathi/English")
SUBMENU = {
    "1": "Bhav: KANDA LASALGAON or TOMATO PUNE. Govt MSP: MSP SOYABEAN or MSP KAPUS. A missed call repeats your last answer",
    "2": "Mausam: MAUSAM NASHIK. Air: HAVA THANE. Govt disaster alerts: ALERT THANE, or ALERT ON THANE to get them by SMS",
    "3": "Dakhla: UTPANNA DAKHLA, JAAT DAKHLA, NAVIN RATION = where + legal deadline. Applied? APPLIED UTPANNA 05-12, we SMS you if late",
    "4": "Yojana: ask e.g. pension kaise milega, PM Kisan, Ayushman. Ration quota: RATION PHH 4. Fake college? FAKE UNI + name",
    "5": "Money: FRAUD if money left your account. ROJGAR for rural jobs daily wage. PIN 400601 for district + post office",
    "6": "Report: WAGLE PANI NAHI or CENTRAL TRAIN LATE 20. Check: PANI WAGLE. Shown when 2+ people agree",
    "7": "Safety: SAFE ADD 98xxxxxxxx saves family. SOS or 3 missed calls alerts them. CHECKIN ON: 1 missed call a day or family is told",
}

COMMODITY_WORDS = {
    "KANDA": "KANDA", "KANDE": "KANDA", "PYAZ": "KANDA", "PYAAZ": "KANDA", "PYAJ": "KANDA", "ONION": "KANDA",
    "ONIONS": "KANDA", "कांदा": "KANDA", "कांद्याचा": "KANDA", "कांद्याला": "KANDA", "कांदे": "KANDA",
    "प्याज": "KANDA", "प्याज़": "KANDA",
    "TOMATO": "TOMATO", "TAMATAR": "TOMATO", "TAMATER": "TOMATO", "टोमॅटो": "TOMATO", "टोमाटो": "TOMATO",
    "टमाटर": "TOMATO", "टमाटा": "TOMATO",
    "BATATA": "POTATO", "ALOO": "POTATO", "ALU": "POTATO", "POTATO": "POTATO", "बटाटा": "POTATO",
    "आलू": "POTATO", "आलु": "POTATO",
    "SOYABEAN": "SOYABEAN", "SOYBEAN": "SOYABEAN", "SOYA": "SOYABEAN", "सोयाबीन": "SOYABEAN",
    "KAPAS": "COTTON", "COTTON": "COTTON", "कापूस": "COTTON", "कपास": "COTTON",
    "DRAKSHA": "GRAPES", "GRAPES": "GRAPES", "ANGOOR": "GRAPES", "द्राक्ष": "GRAPES", "द्राक्षे": "GRAPES",
    "अंगूर": "GRAPES",
    "DALIMB": "POMEGRANATE", "ANAR": "POMEGRANATE", "POMEGRANATE": "POMEGRANATE", "डाळिंब": "POMEGRANATE",
    "अनार": "POMEGRANATE",
}
WEATHER_WORDS = {"MAUSAM", "MOSAM", "MAUSUM", "HAVAMAN", "HAWAMAN", "WEATHER", "BAARISH", "BARISH", "BARSAAT",
                 "PAUS", "PAOOS", "RAIN", "TAPMAN", "TEMPERATURE", "FORECAST", "हवामान", "मौसम", "पाऊस", "पाउस",
                 "बारिश", "बरसात", "तापमान"}
PLACES = {
    "लासलगाव": "LASALGAON", "LASALGAV": "LASALGAON", "नाशिक": "NASHIK", "नासिक": "NASHIK", "NASIK": "NASHIK",
    "पुणे": "PUNE", "PUNA": "PUNE", "POONA": "PUNE", "मुंबई": "MUMBAI", "BOMBAY": "MUMBAI", "वाशी": "VASHI",
    "पिंपळगाव": "PIMPALGAON", "सोलापूर": "SOLAPUR", "SHOLAPUR": "SOLAPUR", "नागपूर": "NAGPUR", "नागपुर": "NAGPUR",
    "कोल्हापूर": "KOLHAPUR", "कोल्हापुर": "KOLHAPUR", "अहमदनगर": "AHMEDNAGAR", "अहिल्यानगर": "AHMEDNAGAR",
    "NAGAR": "AHMEDNAGAR", "जळगाव": "JALGAON", "जलगांव": "JALGAON", "ठाणे": "THANE", "ठाणा": "THANE",
    "औरंगाबाद": "AURANGABAD", "छत्रपती": "AURANGABAD", "SAMBHAJINAGAR": "AURANGABAD", "सातारा": "SATARA",
    "सांगली": "SANGLI", "लातूर": "LATUR", "बीड": "BEED", "अकोला": "AKOLA", "अमरावती": "AMRAVATI",
    "धुळे": "DHULE", "नांदेड": "NANDED", "रत्नागिरी": "RATNAGIRI", "दिल्ली": "DELHI", "इंदौर": "INDORE",
}
KNOWN_PLACES = set(PLACES.values()) | {
    "LASALGAON", "NASHIK", "PUNE", "MUMBAI", "VASHI", "PIMPALGAON", "SOLAPUR", "NAGPUR", "KOLHAPUR", "AHMEDNAGAR",
    "JALGAON", "THANE", "AURANGABAD", "SATARA", "SANGLI", "LATUR", "BEED", "AKOLA", "AMRAVATI", "DHULE",
    "NANDED", "RATNAGIRI", "DELHI", "INDORE", "NIPHAD", "YEOLA", "MALEGAON", "SINNAR", "BARAMATI", "PANDHARPUR"}
NOT_PLACES = {"WILL", "IT", "IS", "THERE", "BE", "TODAY", "TOMORROW", "KAL", "AAJ", "PARSO", "KYA", "HOGI", "HOGA",
              "HOIL", "YENAR", "PADEGA", "PADNAR", "KADHI", "KAB", "ME", "MEIN", "MADHE", "LA", "KA", "KI", "HAI",
              "AAHE", "HOW", "WHAT", "WHEN", "IN", "AT", "THE", "AND", "OR", "SANGA", "BATAO", "THODA", "JYADA",
              "उद्या", "आज", "कल", "क्या", "होगी", "होईल", "येणार", "कधी", "कब", "में", "मध्ये", "है", "आहे"}
MANDI_WORDS = {"BHAV", "BHAAV", "DAR", "RATE", "PRICE", "MANDI", "BAZAR", "BAJAR", "भाव", "बाजारभाव", "दर", "मंडी",
               "बाजार"}


SINGLE_WORDS = {
    **{w: "Farmers: KANDA LASALGAON (price), MSP SOYABEAN, MAUSAM NASHIK, PM KISAN, ROJGAR (wage). Kisan Call Centre 1551"
       for w in ("KISAN", "SHETKARI", "FARMER", "KHETI", "SHETI", "किसान", "शेतकरी", "शेती", "खेती")},
    **{w: "Yojana: ask PM KISAN, PENSION, AYUSHMAN, RATION, SCHOLARSHIP, FASAL BIMA. Certificates: DAKHLA. Or HELP"
       for w in ("YOJANA", "SCHEME", "SCHEMES", "YOJNA", "योजना")},
    "PIN": "PIN code: send PIN + 6 digits, e.g. PIN 400601, to get district and post offices. Src India Post",
    "PINCODE": "PIN code: send PIN + 6 digits, e.g. PIN 400601, to get district and post offices. Src India Post",
}


def menu_reply(command: str) -> str | None:
    """Return the menu or a sub-menu if the message asks for help; otherwise None."""
    text = command.translate(INDIC_DIGITS).strip().upper().rstrip(".!")
    if text in SUBMENU:
        return SUBMENU[text]
    # One word is what people type on a keypad phone: point each to its service instead of "not sure".
    if text in SINGLE_WORDS:
        return SINGLE_WORDS[text]
    if text in MENU_WORDS or text.split()[:1] and text.split()[0] in {"HELP", "MENU", "MADAD", "मदत", "मदद"}:
        return MENU
    return None


def normalize(text: str) -> str:
    """Turn free-form price or weather messages into canonical commands; leave anything else unchanged."""
    words = [w for w in re.split(r"[\s,.;:!?/\-]+", text.translate(INDIC_DIGITS).upper()) if w]
    places = [PLACES.get(w, w) for w in words if PLACES.get(w, w) in KNOWN_PLACES]
    commodity = next((COMMODITY_WORDS[w] for w in words if w in COMMODITY_WORDS), None)
    if any(w in WEATHER_WORDS for w in words):
        if places:
            return f"MAUSAM {places[0]}"
        rest = [w for w in words if w not in WEATHER_WORDS and w not in NOT_PLACES]
        if 1 <= len(rest) <= 2 and len(words) <= 4:  # short "पाऊस वणी": let the weather service geocode it
            return "MAUSAM " + " ".join(rest)
        return text
    if commodity and (places or any(w in MANDI_WORDS for w in words) or len(words) <= 2):
        return f"{commodity} {places[0]}" if places else commodity
    return text
