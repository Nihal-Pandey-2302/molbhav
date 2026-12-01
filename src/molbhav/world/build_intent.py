"""Intent-labelled supplier replies (6 intents x 4 languages x 3), dev only.

Run: uv run --group world python -m molbhav.world.build_intent
Written by hand, as traders write on WhatsApp. `context` is what the buyer had just said (for the
reader; the classifier sees only `text`). `borderline: true` marks replies two careful people
could label differently: report accuracy with and without them. Labels are settled by what the
text itself says, not by the context.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/scenarios/intent-labelled"

# intent -> lang -> [(text, context, tags)]; tags may include "ramble", "borderline"
D: dict[str, dict[str, list[tuple]]] = {
    "quote": {
        "hi": [("भैया 12 एमएम का भाव 55,800 है, जीएसटी अलग", "enquiry", []),
               ("सर अल्ट्राटेक पीपीसी 425 का बैग, साइट पर पहुँच फ्री", "enquiry", []),
               ("नमस्ते सर, आप पूछ रहे थे तो आज का रेट सरिया 10 एमएम 56,900 टन, भाड़ा अलग से लगेगा, पेमेंट 15 दिन में", "enquiry", ["ramble"])],
        "mr": [("साहेब १२ एमएम सळई ५५,८०० रुपये टन, जीएसटी वेगळा", "enquiry", []),
               ("एम सँड २१०० रुपये टन आहे, भाडं वेगळं", "enquiry", []),
               ("नमस्कार साहेब, अल्ट्राटेक पीपीसी ४२० बॅग आहे सध्या, साईटवर पोहोच देतो, जीएसटी धरून",
                "enquiry", ["ramble"])],
        "hinglish": [("Bhai 12mm ka rate 55,800 per ton hai + GST", "enquiry", []),
                     ("ACC PPC 395 per bag, ex godown", "enquiry", []),
                     ("Haan bhaiya namaste, aap bol rahe the 12 wale ke liye, toh aaj ka chal raha hai 55,800, GST extra lagega, delivery bhi ho jayegi Hadapsar tak", "enquiry", ["ramble"])],
        "en": [("Dear Sir, 12 mm Fe500D at Rs 55,900 per MT + 18% GST, freight included.", "enquiry", []),
               ("ACC PPC cement Rs 395/bag + GST, ex-godown.", "enquiry", []),
               ("Quote: 20 mm metal Rs 1,450 per tonne, GST extra.", "enquiry", [])],
    },
    "counter": {
        "hi": [("ठीक है सर, 55,200 कर देता हूँ, पर पेमेंट डिलीवरी पर", "buyer asked lower rate", []),
               ("आप 300 बैग लो तो 415 लगा दूँगा", "buyer asked lower rate", []),
               ("रेट 55,000 पर बात बन सकती है अगर 50% एडवांस दे दो", "buyer asked lower rate", [])],
        "mr": [("साहेब ५५,००० करतो पण भाडं तुमचं", "buyer asked lower rate", []),
               ("५०० बॅग घेतल्यास ४१५ लावतो", "buyer asked lower rate", []),
               ("५४,८०० शेवटचं, पैसे डिलिव्हरीला", "buyer asked lower rate", ["borderline"])],
        "hinglish": [("Bhai 55,200 kar deta hoon, par advance 30% lagega", "buyer asked lower rate", []),
                     ("Chalo 54,900 last, GST alag", "buyer asked lower rate", ["borderline"]),
                     ("2 ton se zyada lo toh 55,000 pe de dunga", "buyer asked lower rate", [])],
        "en": [("Best I can do is Rs 55,300 per MT, payment on delivery.", "buyer asked lower rate", []),
               ("I can come down to 54,900 if you take 5 tonnes.", "buyer asked lower rate", []),
               ("Rs 55,100 final, freight at actual.", "buyer asked lower rate", ["borderline"])],
    },
    "accept": {
        "hi": [("ठीक है सर, पक्का। माल कल भेज देता हूँ", "buyer offered price", []),
               ("हाँ भैया, चलेगा, ऑर्डर कन्फर्म", "buyer offered price", []),
               ("अरे सर आप इतने पुराने ग्राहक हो, ठीक है ओके डन, 55,000 पर फाइनल, कल गाड़ी निकाल देता हूँ",
                "buyer offered price", ["ramble"])],
        "mr": [("ठीक आहे साहेब, पक्कं", "buyer offered price", []),
               ("हो चालेल, ऑर्डर द्या मी माल पाठवतो", "buyer offered price", []),
               ("ओके डन साहेब, ५४,८०० ला", "buyer offered price", [])],
        "hinglish": [("Ok done bhai", "buyer offered price", []),
                     ("Theek hai, kar do order, kal maal bhej dunga", "buyer offered price", []),
                     ("Chalega sir, confirm", "buyer offered price", [])],
        "en": [("Agreed, please send the PO.", "buyer offered price", []),
               ("Okay, deal at Rs 54,900.", "buyer offered price", []),
               ("Fine, we accept. Will dispatch tomorrow.", "buyer offered price", [])],
    },
    "refuse": {
        "hi": [("सर इतने में नहीं हो पाएगा, मिल का रेट ही ज्यादा है", "buyer asked lower rate", []),
               ("इस रेट पर माल नहीं है अभी", "enquiry", []),
               ("माफ़ करना सर, इतने कम में नहीं दे सकते", "buyer asked lower rate", [])],
        "mr": [("साहेब एवढ्या कमीत जमणार नाही", "buyer asked lower rate", []),
               ("आत्ता माल उपलब्ध नाही", "enquiry", []),
               ("नाही साहेब, ह्या रेटला परवडत नाही", "buyer asked lower rate", [])],
        "hinglish": [("60 se neeche nahi hoga bhai", "buyer asked lower rate", ["borderline"]),
                     ("Maal abhi stock mein nahi hai, sorry", "enquiry", []),
                     ("Nahi sir, itne kam mein possible nahi", "buyer asked lower rate", [])],
        "en": [("Sorry, we cannot go below that.", "buyer asked lower rate", []),
               ("No stock of 20 mm at the moment.", "enquiry", []),
               ("Hello sir, thanks for reaching out but it is not possible at this price, we are already at mill rate", "buyer asked lower rate", ["ramble"])],
    },
    "question": {
        "hi": [("कितना माल चाहिए सर?", "enquiry", []),
               ("डिलीवरी कहाँ करनी है और कब तक?", "enquiry", []),
               ("आपका जीएसटी नंबर क्या है?", "buyer asked lower rate", [])],
        "mr": [("किती माल हवा?", "enquiry", []),
               ("साईट कुठे आहे, कधीपर्यंत हवं?", "enquiry", []),
               ("पैसे कसे द्याल, आगाऊ की नंतर?", "buyer asked lower rate", [])],
        "hinglish": [("Kitna ton chahiye bhai?", "enquiry", []),
                     ("Delivery kahan karni hai aur kab tak?", "enquiry", []),
                     ("Advance doge ya credit?", "buyer asked lower rate", [])],
        "en": [("What quantity do you need?", "enquiry", []),
               ("Which grade, Fe500D or Fe550D?", "enquiry", []),
               ("Please send the details in writing, which site and what date?", "enquiry",
                ["borderline"])],
    },
    "other": {
        "hi": [("नमस्ते सर", "enquiry", []),
               ("ठीक है सर, मैं देखकर बताता हूँ", "enquiry", []),
               ("धन्यवाद सर, आपका दिन शुभ हो", "any", [])],
        "mr": [("नमस्कार साहेब", "enquiry", []),
               ("बघून सांगतो साहेब, थोडा वेळ द्या", "enquiry", []),
               ("धन्यवाद साहेब, नमस्कार, आज मिलमध्ये थोडी गर्दी आहे, उद्या बोलू", "any", ["ramble"])],
        "hinglish": [("Namaste sir", "enquiry", []),
                     ("Ruko bhai, mill se puchke batata hoon", "enquiry", []),
                     ("Shukriya bhaiya", "any", [])],
        "en": [("Good morning sir.", "enquiry", []),
               ("Will check and revert shortly.", "enquiry", []),
               ("Thanks for your enquiry.", "any", [])],
    },
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    n = 0
    for intent, langs in D.items():
        for lang, items in langs.items():
            for text, ctx, tags in items:
                n += 1
                rows.append({
                    "msg_id": f"I{n:02d}", "kind": "text", "lang": lang, "text": text,
                    "intent": intent, "context": ctx, "synthetic": True,
                    "borderline": "borderline" in tags, "tags": [t for t in tags if t != "borderline"]})
    (OUT / "labels.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    (OUT / "scenario.json").write_text(json.dumps({
        "scenario_id": "intent-labelled", "kind": "intent_labels", "dev_only": True,
        "description": "Short supplier replies labelled with the intent the text itself shows.",
        "labels": "labels.json"}, indent=2) + "\n")
    print(f"{len(rows)} replies, {sum(r['borderline'] for r in rows)} borderline")


if __name__ == "__main__":
    main()
