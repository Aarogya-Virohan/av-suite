/*
 * Patient-facing words in simple spoken Hindi. Same keys as ./en.ts.
 * A key left out (or blank) shows in English.
 *
 * "healthcare provider" is written as "आपके इलाज करने वाले" throughout.
 * Texts for the questionnaires (PHQ-9, GAD-7) are not here: they come only from
 * the publisher's official translation, in the backend. The consent text is also
 * served by the backend, after the founders approve it.
 */
import type { Messages } from './en';

export const hi: Partial<Messages> = {
  'lang.label': 'भाषा',
  'shell.private': 'निजी',
  'shell.yourClinic': 'आपका क्लिनिक',
  'loading.questions': 'आपके सवाल खुल रहे हैं',
  'loading.page': 'खुल रहा है',
  'action.tryAgain': 'फिर कोशिश करें',
  'block.english': 'यह हिस्सा अभी आपकी भाषा में उपलब्ध नहीं है, इसलिए अंग्रेज़ी में दिखाया गया है।',

  'err.LINK_NOT_FOUND.title': 'यह लिंक सही नहीं है',
  'err.LINK_NOT_FOUND.body': 'कृपया देखें कि आपने पूरा लिंक खोला है, या क्लिनिक से नया लिंक माँगें।',
  'err.LINK_EXPIRED.title': 'यह लिंक अब चालू नहीं है',
  'err.LINK_EXPIRED.body': 'आप क्लिनिक से नया लिंक माँग सकते हैं।',
  'err.LINK_CANCELLED.title': 'यह लिंक अब चालू नहीं है',
  'err.LINK_CANCELLED.body': 'आप क्लिनिक से नया लिंक माँग सकते हैं।',
  'err.ALREADY_COMPLETED.title': 'आपके जवाब हमें मिल गए हैं। धन्यवाद।',
  'err.ALREADY_ANSWERED.title': 'आप पहले ही जवाब दे चुके हैं',
  'err.ALREADY_ANSWERED.body': 'धन्यवाद। अगर आप अपना जवाब बदलना चाहते हैं, तो कृपया अपने इलाज करने वाले से बात करें।',
  'err.SCREENING_UNAVAILABLE.title': 'यह स्क्रीनिंग अभी उपलब्ध नहीं है',
  'err.SCREENING_UNAVAILABLE.body': 'कृपया अपने क्लिनिक से संपर्क करें।',
  'err.RATE_LIMITED.title': 'कृपया थोड़ा रुकें',
  'err.RATE_LIMITED.body': 'इस कनेक्शन से बहुत ज़्यादा कोशिशें हो चुकी हैं। कृपया कुछ मिनट बाद फिर कोशिश करें।',
  'err.NETWORK.title': 'कनेक्ट नहीं हो पाया',
  'err.NETWORK.body': 'कृपया अपना इंटरनेट देखें और फिर कोशिश करें। जो जवाब भेजे जा चुके हैं, वे सेव हैं।',
  'err.fallback.title': 'कुछ गड़बड़ हो गई',
  'err.fallback.body': 'कृपया फिर कोशिश करें। अगर यह बार-बार हो, तो आपका क्लिनिक मदद करेगा।',
  'err.CONSENT_TEXT_CHANGED.title': 'पढ़ने वाली जानकारी नई हो गई है',
  'err.CONSENT_TEXT_CHANGED.body': 'कृपया इस पेज को दोबारा खोलकर फिर से पढ़ें।',
  'report.err.LINK_LOCKED.title': 'यह लिंक बंद हो गया है',
  'report.err.LINK_LOCKED.body':
    'आपकी निजता के लिए, कई बार कोशिश करने पर यह लिंक बंद कर दिया गया। कृपया अपने इलाज करने वाले से इसे दोबारा भेजने को कहें।',
  'report.err.LINK_CANCELLED.title': 'यह लिंक अब चालू नहीं है',
  'report.err.LINK_CANCELLED.body':
    'आपके इलाज करने वाले ने इसे साझा करना बंद कर दिया है। ज़रूरत हो तो कृपया उनसे बात करें।',
  'report.err.LINK_EXPIRED.title': 'यह लिंक अब चालू नहीं है',
  'report.err.LINK_EXPIRED.body': 'आप क्लिनिक से रिपोर्ट दोबारा भेजने को कह सकते हैं।',

  'stopped.sentTitle': 'आपका अनुरोध भेज दिया गया है',
  'stopped.sentBody': 'क्लिनिक जल्द ही इसे देखेगा। मंज़ूरी मिलते ही यही लिंक अगले 24 घंटे के लिए चालू हो जाएगा।',
  'stopped.title': 'यह लिंक अब चालू नहीं है',
  'stopped.body': 'आप क्लिनिक से नया लिंक माँग सकते हैं।',
  'stopped.wait': 'कृपया कुछ मिनट रुककर फिर कोशिश करें।',
  'stopped.failed': 'आपका अनुरोध नहीं जा पाया। कृपया अपना इंटरनेट देखें और फिर कोशिश करें।',
  'stopped.check': 'फिर से देखें',
  'stopped.ask': 'नया लिंक माँगें',

  'support.title': 'आपको अकेले जूझने की ज़रूरत नहीं है',
  'support.body':
    'हमें लगा कि आप शायद बहुत मुश्किल समय से गुज़र रहे हैं। मुफ़्त और गोपनीय सहायता 24 घंटे मिलती है। टेली-मानस भारत सरकार की मानसिक स्वास्थ्य हेल्पलाइन है, जो कई भारतीय भाषाओं में बात करती है।',
  'support.call': '14416 पर कॉल करें',
  'support.emergency': 'अगर आप अभी ख़तरे में हैं, तो {link} पर कॉल करें।',
  'footer.privacy': 'आपके जवाब सिर्फ़ आपके इलाज करने वाले देखते हैं। यह लिंक {date} तक चालू है।',
  'footer.withdraw': 'मेरी सहमति वापस लें',
  'withdraw.title': 'क्या आप अपनी सहमति वापस लेना चाहते हैं?',
  'withdraw.body':
    'आपको ये सवाल दोबारा नहीं भेजे जाएँगे। जो जवाब आप भेज चुके हैं, वे आपके इलाज करने वाले के पास ही रहेंगे, जब तक आप उन्हें हटाने को न कहें।',
  'withdraw.keep': 'आगे बढ़ें',
  'withdraw.confirm': 'वापस लें',
  'withdrawn.title': 'आपकी सहमति वापस ले ली गई है',
  'withdrawn.body':
    'आपको ये सवाल दोबारा नहीं भेजे जाएँगे। आप कभी भी अपने इलाज करने वाले से अपनी सेहत के बारे में बात कर सकते हैं।',
  'done.title': 'धन्यवाद',
  'done.body':
    'यह स्क्रीनिंग पूरी करने के लिए धन्यवाद। आपके जवाब सुरक्षित तरीक़े से आपके इलाज करने वाले तक पहुँच गए हैं। वे अगली मुलाक़ात में आपसे इन पर बात करेंगे।',

  'consent.agree': 'मैंने यह पढ़ लिया है और मैं सवालों के जवाब देने के लिए सहमत हूँ।',
  'consent.continue': 'आगे बढ़ें',
  'consent.decline': 'मुझे इसमें हिस्सा नहीं लेना है',

  'intro.part': 'भाग {n}, कुल {total} में से',
  'intro.questions': '{count} छोटे सवाल, लगभग {minutes} मिनट',
  'intro.noWrong': 'कोई भी जवाब सही या ग़लत नहीं होता',
  'intro.saved': 'हर जवाब साथ-साथ सेव होता जाता है, इसलिए आप रुककर उसी लिंक से वापस आ सकते हैं, जब तक लिंक चालू है',
  'intro.noBack': 'अगले सवाल पर जाने के बाद आप पिछला जवाब बदल नहीं सकते',
  'intro.start': 'शुरू करें',
  'phq9.title': 'आप कैसा महसूस करते रहे हैं',
  'phq9.blurb': 'मन का हाल, ताक़त, नींद और चीज़ों में दिलचस्पी।',
  'gad7.title': 'चिंता और घबराहट',
  'gad7.blurb': 'चिंता या तनाव आपको कितनी बार परेशान करता रहा है।',
  'between.title': 'धन्यवाद, यह हिस्सा पूरा हुआ',
  'between.next': 'अगला: {title}। {count} सवाल, लगभग {minutes} मिनट।',
  'between.continue': 'आगे बढ़ें',
  'submit.title': 'सभी सवालों के जवाब हो गए',
  'submit.body': 'अपने जवाब अपने इलाज करने वाले को भेजें।',
  'submit.failed': 'कनेक्ट नहीं हो पाया। अपना इंटरनेट देखें और फिर से "जवाब भेजें" दबाएँ।',
  'submit.send': 'जवाब भेजें',
  'question.of': 'सवाल {n}, कुल {total} में से',
  'question.last': 'आख़िरी सवाल (इसका जवाब देना ज़रूरी नहीं)',
  'question.progress': 'प्रगति',
  'question.finish': 'पूरा करें',
  'question.next': 'आगे',
  'question.skip': 'यह सवाल छोड़ें',
  'save.saving': 'सेव हो रहा है…',
  'save.retrying': 'कनेक्शन धीमा है, अब भी सेव हो रहा है…',
  'save.done': 'सभी जवाब सेव हो गए',

  'reconsent.title': 'क्या आप फिर से हिस्सा लेना चाहेंगे?',
  'reconsent.intro': 'पहले आपने इन सवालों के जवाब न देने का फ़ैसला किया था। कृपया नीचे दी गई जानकारी पढ़ें और फिर से चुनें।',
  'reconsent.agree': 'मैंने यह पढ़ लिया है और मैं फिर से हिस्सा लेने के लिए सहमत हूँ।',
  'reconsent.yes': 'हाँ, मैं सहमत हूँ',
  'reconsent.no': 'नहीं, धन्यवाद',
  'reconsent.footer': 'यह लिंक {date} तक चालू है।',
  'reconsent.grantedTitle': 'धन्यवाद, आप वापस जुड़ गए हैं',
  'reconsent.grantedBody':
    'आपके इलाज करने वाले आपको फिर से छोटे सवाल भेज सकते हैं। आप किसी भी सवाल-लिंक से कभी भी अपनी सहमति वापस ले सकते हैं।',
  'reconsent.declinedTitle': 'आपका फ़ैसला सेव हो गया',
  'reconsent.declinedBody':
    'आपको ये सवाल नहीं भेजे जाएँगे। आप कभी भी अपने इलाज करने वाले से अपनी सेहत के बारे में बात कर सकते हैं।',

  'report.verifyTitle': '{clinic} से आपकी रिपोर्ट',
  'report.verifyBody': 'आपकी निजता के लिए, रिपोर्ट खोलने से पहले कृपया अपना जन्म वर्ष लिखें।',
  'report.yearLabel': 'जन्म वर्ष',
  'report.yearPlaceholder': 'जैसे 1985',
  'report.wrongYear.one': 'यह साल हमारे रिकॉर्ड से नहीं मिलता। {n} कोशिश बाकी है।',
  'report.wrongYear.other': 'यह साल हमारे रिकॉर्ड से नहीं मिलता। {n} कोशिशें बाकी हैं।',
  'report.open': 'मेरी रिपोर्ट खोलें',
  'report.title': 'आपके इलाज के नोट्स',
  'report.sharedBy': '{name} ने {date} को साझा किया',
  'report.defaultProvider': 'आपके इलाज करने वाले',
  'report.fromProvider': 'आपके इलाज करने वाले की ओर से',
  'report.summaryTitle': 'आपकी स्क्रीनिंग का सार',
  'report.score': '{name} स्कोर: {max} में से {score}',
  'report.discussed': '{date} को आपके इलाज करने वाले के साथ इस पर बात हुई थी।',
  'report.resourcesTitle': 'आपके लिए बताई गई सामग्री',
  'report.call': '{label} पर कॉल करें',
  'report.linkEnglish': 'यह लिंक अंग्रेज़ी में एक पेज खोलेगा।',
  'report.footer': 'यह सिर्फ़ जाँच में मदद के लिए है, बीमारी की पहचान नहीं।',
  'report.help1': 'अगर कभी किसी से बात करने का मन हो, तो टेली-मानस मुफ़्त है और 24 घंटे खुला रहता है: ',
  'report.help2': '। आपातकाल में कॉल करें ',
  'report.help3': '।',

  'wa.hi': 'नमस्ते {firstName},',
  'wa.there': 'जी',
  'wa.link': 'कृपया यह लिंक खोलें: {url}',
  'wa.screener.intro':
    '{clinic} ने इस बारे में कुछ छोटे सवाल भेजे हैं कि आप हाल में कैसा महसूस कर रहे हैं। इनमें लगभग {minutes} मिनट लगते हैं और इनसे हमें आपके इलाज की योजना बनाने में मदद मिलती है।',
  'wa.screener.expiry': 'यह लिंक 24 घंटे तक, {expires} तक चालू रहेगा। आपके जवाब सिर्फ़ आपके इलाज करने वाले देखते हैं।',
  'wa.reconsent.intro':
    'पहले आपने {clinic} के छोटे सवालों के जवाब न देने का फ़ैसला किया था। अगर आप फिर से हिस्सा लेना चाहते हैं, तो यहाँ बता सकते हैं। नहीं तो आप मना कर सकते हैं, या इस संदेश को अनदेखा कर सकते हैं।',
  'wa.expiry': 'यह लिंक {expires} तक चालू रहेगा।',
  'wa.report.intro':
    '{clinic} में आपके इलाज करने वाले ने आपकी हाल की सेहत-जाँच की रिपोर्ट और इलाज के नोट्स साझा किए हैं। इसे देखने के लिए यहाँ क्लिक करें: {url}',
  'wa.report.birthYear': 'आपकी निजता के लिए, पेज आपसे आपका जन्म वर्ष पूछेगा।',
  'wa.reopened.intro': '{clinic} ने आपके सवालों के लिए जो लिंक भेजा था, वह फिर से चालू हो गया है।',
  'wa.reopened.body': 'कृपया हमारे पिछले संदेश वाला वही लिंक खोलें। यह {expires} तक चालू रहेगा।',
};
