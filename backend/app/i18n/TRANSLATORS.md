# Translator guide

This guide is for people who write the texts of a new language. It lists every text
the patient pages and the WhatsApp messages use, where each one appears, which ones
need extra care, and how long a button text may be.

Staff screens stay in English. Only what a patient reads is translated.

## How the files work

* One folder per language: `backend/app/i18n/locales/<code>/`, with five files:
  `screener.json`, `booking.json`, `whatsapp.json`, `report.json`, `pdf.json`.
* A file is a flat list: `"key": "text"`. Do not change a key. Translate only the text.
* Keep every `{placeholder}` exactly as written, with the same spelling. You may move it
  inside the sentence. Do not add a placeholder that the English text does not have.
* A key you leave out shows the English text for that key. A blank text is not allowed.
* Plural texts: a key that ends in `.other` in English may also be written with the
  endings `.zero`, `.one`, `.two`, `.few`, `.many`, `.other`, as your language needs
  (Russian: `.one`, `.few`, `.many`, `.other`; Arabic: all six). `.other` should always be
  present. The number is available as `{count}` (or the placeholder named in English).
* Write the language name in the registry (`backend/app/i18n/registry.json`) in the
  language itself. `live` stays `false` until the founders approve the language.
* Use plain, calm, simple words. Never write "risky", "danger", "warning", "fatal",
  "denied" or "expired" (or their meaning in a harsh form). No error codes.

## Care keys (sensitive)

Texts marked **Sensitive** need a trained reviewer, not only a translator:

* **support / emergency**: help lines and what to do in an emergency. Use the numbers the
  clinic gives you. Do not shorten or soften.
* **consent**: the consent text itself is not in these files. It is in
  `backend/app/screening/consent.py`, one complete text per language (English and the 17
  others, approved by Onkar on 19 Dec 2026, S-D-043). A new language writes its full
  text there, checked by a back-translation (below). A language without a complete
  consent text shows the whole consent block in English with a notice.
* **PHQ-9 / GAD-7 questions and answers**: use only the official published translation.
  Without it the whole questionnaire is shown in English with a notice.
* Hindi (`hi`) has the official PHQ-9 / GAD-7 translation (docs/screening/Decisions.md,
  S-D-042). The other languages show the questionnaires in English with a notice until an
  official translation is added.
* **How a translation is checked** (no native reader needed, S-D-043): translate; then, in a
  separate pass, translate back to English without looking at the source; compare sentence
  by sentence and fix every difference in meaning. Take most care with: who can see the
  answers, voluntary, withdraw, emergency, 112.
* **score**: the sentence a patient reads about a score band. No diagnosis, no judgement.

## Length limits

* Buttons and tags: at most 24 characters (shorter is better; the phone screen is 390 px wide).
* Titles: at most 60 characters.
* Everything else: keep to about the length of the English text, plus a third.

## Adding a language: steps

1. Add the language to `backend/app/i18n/registry.json` (code, own name, English name,
   `ltr` or `rtl`, date locale, `"live": false`).
2. Create `backend/app/i18n/locales/<code>/` with the five JSON files. Only keys of this
   guide, same placeholders.
3. Run `pytest tests/test_i18n_files.py`. It checks every file.
4. Open a patient page on staging with the language. Check a phone-size screen.
5. After approval, set `"live": true`. No other change is needed.

## Keys

Format: `key`: where it appears. English text in quotes. A star (button) marks the length
limit for buttons.


### Screener pages (`screener.json`)

