"""Simulated staff for the text-test mode.

Each staff member has a persona (see crm/generate.py): how often they answer, which reasons they
tend to give, whether they mumble the first reply or switch language. A PersonaChannel plays that
person on a call: it decides whether they pick up, and answers the agent's questions with
phrases in their language. The ground truth (reason and time) is recorded so the extractor's
accuracy can be measured on whole simulated runs.

Persona phrases are written for this project; they are deliberately varied (with and without a
time, with relative times like "in half an hour", sometimes switching language) so that the
extractor has real work to do.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

# --------------------------------------------------------------------------- phrasebook
# {time} is filled with a spoken time phrase in the same language.
REASON_PHRASES: dict[str, dict[str, list[str]]] = {
    "forgot_to_mark": {
        "en": ["Sorry, I am already at work, I just forgot to mark attendance in the app. I will mark it {time}.",
               "Oh, I forgot to mark it. I'm in the field already."],
        "hi": ["माफ़ कीजिए, मैं काम पर हूँ, ऐप में हाज़िरी लगाना भूल गया। {time} तक लगा दूँगा।",
               "अरे, हाज़िरी लगाना भूल गया, मैं फ़ील्ड में ही हूँ।"],
        "mr": ["माफ करा, मी कामावर आहे, ॲपमध्ये हजेरी लावायला विसरलो. {time} लावतो.",
               "अरे, हजेरी लावायला विसरलो, मी फील्डमध्येच आहे."],
        "ta": ["மன்னிக்கவும், நான் வேலையில் இருக்கிறேன், ஆப்பில் வருகையைப் பதிவு செய்ய மறந்துவிட்டேன். {time} பதிவு செய்கிறேன்.",
               "அய்யோ, வருகை போட மறந்துவிட்டேன், நான் ஃபீல்டில்தான் இருக்கிறேன்."],
        "te": ["క్షమించండి, నేను పనిలోనే ఉన్నాను, యాప్‌లో హాజరు వేయడం మర్చిపోయాను. {time} వేస్తాను.",
               "అయ్యో, హాజరు వేయడం మర్చిపోయాను, నేను ఫీల్డ్‌లోనే ఉన్నాను."],
        "ml": ["ക്ഷമിക്കണം, ഞാൻ ജോലിയിലാണ്, ആപ്പിൽ ഹാജർ രേഖപ്പെടുത്താൻ മറന്നുപോയി. {time} രേഖപ്പെടുത്താം.",
               "അയ്യോ, ഹാജർ ഇടാൻ മറന്നു, ഞാൻ ഫീൽഡിൽ തന്നെയുണ്ട്."],
    },
    "dealer_visit": {
        "en": ["I went straight to a dealer visit this morning. I will check in {time}.",
               "I'm at a dealer's shop for an order, I'll check in after this."],
        "hi": ["मैं सुबह सीधे डीलर विज़िट पर गया था। {time} चेक इन कर दूँगा।",
               "मैं डीलर की दुकान पर ऑर्डर के लिए आया हूँ, इसके बाद चेक इन करूँगा।"],
        "mr": ["मी सकाळी थेट डीलर भेटीला गेलो होतो. {time} चेक इन करतो.",
               "मी ऑर्डरसाठी डीलरच्या दुकानात आहे, नंतर चेक इन करतो."],
        "ta": ["காலையில் நேராக டீலர் விசிட்டுக்கு போனேன். {time} செக் இன் செய்கிறேன்.",
               "ஆர்டருக்காக டீலர் கடையில் இருக்கிறேன், அப்புறம் செக் இன் செய்கிறேன்."],
        "te": ["ఉదయం నేరుగా డీలర్ విజిట్‌కి వెళ్ళాను. {time} చెక్ ఇన్ చేస్తాను.",
               "ఆర్డర్ కోసం డీలర్ షాపులో ఉన్నాను, తర్వాత చెక్ ఇన్ చేస్తాను."],
        "ml": ["രാവിലെ നേരെ ഡീലർ വിസിറ്റിന് പോയി. {time} ചെക്ക് ഇൻ ചെയ്യാം.",
               "ഓർഡറിനായി ഡീലറുടെ കടയിലാണ്, കഴിഞ്ഞ് ചെക്ക് ഇൻ ചെയ്യാം."],
    },
    "travelling": {
        "en": ["I am travelling, the bus got delayed. I should reach and check in {time}.",
               "Stuck in traffic on the highway, I'm on the way."],
        "hi": ["मैं सफ़र में हूँ, बस लेट हो गई। {time} पहुँचकर चेक इन करूँगा।",
               "हाईवे पर ट्रैफ़िक में फँसा हूँ, रास्ते में हूँ।"],
        "mr": ["मी प्रवासात आहे, बस उशिरा आली. {time} पोहोचून चेक इन करतो.",
               "हायवेवर ट्रॅफिकमध्ये अडकलो आहे, रस्त्यात आहे."],
        "ta": ["நான் பயணத்தில் இருக்கிறேன், பஸ் தாமதமாகிவிட்டது. {time} வந்து செக் இன் செய்கிறேன்.",
               "நெடுஞ்சாலையில் டிராஃபிக்கில் மாட்டிக்கொண்டேன், வழியில் இருக்கிறேன்."],
        "te": ["నేను ప్రయాణంలో ఉన్నాను, బస్సు ఆలస్యమైంది. {time} చేరుకుని చెక్ ఇన్ చేస్తాను.",
               "హైవే మీద ట్రాఫిక్‌లో ఇరుక్కున్నాను, దారిలో ఉన్నాను."],
        "ml": ["ഞാൻ യാത്രയിലാണ്, ബസ് വൈകി. {time} എത്തി ചെക്ക് ഇൻ ചെയ്യാം.",
               "ഹൈവേയിൽ ട്രാഫിക്കിൽ കുടുങ്ങി, വഴിയിലാണ്."],
    },
    "sick": {
        "en": ["I am not feeling well today, I have fever. I don't think I can come today."],
        "hi": ["आज मेरी तबीयत ठीक नहीं है, बुखार है। आज नहीं आ पाऊँगा।"],
        "mr": ["आज माझी तब्येत बरी नाही, ताप आहे. आज येऊ शकणार नाही."],
        "ta": ["இன்று எனக்கு உடம்பு சரியில்லை, காய்ச்சல் இருக்கிறது. இன்று வர முடியாது."],
        "te": ["ఈరోజు నాకు ఒంట్లో బాగాలేదు, జ్వరంగా ఉంది. ఈరోజు రాలేను."],
        "ml": ["ഇന്ന് എനിക്ക് സുഖമില്ല, പനിയുണ്ട്. ഇന്ന് വരാൻ പറ്റില്ല."],
    },
    "personal_emergency": {
        "en": ["There is an emergency at home, my father is in hospital."],
        "hi": ["घर पर इमरजेंसी है, पिताजी अस्पताल में हैं।"],
        "mr": ["घरी इमर्जन्सी आहे, वडील हॉस्पिटलमध्ये आहेत."],
        "ta": ["வீட்டில் அவசரநிலை, அப்பா மருத்துவமனையில் இருக்கிறார்."],
        "te": ["ఇంట్లో ఎమర్జెన్సీ, నాన్నగారు ఆసుపత్రిలో ఉన్నారు."],
        "ml": ["വീട്ടിൽ ഒരു എമർജൻസി ഉണ്ട്, അച്ഛൻ ആശുപത്രിയിലാണ്."],
    },
    "leave_not_applied": {
        "en": ["I am on leave today, I told my manager but forgot to apply in the system."],
        "hi": ["आज मैं छुट्टी पर हूँ, मैनेजर को बताया था पर सिस्टम में अप्लाई करना भूल गया।"],
        "mr": ["आज मी रजेवर आहे, मॅनेजरला सांगितलं होतं पण सिस्टममध्ये अर्ज करायला विसरलो."],
        "ta": ["இன்று நான் விடுப்பில் இருக்கிறேன், மேனேஜரிடம் சொன்னேன் ஆனால் சிஸ்டத்தில் விண்ணப்பிக்க மறந்துவிட்டேன்."],
        "te": ["ఈరోజు నేను సెలవులో ఉన్నాను, మేనేజర్‌కి చెప్పాను కానీ సిస్టమ్‌లో అప్లై చేయడం మర్చిపోయాను."],
        "ml": ["ഇന്ന് ഞാൻ ലീവിലാണ്, മാനേജരോട് പറഞ്ഞിരുന്നു പക്ഷേ സിസ്റ്റത്തിൽ അപേക്ഷിക്കാൻ മറന്നു."],
    },
    "refused": {
        "en": ["I am busy right now, I don't want to discuss this on the phone."],
        "hi": ["मैं अभी बिज़ी हूँ, इस बारे में फ़ोन पर बात नहीं करना चाहता।"],
        "mr": ["मी आत्ता कामात आहे, याबद्दल फोनवर बोलायचं नाही."],
        "ta": ["நான் இப்போது பிஸியாக இருக்கிறேன், இதைப் பற்றி போனில் பேச விரும்பவில்லை."],
        "te": ["నేను ఇప్పుడు బిజీగా ఉన్నాను, దీని గురించి ఫోన్‌లో మాట్లాడను."],
        "ml": ["ഞാൻ ഇപ്പോൾ തിരക്കിലാണ്, ഇതിനെക്കുറിച്ച് ഫോണിൽ സംസാരിക്കാൻ താൽപ്പര്യമില്ല."],
    },
    "other": {
        "en": ["My phone battery died and the app was not opening. I will check in {time}."],
        "hi": ["मेरा फ़ोन बंद हो गया था और ऐप नहीं खुल रहा था। {time} चेक इन करूँगा।"],
        "mr": ["माझा फोन बंद पडला होता आणि ॲप उघडत नव्हतं. {time} चेक इन करतो."],
        "ta": ["என் போன் சார்ஜ் இல்லாமல் அணைந்துவிட்டது, ஆப் திறக்கவில்லை. {time} செக் இன் செய்கிறேன்."],
        "te": ["నా ఫోన్ ఛార్జ్ అయిపోయింది, యాప్ ఓపెన్ కాలేదు. {time} చెక్ ఇన్ చేస్తాను."],
        "ml": ["എന്റെ ഫോൺ ചാർജ് തീർന്നു, ആപ്പ് തുറന്നില്ല. {time} ചെക്ക് ഇൻ ചെയ്യാം."],
    },
}

# English versions (for the transcript's English column), same order as above
REASON_EN: dict[str, list[str]] = {k: v["en"] for k, v in REASON_PHRASES.items()}

UNCLEAR = {
    "en": "Hello? Hello... sorry, the network is bad, can you repeat?",
    "hi": "हैलो? हैलो... नेटवर्क ठीक नहीं है, फिर से बोलिए?",
    "mr": "हॅलो? हॅलो... नेटवर्क नाहीये, परत सांगा?",
    "ta": "ஹலோ? ஹலோ... சிக்னல் சரியில்லை, மறுபடியும் சொல்லுங்கள்?",
    "te": "హలో? హలో... సిగ్నల్ సరిగా లేదు, మళ్ళీ చెప్పండి?",
    "ml": "ഹലോ? ഹലോ... റേഞ്ച് ഇല്ല, ഒന്നുകൂടി പറയാമോ?",
}
WRONG_PERSON = {
    "en": "Wrong number, there is no one by that name here.",
    "hi": "गलत नंबर है, यहाँ इस नाम का कोई नहीं है।",
    "mr": "चुकीचा नंबर आहे, इथे या नावाचं कोणी नाही.",
    "ta": "தவறான எண், இங்கே அந்தப் பெயரில் யாரும் இல்லை.",
    "te": "రాంగ్ నంబర్, ఇక్కడ ఆ పేరుతో ఎవరూ లేరు.",
    "ml": "റോങ് നമ്പർ ആണ്, ഇവിടെ ആ പേരിൽ ആരുമില്ല.",
}
TIME_ONLY = {
    "en": "Around {time}.", "hi": "लगभग {time}।", "mr": "साधारण {time}.", "ta": "சுமார் {time}.",
    "te": "సుమారు {time}.", "ml": "ഏകദേശം {time}.",
}
HELP = {
    "en": " Please help me, I may need a few days.", "hi": " कृपया मदद कीजिए, कुछ दिन लग सकते हैं।",
    "mr": " कृपया मदत करा, काही दिवस लागतील.", "ta": " தயவுசெய்து உதவுங்கள், சில நாட்கள் ஆகலாம்.",
    "te": " దయచేసి సహాయం చేయండి, కొన్ని రోజులు పట్టవచ్చు.", "ml": " ദയവായി സഹായിക്കണം, കുറച്ച് ദിവസം വേണ്ടിവരും.",
}
HELP_EN = " Please help me, I may need a few days."


def time_phrase(lang: str, t: datetime, now: datetime) -> tuple[str, str]:
    """Spoken time in `lang` (+ English). Sometimes relative ("in half an hour"), mostly clock time."""
    mins = round((t - now.replace(second=0, microsecond=0)).total_seconds() / 60)
    if mins == 30:
        return {"en": "in half an hour", "hi": "आधे घंटे में", "mr": "अर्ध्या तासात", "ta": "அரை மணி நேரத்தில்",
                "te": "అరగంటలో", "ml": "അര മണിക്കൂറിനുള്ളിൽ"}[lang], "in half an hour"
    if mins == 60:
        return {"en": "in one hour", "hi": "एक घंटे में", "mr": "एका तासात", "ta": "ஒரு மணி நேரத்தில்",
                "te": "ఒక గంటలో", "ml": "ഒരു മണിക്കൂറിനുള്ളിൽ"}[lang], "in one hour"
    h12 = t.hour % 12 or 12
    half = t.minute == 30
    en = f"by {h12}:30" if half else f"by {h12} o'clock"
    if lang == "en":
        return en, en
    if lang == "hi":
        return (f"साढ़े {h12} बजे" if half else f"{h12} बजे"), en
    if lang == "mr":
        return (f"साडे {h12} वाजता" if half else f"{h12} वाजता"), en
    if lang == "ta":
        return (f"{h12}:30 மணிக்கு" if half else f"{h12} மணிக்கு"), en
    if lang == "te":
        return (f"{h12}:30 కి" if half else f"{h12} గంటలకు"), en
    return (f"{h12}.30-ന്" if half else f"{h12} മണിക്ക്"), en  # ml


# --------------------------------------------------------------------------- persona channel
@dataclass
class PersonaChannel:
    """Plays one staff member on one call (text-test mode)."""
    staff: dict
    rng: random.Random
    now: datetime
    pending_leave: bool = False
    truth: dict = field(default_factory=dict)
    _lang: str = ""
    _reason: str = ""
    _time: Optional[datetime] = None
    _first: bool = True

    def __post_init__(self):
        p = self.staff["persona"]
        self._lang = self.staff["language"]
        weights = dict(p["reasons"])
        if self.pending_leave:
            weights = {"leave_not_applied": 1}
        keys = list(weights)
        self._reason = self.rng.choices(keys, weights=[weights[k] for k in keys])[0]
        base = self.now.replace(second=0, microsecond=0)
        if self.rng.random() < 0.3:
            self._time = base + timedelta(minutes=self.rng.choice([30, 60]))
        else:  # clock time on the next half hour, 30 to 180 minutes away
            m = (base.minute // 30 + 1) * 30
            first = base.replace(minute=0) + timedelta(minutes=m)
            self._time = first + timedelta(minutes=30 * self.rng.randint(0, 4))
        has_time = self._reason in ("forgot_to_mark", "dealer_visit", "travelling", "other")
        help_ = self._reason == "personal_emergency" or (self.rng.random() < p.get("needs_help_rate", 0)
                                                           and self._reason in ("sick",))
        self.truth = {"reason": self._reason, "expected_checkin": self._time.strftime("%H:%M") if has_time else None,
                      "needs_help": help_, "language": self._lang}

    # -- the call ---------------------------------------------------------------------------
    def pick_up(self) -> str:
        p = self.staff["persona"]
        if self.rng.random() < p["answer_rate"]:
            return "answered"
        outcome = "voicemail" if self.rng.random() < p.get("voicemail_share", 0.3) else "no_answer"
        self.truth = {"reason": "no_answer", "expected_checkin": None, "needs_help": False, "language": self._lang}
        return outcome

    def reply(self, asked: str) -> dict:
        """Answer the agent's question. asked = greet | ask_again | ask_time."""
        p = self.staff["persona"]
        lang = self._lang
        if self.rng.random() < p.get("code_switch", 0):  # switches language for this reply (and stays)
            lang = self._lang = p.get("alt_language", "en")
            self.truth["switched_to"] = lang
        if asked == "greet" and self._first:
            self._first = False
            if self.rng.random() < p.get("wrong_person_rate", 0):
                self.truth.update({"reason": "other", "wrong_person": True, "expected_checkin": None})
                return {"text": WRONG_PERSON[lang], "text_en": WRONG_PERSON["en"], "lang": lang}
            if self.rng.random() < p.get("unclear_rate", 0):
                return {"text": UNCLEAR[lang], "text_en": UNCLEAR["en"], "lang": lang}
        if asked == "ask_time":
            tp, tp_en = time_phrase(lang, self._time, self.now)
            return {"text": TIME_ONLY[lang].format(time=tp), "text_en": TIME_ONLY["en"].format(time=tp_en), "lang": lang}
        i = self.rng.randrange(len(REASON_PHRASES[self._reason][lang]))
        text, text_en = REASON_PHRASES[self._reason][lang][i], REASON_EN[self._reason][i]
        if "{time}" in text:
            if self.rng.random() < 0.65:  # sometimes they say a time, sometimes the agent must ask
                tp, tp_en = time_phrase(lang, self._time, self.now)
                text, text_en = text.format(time=tp), text_en.format(time=tp_en)
            else:
                text = text.replace("{time} तक ", "").replace(" {time}", "").replace("{time} ", "").replace("{time}", "")
                text_en = text_en.replace(" {time}", "").replace("{time} ", "")
        if self.truth.get("needs_help"):
            text, text_en = text + HELP[lang], text_en + HELP_EN
        return {"text": text, "text_en": text_en, "lang": lang}
