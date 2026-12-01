"""Hindi and Marathi number words, so TTS says 'पचपन हज़ार पाँच सौ' and not digits.

Covers 0 to 99,99,999 (lakh). Tables are the standard Hindi and Marathi 0-99 forms.
"""

from __future__ import annotations

import re

HI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
      "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस "
      "छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस "
      "अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ "
      "चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर "
      "अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे "
      "बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
MR = ("शून्य एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस वीस "
      "एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस एकतीस बत्तीस तेहतीस चौतीस "
      "पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस चाळीस एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस "
      "सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास पन्नास एक्कावन्न बावन्न त्रेपन्न चौपन्न पंचावन्न छप्पन्न "
      "सत्तावन्न अठ्ठावन्न एकोणसाठ साठ एकसष्ठ बासष्ठ त्रेसष्ठ चौसष्ठ पासष्ठ सहासष्ठ सदुसष्ठ अडुसष्ठ "
      "एकोणसत्तर सत्तर एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्याहत्तर "
      "एकोणऐंशी ऐंशी एक्क्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी "
      "अठ्ठ्याऐंशी एकोणनव्वद नव्वद एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव "
      "सत्त्याण्णव अठ्ठ्याण्णव नव्व्याण्णव").split()
MR_HUNDREDS = ["", "शंभर", "दोनशे", "तीनशे", "चारशे", "पाचशे", "सहाशे", "सातशे", "आठशे", "नऊशे"]
assert len(HI) == 100 and len(MR) == 100


def words(n: int, lang: str) -> str:
    t = HI if lang == "hi" else MR
    if n < 100:
        return t[n]
    parts = []
    lakh, rest = divmod(n, 100000)
    thousand, rest = divmod(rest, 1000)
    hundred, low = divmod(rest, 100)
    if lakh:
        parts.append(f"{t[lakh]} लाख")
    if thousand:
        parts.append(f"{t[thousand]} " + ("हज़ार" if lang == "hi" else "हजार"))
    if hundred:
        parts.append(f"{t[hundred]} सौ" if lang == "hi" else MR_HUNDREDS[hundred])
    if low:
        parts.append(t[low])
    return " ".join(parts)


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def spoken(text: str, lang: str) -> str:
    """Rewrite a message for TTS: numbers to words, % to 'प्रतिशत', drop '+' and 'Rs'."""
    def sub(m: re.Match) -> str:
        raw = m.group().replace(",", "")
        if "." in raw:
            a, b = raw.split(".")
            return f"{words(int(a), lang)} दशमलव {' '.join(words(int(c), lang) for c in b)}"
        return words(int(raw), lang)

    text = text.replace("+", " ").replace("%", " प्रतिशत").replace("Rs", "रुपये")
    return re.sub(r"\s+", " ", _NUM.sub(sub, text)).strip()


_EN1 = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen").split()
_EN10 = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def words_en(n: int) -> str:
    if n < 20:
        return _EN1[n]
    if n < 100:
        return _EN10[n // 10] + (f" {_EN1[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_EN1[n // 100]} hundred" + (f" {words_en(n % 100)}" if n % 100 else "")
    return f"{words_en(n // 1000)} thousand" + (f" {words_en(n % 1000)}" if n % 1000 else "")