* `lang.label`: Screen-reader name of the language menu (not seen on screen). English: "Language"
* `shell.private`: Top bar of every patient page. English: "Private"
* `shell.yourClinic`: Top bar of every patient page. English: "Your clinic"
* `loading.questions`: Shown while a patient page is loading. English: "Loading your questions"
* `loading.page`: Shown while a patient page is loading. English: "Loading"
* `action.tryAgain`: Button on an error screen. (button, max 24 characters) English: "Try again"
* `block.english`: Notice above a block (consent, PHQ-9, GAD-7) that is shown in English only. (**Sensitive**) English: "This part is not available in your language yet, so it is shown in English."
* `err.LINK_NOT_FOUND.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "This link is not valid"
* `err.LINK_NOT_FOUND.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Please check that you opened the full link, or ask the clinic for a new one."
* `err.LINK_EXPIRED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "This link is no longer active"
* `err.LINK_EXPIRED.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "You can ask the clinic for a new one."
* `err.LINK_CANCELLED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "This link is no longer active"
* `err.LINK_CANCELLED.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "You can ask the clinic for a new one."
* `err.ALREADY_COMPLETED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Your answers have been received. Thank you."
* `err.ALREADY_ANSWERED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "You have already answered"
* `err.ALREADY_ANSWERED.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Thank you. If you want to change your answer, please contact your healthcare provider."
* `err.SCREENING_UNAVAILABLE.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "This screening is not available right now"
* `err.SCREENING_UNAVAILABLE.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Please contact your clinic."
* `err.RATE_LIMITED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Please wait a moment"
* `err.RATE_LIMITED.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "There have been too many attempts from this connection. Please try again in a few minutes."
* `err.NETWORK.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "We could not connect"
* `err.NETWORK.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Please check your internet connection and try again. Any answers already sent are saved."
* `err.fallback.title`: Error screen for anything unexpected. English: "Something went wrong"
* `err.fallback.body`: Error screen for anything unexpected. English: "Please try again. If this keeps happening, your clinic can help."
* `err.CONSENT_TEXT_CHANGED.title`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "The text has been updated"
* `err.CONSENT_TEXT_CHANGED.body`: Error screen of a patient link (link not valid, ended, already answered, busy, offline, text changed). English: "Please reload this page and read it again."
* `stopped.sentTitle`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "Your request has been sent"
* `stopped.sentBody`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "The clinic will look at it soon. Once they approve it, this same link will work for ano..."
* `stopped.title`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "This link is no longer active"
* `stopped.body`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "You can ask the clinic for a new one."
* `stopped.wait`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "Please wait a few minutes, then try again."
* `stopped.failed`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. English: "We could not send your request. Please check your internet connection and try again."
* `stopped.check`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. (button, max 24 characters) English: "Check again"
* `stopped.ask`: Screen shown when a link is no longer active; patient can ask the clinic to send it again. (button, max 24 characters) English: "Ask for a new link"
* `support.message`: Support card: after the last answer (every patient), and from the screen after a question 9 answer of 1 or more; also on the report page. Clinic phone known. (**Sensitive**) English: "Support is always available to you. For any question, or if you do not feel well, please contact your healthcare provider at {clinic}, {phone}. If you would like to talk to someone at any time, Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112."
* `support.messageNoPhone`: The same message when the clinic has no phone. Write the whole sentence again, so the grammar is right without the phone. (**Sensitive**) English: "Support is always available to you. For any question, or if you do not feel well, please contact your healthcare provider at {clinic}. If you would like to talk to someone at any time, Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112."
* `support.callClinic`: Support card button that calls the clinic. (**Sensitive**; button, max 24 characters) English: "Call your clinic"
* `support.call`: Support card button that calls the helpline. (**Sensitive**; button, max 24 characters) English: "Call 14416"
* `support.call112`: Support card button that calls the emergency number. (**Sensitive**; button, max 24 characters) English: "Call 112"
* `footer.privacy`: Footer of the questionnaire pages (privacy, how to stop). (**Sensitive**) English: "Only the authorised team at your clinic can see your answers. This link works until {date}."
* `footer.withdraw`: Footer of the questionnaire pages (privacy, how to stop). English: "Withdraw my consent"
* `withdraw.title`: Screens where the patient stops sharing answers. (**Sensitive**) English: "Withdraw your consent?"
* `withdraw.body`: Screens where the patient stops sharing answers. (**Sensitive**) English: "You will not be sent these questionnaires again. Answers you have already submitted sta..."
* `withdraw.keep`: Screens where the patient stops sharing answers. (**Sensitive**; button, max 24 characters) English: "Keep going"
* `withdraw.confirm`: Screens where the patient stops sharing answers. (**Sensitive**; button, max 24 characters) English: "Withdraw"
* `withdrawn.title`: Screens where the patient stops sharing answers. (**Sensitive**) English: "Your consent has been withdrawn"
* `withdrawn.body`: Screens where the patient stops sharing answers. (**Sensitive**) English: "You will not be sent these questionnaires again. You can still talk to your healthcare ..."
* `done.title`: Thank-you screen after the last answer. English: "Thank you"
* `done.body`: Thank-you screen after the last answer. English: "Thank you for completing this screening. Your answers have been securely shared with yo..."
* `consent.agree`: Buttons and tick box under the consent text (the consent text itself is not in these files). (**Sensitive**; button, max 24 characters) English: "I have read this and I agree to answer the questions."
* `consent.continue`: Buttons and tick box under the consent text (the consent text itself is not in these files). (**Sensitive**; button, max 24 characters) English: "Continue"
* `consent.decline`: Buttons and tick box under the consent text (the consent text itself is not in these files). (**Sensitive**; button, max 24 characters) English: "I don't want to take part"
* `intro.part`: First screen of a questionnaire. English: "Part {n} of {total}"
* `intro.questions.other`: First screen of a questionnaire. English: "{count} short questions, about {minutes} minutes"
* `intro.noWrong`: First screen of a questionnaire. English: "There are no right or wrong answers"
* `intro.saved`: First screen of a questionnaire. English: "Each answer is saved as you go, so you can stop and come back with the same link while ..."
* `intro.noBack`: First screen of a questionnaire. English: "Once you move to the next question, you can't go back and change an answer"
* `intro.start`: First screen of a questionnaire. (button, max 24 characters) English: "Start"
* `phq9.title`: Name and one-line description of a questionnaire. English: "How you have been feeling"
* `phq9.blurb`: Name and one-line description of a questionnaire. English: "Mood, energy, sleep and interest in things."
* `gad7.title`: Name and one-line description of a questionnaire. English: "Worry and nervousness"
* `gad7.blurb`: Name and one-line description of a questionnaire. English: "How often worry or tension has bothered you."
* `between.title`: Screen between two questionnaires. English: "Thank you, that part is done"
* `between.next.other`: Screen between two questionnaires. English: "Next: {title}. {count} questions, about {minutes} minutes."
* `between.continue`: Screen between two questionnaires. (button, max 24 characters) English: "Continue"
* `submit.title`: Last screen before answers are sent. English: "All questions answered"
* `submit.body`: Last screen before answers are sent. English: "Send your answers to your healthcare provider."
* `submit.failed`: Last screen before answers are sent. English: "We could not connect. Check your internet connection and press Send again."
* `submit.send`: Last screen before answers are sent. (button, max 24 characters) English: "Send answers"
* `question.of`: Question screens (progress and buttons). English: "Question {n} of {total}"
* `question.last`: Question screens (progress and buttons). English: "One last, optional question"
* `question.progress`: Question screens (progress and buttons). English: "Progress"
* `question.finish`: Question screens (progress and buttons). (button, max 24 characters) English: "Finish"
* `question.next`: Question screens (progress and buttons). (button, max 24 characters) English: "Next"
* `question.skip`: Question screens (progress and buttons). (button, max 24 characters) English: "Skip this question"
* `save.saving`: Small "saving" status under the question. English: "Saving…"
* `save.retrying`: Small "saving" status under the question. English: "Connection is slow, still saving…"
* `save.done`: Small "saving" status under the question. English: "All answers saved"
* `reconsent.title`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "Would you like to take part again?"
* `reconsent.intro`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "Earlier you chose not to answer these questions. Please read the information below and ..."
* `reconsent.agree`: Page where a patient says yes or no to taking part again. (**Sensitive**; button, max 24 characters) English: "I have read this and I agree to take part again."
* `reconsent.yes`: Page where a patient says yes or no to taking part again. (**Sensitive**; button, max 24 characters) English: "Yes, I agree"
* `reconsent.no`: Page where a patient says yes or no to taking part again. (**Sensitive**; button, max 24 characters) English: "No, thank you"
* `reconsent.footer`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "This link works until {date}."
* `reconsent.grantedTitle`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "Thank you, you are back in"
* `reconsent.grantedBody`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "Your healthcare provider can send you the short questionnaires again. You can withdraw ..."
* `reconsent.declinedTitle`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "Your choice is saved"
* `reconsent.declinedBody`: Page where a patient says yes or no to taking part again. (**Sensitive**) English: "You will not be sent these questionnaires. You can still talk to your healthcare provid..."

### Report page (`report.json`)

* `report.err.LINK_LOCKED.title`: Error screen of the report page. English: "This link is locked"
* `report.err.LINK_LOCKED.body`: Error screen of the report page. English: "For your privacy, the link was locked after several tries. Please ask your healthcare p..."
* `report.err.LINK_CANCELLED.title`: Error screen of the report page. English: "This link is no longer active"
* `report.err.LINK_CANCELLED.body`: Error screen of the report page. English: "Your healthcare provider has stopped sharing it. Please contact them if you need it again."
* `report.err.LINK_EXPIRED.title`: Error screen of the report page. English: "This link is no longer active"
* `report.err.LINK_EXPIRED.body`: Error screen of the report page. English: "You can ask the clinic to share your report again."
* `report.verifyTitle`: Report page: asks for the year of birth before opening. English: "Your report from {clinic}"
* `report.verifyBody`: Report page: asks for the year of birth before opening. English: "For your privacy, please enter your year of birth to open it."
* `report.yearLabel`: Report page: asks for the year of birth before opening. English: "Year of birth"
* `report.yearPlaceholder`: Report page: asks for the year of birth before opening. English: "e.g. 1985"
* `report.wrongYear.one`: Report page: asks for the year of birth before opening. English: "That year does not match our records. {n} try left."
* `report.wrongYear.other`: Report page: asks for the year of birth before opening. English: "That year does not match our records. {n} tries left."
* `report.open`: Report page: asks for the year of birth before opening. (button, max 24 characters) English: "Open my report"
* `report.title`: Report page the patient opens from WhatsApp. English: "Your care notes"
* `report.sharedBy`: Report page the patient opens from WhatsApp. English: "Shared by {name} on {date}"
* `report.defaultProvider`: Report page the patient opens from WhatsApp. English: "your healthcare provider"
* `report.fromProvider`: Report page the patient opens from WhatsApp. English: "From your healthcare provider"
* `report.summaryTitle`: Report page the patient opens from WhatsApp. English: "Your screening summary"
* `report.score`: Report page the patient opens from WhatsApp. (**Sensitive**) English: "{name} score: {score} out of {max}"
* `report.discussed`: Report page the patient opens from WhatsApp. English: "Discussed with your healthcare provider on {date}."
* `report.resourcesTitle`: Report page the patient opens from WhatsApp. English: "Your prescribed resources"
* `report.call`: Report page the patient opens from WhatsApp. (**Sensitive**; button, max 24 characters) English: "Call {label}"
* `report.linkEnglish`: Report page the patient opens from WhatsApp. English: "This link opens a page in English."
* `report.footer`: Report page the patient opens from WhatsApp. English: "Screening aid only, not a diagnosis."
* `report.activities`: Report page, below the support message. English: "Try these simple activities to relax and rebuild your focus: slow, deep breathing; a few minutes of mindfulness; noticing your thoughts and feelings without judging them"
* `phrase.phq9.0`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Within the typical range."
* `phrase.phq9.1`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Mild indicators of low mood or tiredness."
* `phrase.phq9.2`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Elevated indicators of low mood or tiredness."
* `phrase.gad7.0`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Within the typical range."
* `phrase.gad7.1`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Mild indicators of worry or tension."
* `phrase.gad7.2`: Plain sentence for a score band on the report page. Sensitive: score. (**Sensitive**) English: "Elevated indicators of worry or tension."
* `resource.tele_manas.title`: Self-help resource card on the report page. (**Sensitive**) English: "Tele-MANAS mental health helpline"
* `resource.tele_manas.description`: Self-help resource card on the report page. (**Sensitive**) English: "Free, confidential support from the Government of India, 24 hours a day, in many Indian..."
* `resource.sleep_hygiene.title`: Self-help resource card on the report page. English: "Guide to sleep hygiene"
* `resource.sleep_hygiene.description`: Self-help resource card on the report page. English: "Simple habits for falling asleep faster and sleeping better."
* `resource.muscle_relaxation.title`: Self-help resource card on the report page. English: "Progressive muscle relaxation"
* `resource.muscle_relaxation.description`: Self-help resource card on the report page. English: "Tense and release each muscle group in turn to ease physical tension."
* `resource.pain_stress.title`: Self-help resource card on the report page. English: "Understanding the pain-stress connection"
* `resource.pain_stress.description`: Self-help resource card on the report page. English: "A short animation by pain scientist Lorimer Moseley on how persistent pain works."
* `resource.breathing.title`: Self-help resource card on the report page. English: "Breathing exercise for stress"
* `resource.breathing.description`: Self-help resource card on the report page. English: "A calming breathing exercise you can do sitting, standing or lying down."

### WhatsApp messages (`whatsapp.json`)

* `wa.hi`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "Hi {firstName},"
* `wa.there`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "there"
* `wa.link`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "Please open this link: {url}"
* `wa.screener.intro.other`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "{clinic} has shared a few short questions about how you have been feeling lately. It ta..."
* `wa.screener.expiry`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "The link works for 24 hours, until {expires}. Your answers are seen only by your health..."
* `wa.reconsent.intro`: Message the clinic sends on WhatsApp (opens with the text ready to send). (**Sensitive**) English: "Earlier you chose not to answer {clinic}'s short wellbeing questions. If you would like..."
* `wa.expiry`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "The link works until {expires}."
* `wa.report.intro`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "Your healthcare provider at {clinic} has shared your recent wellness screening report a..."
* `wa.report.birthYear`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "For your privacy, the page will ask for your year of birth."
* `wa.reopened.intro`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "The link {clinic} sent you for your questions is working again."
* `wa.reopened.body`: Message the clinic sends on WhatsApp (opens with the text ready to send). English: "Please open the same link from our earlier message. It works until {expires}."
* `wa.hiNoName`: Posture report message when the patient's name is not known. English: "Hi,"
* `wa.rx.hello`: Prescription message, first line. English: "Hello {name},"
* `wa.patientId`: Prescription and posture message, patient ID line. English: "Patient ID: {id}"
* `wa.rx.body`: Prescription message. English: "Your home exercise programme from {clinic} is attached as a PDF. Please follow the sets an..."
* `wa.pos.body`: Posture report message, no clinic or date known. English: "Your posture assessment report is attached as a PDF."
* `wa.pos.bodyClinic`: Posture report message with the clinic name. English: "Your posture assessment report from {clinic} is attached as a PDF."
* `wa.pos.bodyDate`: Posture report message with the report date. English: "Your posture assessment report dated {date} is attached as a PDF."
* `wa.pos.bodyClinicDate`: Posture report message with clinic name and date. English: "Your posture assessment report from {clinic} dated {date} is attached as a PDF."
* `wa.pos.closing`: Posture report message, last line. English: "Please go through it and bring any questions to your next session."
* `wa.fallback.clinic`: Used in the prescription message when the clinic has no name. English: "your clinic"
* `wa.fallback.patient`: Used in the prescription message when the patient has no name. English: "Patient"

### PDF documents (`pdf.json`)

The exercise prescription and the posture report are written in the patient's language. All numbers, dates and phone numbers stay in digits 0-9 in every language. Only the fixed labels are here; exercise names, descriptions and clinic notes stay as the clinic wrote them.

* `rx.title`: Exercise prescription PDF. English: "Home Exercise Programme"
* `rx.guidance`: Exercise prescription PDF. English: "Therapist guidance"
* `rx.safety`: Exercise prescription PDF. English: "Safety"
* `rx.sets`: Exercise prescription PDF. English: "Sets"
* `rx.reps`: Exercise prescription PDF. English: "Reps"
* `rx.hold`: Exercise prescription PDF. English: "Hold"
* `rx.frequency`: Exercise prescription PDF. English: "Frequency"
* `rx.note`: Exercise prescription PDF. English: "Therapist note"
* `rx.noImage`: Exercise prescription PDF. English: "Image not available"
* `rx.caregiver`: Exercise prescription PDF. English: "Caregiver-assisted"
* `rx.side.left`: Label on the exercise prescription PDF. English: "Left side"
* `rx.side.right`: Label on the exercise prescription PDF. English: "Right side"
* `rx.clinicPhotos`: Exercise prescription PDF. English: "Clinic photos for {exercise}"
* `rx.angle.front`: Label on the exercise prescription PDF. English: "Front"
* `rx.angle.side`: Label on the exercise prescription PDF. English: "Side"
* `rx.holdSeconds`: Hold time in the exercise table of the prescription PDF; write the unit after {seconds}, keep the number as digits 0-9. English: "{seconds} s"
* `rx.safety.1`: Closing safety points of the exercise prescription PDF. (**Sensitive**) English: "Prepared for {patient} only; please do not share."
* `rx.safety.2`: Closing safety points of the exercise prescription PDF. (**Sensitive**) English: "Breathe normally and do not hold your breath."
* `rx.safety.3`: Closing safety points of the exercise prescription PDF. (**Sensitive**) English: "Stop and contact your physiotherapist if you feel sharp or increasing pain, pain spreading..."
* `rx.safety.4`: Closing safety points of the exercise prescription PDF. (**Sensitive**) English: "For chest pain or breathlessness, stop exercising and go to the nearest emergency departme..."
* `rx.patientFallback`: Exercise prescription PDF. English: "the patient"
* `pos.title`: Posture report PDF. English: "Posture Screening Report"
* `pos.scope`: Posture report PDF. English: "Screening scope: photo-based screening of standing posture only. It does not measure pain,..."
* `pos.plane.side`: Posture report PDF. English: "Sagittal (Side) Plane"
* `pos.plane.front`: Posture report PDF. English: "Coronal (Front) Plane"
* `pos.plane.back`: Posture report PDF. English: "Posterior (Back) Plane"
* `pos.col.parameter`: Column heading of the measurement table in the posture report PDF (a narrow column: keep it short). English: "Parameter"
* `pos.col.value`: Column heading of the measurement table in the posture report PDF (a narrow column: keep it short). English: "Value"
* `pos.col.range`: Column heading of the measurement table in the posture report PDF (a narrow column: keep it short). English: "Normal range"
* `pos.col.finding`: Column heading of the measurement table in the posture report PDF (a narrow column: keep it short). English: "Finding"
* `pos.summary`: Posture report PDF. English: "Summary"
* `pos.photograph`: Posture report PDF. English: "Photograph"
* `pos.source.camera`: Posture report PDF. English: "Guided camera capture"
* `pos.source.upload`: Posture report PDF. English: "Uploaded photo"
* `pos.source.cameraLevelled`: Posture report PDF. English: "Guided camera capture, levelled by {degrees}°"
* `pos.source.cameraNoTilt`: Posture report PDF. English: "Guided camera capture, tilt not measured"
* `pos.uploadNote`: Posture report PDF. English: "Views marked “Uploaded photo” were measured the same way as a guided capture, but without..."
* `pos.noMeasurements`: Posture report PDF. English: "No measurements available for this view."
* `pos.imageUnavailable`: Posture report PDF. English: "Annotated image unavailable"
* `pos.signature.title`: Posture report PDF. English: "Biomechanical Signature"
* `pos.signature.key`: Posture report PDF. English: "Each axis is one measurement. A point sits on the ring of its grade, normal at the centre..."
* `pos.region.none`: Posture report PDF. English: "No parameter"
* `pos.region.review`: Posture report PDF. English: "Under review"
* `pos.region.notMeasured`: Posture report PDF. English: "Not measured"
* `pos.sev.none`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "NORMAL"
* `pos.sev.mild`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "MILD DEVIATION"
* `pos.sev.moderate`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "MODERATE DEVIATION"
* `pos.sev.severe`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "SEVERE DEVIATION"
* `pos.sev.insufficient_data`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "INSUFFICIENT DATA – RETAKE PHOTO"
* `pos.sev.not_available`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "PATIENT HEIGHT REQUIRED"
* `pos.sev.under_review`: Grade label of a measurement in the posture report PDF (capital letters in languages that have them). English: "UNDER REVIEW"
* `pos.disclaimer.title`: Posture report PDF. English: "Disclaimer"
* `pos.disclaimer.body`: Disclaimer at the end of the posture report PDF; the founders' approved wording, translate it word for word. (**Sensitive**) English: "This screening report is generated from 2D photographs using automated landmark tracking...."
* `pos.sideNote`: Posture report PDF. English: "Left and right refer to the patient's own sides."
* `pos.version`: Posture report PDF. English: "Analysis version {version}. Values and grades are only comparable with reports carrying th..."
* `pos.screenedBy`: Posture report PDF. English: "Screened by: {names}"
* `pos.height`: Posture report PDF. English: "Height"
* `pos.heightCm`: Patient height in the posture report PDF; keep {value} as digits 0-9. English: "{value} cm"
* `pos.sources.heading`: Posture report PDF. English: "Normal ranges: basis and sources"
* `pos.sources.note`: Posture report PDF. English: "Normal range is the band the AV screening grade treats as Normal. It is a screening range,..."

### Patient form (`booking.json`)

* `title`: Top of the patient form page. English: "Book a visit"
* `loading`: Top of the patient form page. English: "Loading…"
* `unavailable`: Top of the patient form page. English: "This form is not available right now."
* `loadFailed`: Top of the patient form page. English: "We could not load this page. Please try again in a moment."
* `tryAgain`: Top of the patient form page. (button, max 24 characters) English: "Try again"
* `intro`: Top of the patient form page. English: "Fill in your details. Fields marked * are needed."
* `fields.aboutSection`: Label, placeholder or hint of a field on the patient form. English: "About you"
* `fields.contactSection`: Label, placeholder or hint of a field on the patient form. English: "Contact"
* `fields.firstName`: Label, placeholder or hint of a field on the patient form. English: "First name *"
* `fields.firstNamePlaceholder`: Label, placeholder or hint of a field on the patient form. English: "Rajesh"
* `fields.lastName`: Label, placeholder or hint of a field on the patient form. English: "Last name *"
* `fields.lastNamePlaceholder`: Label, placeholder or hint of a field on the patient form. English: "Kumar"
* `fields.nameHint`: Label, placeholder or hint of a field on the patient form. English: "Please write your name in English letters."
* `fields.age`: Label, placeholder or hint of a field on the patient form. English: "Age (years)"
* `fields.agePlaceholder`: Label, placeholder or hint of a field on the patient form. English: "e.g. 42"
* `fields.dob`: Label, placeholder or hint of a field on the patient form. English: "Date of birth"
* `fields.ageHint`: Label, placeholder or hint of a field on the patient form. English: "Enter your age or your date of birth. At least one is needed."
* `fields.ageDobMissing`: Label, placeholder or hint of a field on the patient form. English: "Enter your age or your date of birth"
* `fields.gender`: Label, placeholder or hint of a field on the patient form. English: "Gender"
* `fields.genderNone`: Label, placeholder or hint of a field on the patient form. English: "Prefer not to say"
* `fields.male`: Label, placeholder or hint of a field on the patient form. English: "Male"
* `fields.female`: Label, placeholder or hint of a field on the patient form. English: "Female"
* `fields.otherGender`: Label, placeholder or hint of a field on the patient form. English: "Other"
* `fields.complaint`: Label, placeholder or hint of a field on the patient form. English: "What is troubling you? *"
* `fields.complaintPlaceholder`: Label, placeholder or hint of a field on the patient form. English: "e.g. Lower back pain while sitting for long"
* `fields.phone`: Label, placeholder or hint of a field on the patient form. English: "Phone number *"
* `fields.referralLabel`: Label, placeholder or hint of a field on the patient form. English: "How did you hear about us?"
* `fields.referralChoose`: Label, placeholder or hint of a field on the patient form. (button, max 24 characters) English: "Choose one"
* `fields.referralOther`: Label, placeholder or hint of a field on the patient form. English: "Other"
* `fields.referralOtherLabel`: Label, placeholder or hint of a field on the patient form. English: "Where you heard about us"
* `fields.referralOtherPlaceholder`: Label, placeholder or hint of a field on the patient form. English: "Tell us where you heard about us"
* `fields.phoneInput.countryCode`: Phone number field. English: "Country code"
* `fields.phoneInput.number`: Phone number field. English: "Phone number"
* `fields.phoneInput.otherCountry`: Phone number field. English: "Other"
* `fields.phoneInput.valid`: Phone number field. English: "Phone number looks right"
* `fields.phoneInput.invalid`: Phone number field. English: "Please enter a valid phone number."
* `fields.errors.first_name_required`: Message under a field that was filled in wrongly. English: "Please enter your first name"
* `fields.errors.last_name_required`: Message under a field that was filled in wrongly. English: "Please enter your last name"
* `fields.errors.name_not_english`: Message under a field that was filled in wrongly. English: "Please write your name in English letters"
* `fields.errors.complaint_required`: Message under a field that was filled in wrongly. English: "Please tell us what is troubling you"
* `fields.errors.age_invalid`: Message under a field that was filled in wrongly. English: "Age must be a whole number from 0 to 130"
* `fields.errors.age_dob_mismatch`: Message under a field that was filled in wrongly. English: "Age and date of birth do not match."
* `fields.errors.age_or_dob_missing`: Message under a field that was filled in wrongly. English: "Enter your age or your date of birth"
* `fields.errors.dob_enter_valid`: Message under a field that was filled in wrongly. English: "Enter a valid date of birth."
* `fields.errors.dob_future`: Message under a field that was filled in wrongly. English: "Date of birth cannot be in the future."
* `fields.errors.dob_not_valid`: Message under a field that was filled in wrongly. English: "Please check the date of birth."
* `fields.errors.phone_invalid`: Message under a field that was filled in wrongly. English: "Please enter a valid phone number."
* `documents.title`: Optional document upload on the patient form. English: "Documents (optional)"
* `documents.help`: Optional document upload on the patient form. English: "Photos or PDF, up to 10 MB each, at most 5 files."
* `documents.add`: Optional document upload on the patient form. (button, max 24 characters) English: "Add reports or photos"
* `documents.addAnother`: Optional document upload on the patient form. (button, max 24 characters) English: "Add another document"
* `documents.takeOut`: Optional document upload on the patient form. (button, max 24 characters) English: "Remove"
* `documents.takeOutLabel.other`: Optional document upload on the patient form. English: "Remove {name}"
* `documents.categoryFor.other`: Optional document upload on the patient form. English: "Type of {name}"
* `documents.tooMany.other`: Optional document upload on the patient form. English: "You can add up to {max} files."
* `documents.unsupported.other`: Optional document upload on the patient form. English: "{name} is not a photo or PDF."
* `documents.empty.other`: Optional document upload on the patient form. English: "{name} is empty. Please choose another file."
* `categories.medical_report`: Type of an uploaded document. English: "Medical report"
* `categories.x_ray_scan`: Type of an uploaded document. English: "X-ray or scan"
* `categories.lab_result`: Type of an uploaded document. English: "Lab test"
* `categories.prescription`: Type of an uploaded document. English: "Previous prescription"
* `categories.id_proof`: Type of an uploaded document. English: "ID proof"
* `visitSection`: Preferred visit time on the patient form. English: "Preferred visit time (optional)"
* `visitHelp`: Preferred visit time on the patient form. English: "Leave this empty if you would like the clinic to contact you."
* `preferredDate`: Preferred visit time on the patient form. English: "Preferred date"
* `preferredTime`: Preferred visit time on the patient form. English: "Preferred time"
* `anyTime`: Preferred visit time on the patient form. English: "Any time"
* `clock.title`: Clock used to choose a time. English: "Choose a time"
* `clock.hint`: Clock used to choose a time. English: "Touch the clock, or type the time."
* `clock.hour`: Clock used to choose a time. English: "Hour"
* `clock.minute`: Clock used to choose a time. English: "Minute"
* `clock.am`: Clock used to choose a time. (button, max 24 characters) English: "AM"
* `clock.pm`: Clock used to choose a time. (button, max 24 characters) English: "PM"
* `clock.hourOption.other`: Clock used to choose a time. English: "{hour} o'clock"
* `clock.minuteOption.other`: Clock used to choose a time. English: "{minute} minutes"
* `clock.set`: Clock used to choose a time. (button, max 24 characters) English: "Set time"
* `clock.cancel`: Clock used to choose a time. (button, max 24 characters) English: "Cancel"
* `consent`: Tick box and its message at the end of the patient form. Sensitive: consent. (**Sensitive**) English: "I agree that the clinic can use these details for my care."
* `consentMissing`: Tick box and its message at the end of the patient form. Sensitive: consent. (**Sensitive**) English: "Please tick this box to send the form."
* `submit`: Send button and what is shown while sending. (button, max 24 characters) English: "Send to clinic"
* `sending`: Send button and what is shown while sending. English: "Sending…"
* `checkFields`: Send button and what is shown while sending. English: "Please check the highlighted fields."
* `securityCheck`: Send button and what is shown while sending. English: "Please complete the security check."
* `thankYou`: Screen after the form was sent. English: "Thank you"
* `successWithDate`: Screen after the form was sent. English: "The clinic will confirm your visit."
* `successNoDate`: Screen after the form was sent. English: "The clinic will contact you to fix a time."
* `sendAnother`: Screen after the form was sent. (button, max 24 characters) English: "Fill the form for another person"
* `errors.tooMany`: Message when sending the form fails. English: "We have received many forms just now. Please wait a few minutes and try again."
* `errors.tooLarge`: Message when sending the form fails. English: "The files are too large. Please add smaller files."
* `errors.badFile`: Message when sending the form fails. English: "Please choose a photo or a PDF file."
* `errors.storage`: Message when sending the form fails. English: "We could not save your documents. Please try again."
* `errors.details`: Message when sending the form fails. English: "Please check your details and try again."
* `errors.generic`: Message when sending the form fails. English: "We could not send the form. Please try again."
* `documents.tooLarge.other`: Optional document upload on the patient form. English: "{name} is larger than 10 MB."
* `fields.referralOptions.google_search`: Choice in the "How did you hear about us?" list. English: "Google search"
* `fields.referralOptions.ai_search`: Choice in the "How did you hear about us?" list. English: "AI search (ChatGPT, Gemini etc.)"
* `fields.referralOptions.walk_in`: Choice in the "How did you hear about us?" list. English: "Walk-in"
* `fields.referralOptions.friend_or_family`: Choice in the "How did you hear about us?" list. English: "Friend or family"
* `fields.referralOptions.doctor_referral`: Choice in the "How did you hear about us?" list. English: "Doctor referral"
* `fields.referralOptions.previous_treatment`: Choice in the "How did you hear about us?" list. English: "Previous treatment"
* `fields.referralOptions.practo_justdial`: Choice in the "How did you hear about us?" list. English: "Practo / Justdial / other app"
* `fields.referralOptions.social_media`: Choice in the "How did you hear about us?" list. English: "Social media"
* `languageLabel`: Screen-reader name of the language menu. English: "Language"
