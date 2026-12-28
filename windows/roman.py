"""Hindi script to the Latin spelling people type in chats: मुझे कल जाना है -> mujhe kal jana hai."""
import re
import unicodedata

CONSONANTS = dict(zip('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ',
                      'k kh g gh n ch ch j jh n t th d dh n t th d dh n p ph b bh m y r l w sh sh s h l'.split()))
DOTTED = {'क': 'q', 'ख': 'kh', 'ग': 'gh', 'ज': 'z', 'ड': 'r', 'ढ': 'rh', 'फ': 'f', 'झ': 'zh'}
SIGNS = {'ा': 'a', 'ि': 'i', 'ी': 'i', 'ु': 'u', 'ू': 'u', 'ृ': 'ri', 'े': 'e', 'ै': 'ai', 'ो': 'o', 'ौ': 'au', 'ॉ': 'o', 'ॅ': 'e'}
VOWELS = {'अ': 'a', 'आ': 'aa', 'इ': 'i', 'ई': 'i', 'उ': 'u', 'ऊ': 'oo', 'ऋ': 'ri', 'ए': 'e', 'ऐ': 'ai', 'ओ': 'o', 'औ': 'au', 'ऑ': 'o'}
LONG = {'ा': 'aa', 'ी': 'ee', 'ू': 'oo'}  # in a closed last syllable: kaam, theek, khoon
HALANT, DOT, NASAL = '्', '़', 'ंँ'
# Spellings that habit decides, and English words that arrive in Hindi script.
WORDS = dict(line.split() for line in """
यह yeh|वह woh|वो woh|ये ye|है hai|हैं hain|में mein|मैं main|मै main|नहीं nahi|नही nahi|हाँ haan|हां haan|हूँ hoon|हूं hoon|हो ho|कि ke|और aur|पर par
क्या kya|क्यों kyun|क्यूँ kyun|यहाँ yahan|यहां yahan|वहाँ wahan|वहां wahan|कहाँ kahan|कहां kahan|जहाँ jahan|जहां jahan|माँ maa|मां maa|पाँच paanch|पांच paanch
गई gayi|गए gaye|आई aayi|आए aaye|कोई koi|भाई bhai|चाहिए chahiye|लिए liye|कीजिए kijiye|दीजिए dijiye|अच्छा acha|अच्छी achi|अच्छे ache|बहुत bohat|शुक्रिया shukriya
तुम्हें tumhe|उन्हें unhe|इन्हें inhe|हमें hame|पहले pehle|पहला pehla|कहना kehna|रहना rehna|रहा raha|रही rahi|रहे rahe|मेहरबानी meharbani|ज़्यादा zyada|ज्यादा zyada|आवाज़ awaaz|आवाज awaaz|अस्सलाम assalam|वालेकुम walaikum
मीटिंग meeting|फाइल file|फ़ाइल file|ईमेल email|इमेल email|लैपटॉप laptop|प्लीज़ please|प्लीज please|ऑफिस office|ऑफ़िस office|फोन phone|फ़ोन phone|मोबाइल mobile|कंप्यूटर computer
इंटरनेट internet|कॉल call|मैसेज message|मेसेज message|चेक check|सेंड send|सॉरी sorry|थैंक thank|थैंक्यू thankyou|टाइम time|नंबर number|टीम team|प्रोजेक्ट project|क्लाइंट client
इनवॉइस invoice|अपडेट update|लिंक link|वेबसाइट website|कैंसिल cancel|स्लो slow|स्क्रीन screen|वीडियो video|फोटो photo|फ़ोटो photo|रिपोर्ट report|डॉक्टर doctor|स्कूल school
कॉलेज college|बस bus|कार car|ट्रेन train|टिकट ticket|होटल hotel|बैंक bank|पेमेंट payment|ऑर्डर order|शॉपिंग shopping|हेलो hello|हैलो hello|हाय hi|ओके ok|गुड good|सर sir|मैडम madam
""".strip().replace('\n', '|').split('|'))
WORDS = {unicodedata.normalize('NFD', key): value for key, value in WORDS.items()}


def _word(word):
    if word in WORDS:
        return WORDS[word]
    # Units of [consonants, vowel]. None marks the unwritten "a", '' a vowel that is not spoken.
    units, i = [], 0
    while i < len(word):
        c = word[i]
        i += 1
        if c in CONSONANTS:
            sound = CONSONANTS[c]
            if i < len(word) and word[i] == DOT:
                sound, i = DOTTED.get(c, sound), i + 1
            if units and units[-1][1] == '':  # joined to the consonant before it
                units[-1] = [units[-1][0] + sound, None, True]
            else:
                units.append([sound, None, False])
            if i < len(word) and word[i] == HALANT:
                units[-1][1], i = '', i + 1
            elif i < len(word) and word[i] in SIGNS:
                units[-1][1], i = word[i], i + 1
        elif c in VOWELS:
            units.append(['', c, False])
        elif c in NASAL:
            units.append(['n', 'end', False])
        elif c not in 'ः' + DOT:
            units.append([c, 'end', False])
    # The unwritten "a" falls silent at the end of a word, and between two spoken syllables.
    spoken = [unit[1] not in ('', 'end') for unit in units]
    if len(units) > 1 and units[-1][1] is None:
        units[-1][1], spoken[-1] = '', False
    for n in range(len(units) - 2, 0, -1):
        if units[n][1] is None and not units[n][2] and spoken[n - 1] and spoken[n + 1] and units[n + 1][0] and not units[n + 1][2]:
            units[n][1], spoken[n] = '', False
    out = ''
    for n, (sound, vowel, _joined) in enumerate(units):
        if vowel == 'end' and sound == 'n' and n + 1 < len(units) and units[n + 1][0][:1] in ('p', 'b', 'm'):
            sound = 'm'
        closed = n == len(units) - 2 and units[-1][1] == '' and units[-1][0]
        out += sound + ('a' if vowel is None else '' if vowel in ('', 'end') else LONG[vowel] if closed and vowel in LONG
                        else 'ee' if vowel == 'ई' and closed else VOWELS.get(vowel) or SIGNS[vowel])
    return re.sub(r'(ch|sh|th|kh)\1', r'\1', out).replace('jn', 'gy')


def romanize(text):
    """Leaves everything that is not Hindi script as it is."""
    text = unicodedata.normalize('NFD', text)  # letters with a dot below become letter + dot
    text = re.sub(r'[ऀ-ॣॱ-ॿ]+', lambda match: _word(match[0]), text)
    text = re.sub(r'\s*[।॥]', '.', text)
    return unicodedata.normalize('NFC', re.sub(r'[०-९]', lambda match: str(ord(match[0]) - 0x966), text))
