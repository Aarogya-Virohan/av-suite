"""Patient consent text for Tool 03 (SRS 4.2.1).

The backend owns the text so every consent record points to the exact
wording the patient saw. Change the wording -> bump CONSENT_TEXT_VERSION,
and patients are asked again on their next link.

Status: approved by the founders for pilot clinics (F6 = 6B, S-D-016). A
legal check under the DPDP Act is required before a wider launch (P-15).
The wording below is theirs, word for word, except that "Administrative
staff" became "Front desk staff" (9 Dec 2026, version pilot2): an admin now
sees answers by default, front desk never does.
"""

from app.i18n import offered_codes

CONSENT_TEXT_VERSION = "2026-12-09.pilot2"

CONSENT_TITLE = "Before you start"

CONSENT_PARAGRAPHS: tuple[str, ...] = (
    "Your healthcare provider has asked you to answer a few short questions "
    "about how you have been feeling lately. Stress, worry, and low mood can "
    "affect your physical health and recovery, so this helps them better plan "
    "your care.",
    "What we collect: Your answers to these questions and the date you "
    "answered them.",
    "How it is used: Your answers are scored automatically and securely shown "
    "to your healthcare provider as part of your treatment record. This is a "
    "screening check to help guide your care, not a medical diagnosis.",
    "Who can see it: Only your treating healthcare provider and you. "
    "Front desk staff cannot see your answers or scores. Your information "
    "is never shared with anyone outside your provider's practice without "
    "your explicit permission.",
    "Your choice: Your participation is completely voluntary. You can stop at "
    "any time, and you can easily withdraw your consent directly from this "
    "page. If you withdraw, no new questionnaires will be sent to you. You can "
    "also ask your healthcare provider to delete your past answers from their "
    "system at any time.",
)


# ---------------------------------------------------------------------------
# Languages
#
# English is the text the founders approved. Another language is filled in
# only with a text they have approved word for word; until then its entry is
# empty and the patient reads the English text (the page says so in the
# patient's language). A language is never half filled: all paragraphs and
# the title must be there, or the whole entry counts as empty.
#
# The stored text_version tells which wording the patient saw:
#   English -> CONSENT_TEXT_VERSION, exactly as before (nobody is asked again)
#   other   -> "<CONSENT_TEXT_VERSION>-<code>", for example "2026-12-09.pilot2-hi"
# A consent given on either wording counts for both.
# ---------------------------------------------------------------------------
from dataclasses import dataclass


@dataclass(frozen=True)
class ConsentText:
    title: str
    paragraphs: tuple[str, ...]

    def is_complete(self) -> bool:
        return (
            bool(self.title.strip())
            and len(self.paragraphs) == len(CONSENT_PARAGRAPHS)
            and all(p.strip() for p in self.paragraphs)
        )


# Approved wording per language code: English, and Hindi (approved by the
# founders, confirmed by Onkar on 18 Dec 2026; S-D-042). A language is added
# here, word for word, only after the founders approve it; the code must also
# be in the registry (app/i18n/registry.json) to be offered.
CONSENT_TEXTS: dict[str, ConsentText] = {
    "en": ConsentText(CONSENT_TITLE, CONSENT_PARAGRAPHS),
    "hi": ConsentText(
        "शुरू करने से पहले",
        (
            "आपके फ़िज़ियोथेरेपिस्ट ने आपसे कुछ छोटे सवालों के जवाब माँगे हैं। "
            "ये सवाल इस बारे में हैं कि इन दिनों आपको कैसा लग रहा है। तनाव, "
            "चिंता और उदासी का असर शरीर की सेहत और ठीक होने पर भी पड़ सकता है। "
            "आपके जवाबों से उन्हें आपके इलाज की बेहतर योजना बनाने में मदद "
            "मिलेगी।",
            "हम क्या जानकारी लेते हैं: इन सवालों के आपके जवाब और जवाब देने की "
            "तारीख।",
            "इसका इस्तेमाल कैसे होता है: आपके जवाबों का स्कोर अपने आप बनता है "
            "और सुरक्षित तरीके से आपके फ़िज़ियोथेरेपिस्ट को आपके इलाज के "
            "रिकॉर्ड में दिखता है। यह सिर्फ़ शुरुआती जाँच है, जिससे इलाज में "
            "मदद मिलती है। इससे किसी बीमारी का पता नहीं चलता।",
            "इसे कौन देख सकता है: सिर्फ़ आपका इलाज करने वाले फ़िज़ियोथेरेपिस्ट "
            "और आप। फ्रंट डेस्क का स्टाफ आपके जवाब या स्कोर नहीं देख सकता। आपकी "
            "साफ़ अनुमति के बिना यह जानकारी क्लिनिक से बाहर किसी को नहीं दी "
            "जाती।",
            "आपकी मर्ज़ी: जवाब देना पूरी तरह आपकी मर्ज़ी है। आप कभी भी रुक सकते "
            "हैं और इसी पेज से अपनी सहमति वापस ले सकते हैं। सहमति वापस लेने पर "
            "आपको नए सवाल नहीं भेजे जाएँगे। आप अपने फ़िज़ियोथेरेपिस्ट से अपने "
            "पुराने जवाब हटाने के लिए भी कभी भी कह सकते हैं।",
        ),
    ),
}


def version_for(lang: str) -> str:
    return CONSENT_TEXT_VERSION if lang == "en" else f"{CONSENT_TEXT_VERSION}-{lang}"


def available_languages() -> tuple[str, ...]:
    """Languages whose consent text is complete. English is always first."""
    return tuple(code for code, text in CONSENT_TEXTS.items() if text.is_complete())


def allowed_versions() -> frozenset[str]:
    """Every text_version that may be recorded or counts as given consent."""
    return frozenset(version_for(code) for code in available_languages())


def consent_for(lang: str | None) -> tuple[str, str, ConsentText]:
    """(language served, text_version, text) for the language asked for.

    A language without an approved text is served in English.
    """
    code = (lang or "en").lower()
    if code in available_languages() and code in offered_codes():
        return code, version_for(code), CONSENT_TEXTS[code]
    return "en", CONSENT_TEXT_VERSION, CONSENT_TEXTS["en"]
