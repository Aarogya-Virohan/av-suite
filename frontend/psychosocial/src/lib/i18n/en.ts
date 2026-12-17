/*
 * Patient-facing English, word for word what the public pages showed before
 * languages were added. Other languages follow this list: ./hi.ts has the same
 * keys and may leave any of them out (the page then shows English for that key).
 *
 * {name} marks a value filled in by the page.
 */
export const en = {
  // --- page frame
  'lang.label': 'Language',
  'shell.private': 'Private',
  'shell.yourClinic': 'Your clinic',
  'loading.questions': 'Loading your questions',
  'loading.page': 'Loading',
  'action.tryAgain': 'Try again',
  // Shown in the patient's language above a block (a questionnaire or the consent text)
  // that has no text in that language yet and is shown whole in English.
  'block.english': 'This part is not available in your language yet, so it is shown in English.',

  // --- link and page errors (a patient never sees a technical message)
  'err.LINK_NOT_FOUND.title': 'This link is not valid',
  'err.LINK_NOT_FOUND.body': 'Please check that you opened the full link, or ask the clinic for a new one.',
  'err.LINK_EXPIRED.title': 'This link is no longer active',
  'err.LINK_EXPIRED.body': 'You can ask the clinic for a new one.',
  'err.LINK_CANCELLED.title': 'This link is no longer active',
  'err.LINK_CANCELLED.body': 'You can ask the clinic for a new one.',
  'err.ALREADY_COMPLETED.title': 'Your answers have been received. Thank you.',
  'err.ALREADY_COMPLETED.body': '',
  'err.ALREADY_ANSWERED.title': 'You have already answered',
  'err.ALREADY_ANSWERED.body': 'Thank you. If you want to change your answer, please contact your healthcare provider.',
  'err.SCREENING_UNAVAILABLE.title': 'This screening is not available right now',
  'err.SCREENING_UNAVAILABLE.body': 'Please contact your clinic.',
  'err.RATE_LIMITED.title': 'Please wait a moment',
  'err.RATE_LIMITED.body': 'There have been too many attempts from this connection. Please try again in a few minutes.',
  'err.NETWORK.title': 'We could not connect',
  'err.NETWORK.body': 'Please check your internet connection and try again. Any answers already sent are saved.',
  'err.fallback.title': 'Something went wrong',
  'err.fallback.body': 'Please try again. If this keeps happening, your clinic can help.',
  'err.CONSENT_TEXT_CHANGED.title': 'The text has been updated',
  'err.CONSENT_TEXT_CHANGED.body': 'Please reload this page and read it again.',
  'report.err.LINK_LOCKED.title': 'This link is locked',
  'report.err.LINK_LOCKED.body':
    'For your privacy, the link was locked after several tries. Please ask your healthcare provider to share it again.',
  'report.err.LINK_CANCELLED.title': 'This link is no longer active',
  'report.err.LINK_CANCELLED.body':
    'Your healthcare provider has stopped sharing it. Please contact them if you need it again.',
  'report.err.LINK_EXPIRED.title': 'This link is no longer active',
  'report.err.LINK_EXPIRED.body': 'You can ask the clinic to share your report again.',

  // --- link stopped: ask the clinic for a new one
  'stopped.sentTitle': 'Your request has been sent',
  'stopped.sentBody': 'The clinic will look at it soon. Once they approve it, this same link will work for another 24 hours.',
  'stopped.title': 'This link is no longer active',
  'stopped.body': 'You can ask the clinic for a new one.',
  'stopped.wait': 'Please wait a few minutes, then try again.',
  'stopped.failed': 'We could not send your request. Please check your internet connection and try again.',
  'stopped.check': 'Check again',
  'stopped.ask': 'Ask for a new link',

  // --- screener: around the questionnaire
  'support.title': "You don't have to face it alone",
  'support.body':
    "We noticed you might be going through a particularly tough time. Free, confidential support is available 24/7. Tele-MANAS is the Government of India's mental health helpline and speaks many Indian languages.",
  'support.call': 'Call 14416',
  'support.emergency': 'If you are in immediate danger, call {link}.',
  'footer.privacy': 'Only your healthcare provider sees your answers. This link works until {date}.',
  'footer.withdraw': 'Withdraw my consent',
  'withdraw.title': 'Withdraw your consent?',
  'withdraw.body':
    'You will not be sent these questionnaires again. Answers you have already submitted stay with your healthcare provider unless you ask them to delete them.',
  'withdraw.keep': 'Keep going',
  'withdraw.confirm': 'Withdraw',
  'withdrawn.title': 'Your consent has been withdrawn',
  'withdrawn.body':
    'You will not be sent these questionnaires again. You can still talk to your healthcare provider about how you are feeling at any time.',
  'done.title': 'Thank you',
  'done.body':
    'Thank you for completing this screening. Your answers have been securely shared with your healthcare provider, who will discuss them with you at your next appointment.',

  // --- screener: the consent card
  'consent.agree': 'I have read this and I agree to answer the questions.',
  'consent.continue': 'Continue',
  'consent.decline': "I don't want to take part",

  // --- screener: the questionnaire card (shown whole in one language)
  'intro.part': 'Part {n} of {total}',
  'intro.questions': '{count} short questions, about {minutes} minutes',
  'intro.noWrong': 'There are no right or wrong answers',
  'intro.saved': 'Each answer is saved as you go, so you can stop and come back with the same link while it is active',
  'intro.noBack': "Once you move to the next question, you can't go back and change an answer",
  'intro.start': 'Start',
  'phq9.title': 'How you have been feeling',
  'phq9.blurb': 'Mood, energy, sleep and interest in things.',
  'gad7.title': 'Worry and nervousness',
  'gad7.blurb': 'How often worry or tension has bothered you.',
  'dass21.title': 'Stress, worry and mood',
  'dass21.blurb': 'A wider look at stress, tension and low mood.',
  'between.title': 'Thank you, that part is done',
  'between.next': 'Next: {title}. {count} questions, about {minutes} minutes.',
  'between.continue': 'Continue',
  'submit.title': 'All questions answered',
  'submit.body': 'Send your answers to your healthcare provider.',
  'submit.failed': 'We could not connect. Check your internet connection and press Send again.',
  'submit.send': 'Send answers',
  'question.of': 'Question {n} of {total}',
  'question.last': 'One last, optional question',
  'question.progress': 'Progress',
  'question.finish': 'Finish',
  'question.next': 'Next',
  'question.skip': 'Skip this question',
  'save.saving': 'Saving…',
  'save.retrying': 'Connection is slow, still saving…',
  'save.done': 'All answers saved',

  // --- consent-only link
  'reconsent.title': 'Would you like to take part again?',
  'reconsent.intro': 'Earlier you chose not to answer these questions. Please read the information below and choose again.',
  'reconsent.agree': 'I have read this and I agree to take part again.',
  'reconsent.yes': 'Yes, I agree',
  'reconsent.no': 'No, thank you',
  'reconsent.footer': 'This link works until {date}.',
  'reconsent.grantedTitle': 'Thank you, you are back in',
  'reconsent.grantedBody':
    'Your healthcare provider can send you the short questionnaires again. You can withdraw at any time from any questionnaire link.',
  'reconsent.declinedTitle': 'Your choice is saved',
  'reconsent.declinedBody':
    'You will not be sent these questionnaires. You can still talk to your healthcare provider about how you are feeling at any time.',

  // --- shared report
  'report.verifyTitle': 'Your report from {clinic}',
  'report.verifyBody': 'For your privacy, please enter your year of birth to open it.',
  'report.yearLabel': 'Year of birth',
  'report.yearPlaceholder': 'e.g. 1985',
  'report.wrongYear.one': 'That year does not match our records. {n} try left.',
  'report.wrongYear.other': 'That year does not match our records. {n} tries left.',
  'report.open': 'Open my report',
  'report.title': 'Your care notes',
  'report.sharedBy': 'Shared by {name} on {date}',
  'report.defaultProvider': 'your healthcare provider',
  'report.fromProvider': 'From your healthcare provider',
  'report.summaryTitle': 'Your screening summary',
  'report.score': '{name} score: {score} out of {max}',
  'report.discussed': 'Discussed with your healthcare provider on {date}.',
  'report.resourcesTitle': 'Your prescribed resources',
  'report.call': 'Call {label}',
  'report.linkEnglish': 'This link opens a page in English.',
  'report.footer': 'Screening aid only, not a diagnosis.',
  'report.help1': 'If you ever need to talk to someone, Tele-MANAS is free and open 24 hours: ',
  'report.help2': '. In an emergency call ',
  'report.help3': '.',

  // --- WhatsApp texts the clinic sends (staff screens stay English; only the message follows the patient)
  'wa.hi': 'Hi {firstName},',
  'wa.there': 'there',
  'wa.link': 'Please open this link: {url}',
  'wa.screener.intro':
    '{clinic} has shared a few short questions about how you have been feeling lately. It takes about {minutes} minutes and helps us plan your care.',
  'wa.screener.expiry':
    'The link works for 24 hours, until {expires}. Your answers are seen only by your healthcare provider.',
  'wa.reconsent.intro':
    "Earlier you chose not to answer {clinic}'s short wellbeing questions. If you would like to take part again, you can say so here. If not, you can say no, or simply ignore this message.",
  'wa.expiry': 'The link works until {expires}.',
  'wa.report.intro':
    'Your healthcare provider at {clinic} has shared your recent wellness screening report and care notes. Please click here to view it: {url}',
  'wa.report.birthYear': 'For your privacy, the page will ask for your year of birth.',
  'wa.reopened.intro': 'The link {clinic} sent you for your questions is working again.',
  'wa.reopened.body': 'Please open the same link from our earlier message. It works until {expires}.',
} as const;

export type MessageKey = keyof typeof en;
export type Messages = Record<MessageKey, string>;
