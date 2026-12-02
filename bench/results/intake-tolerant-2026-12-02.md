# Tolerant number-word parsing on voice transcripts

## world's labelled voice notes (whisper readings from the read cache)

- gold numbers across 19 readings: 51
- recovered: strict 30, tolerant 33
- numbers read that are not in the gold text (wrong or extra): strict 10, tolerant 9
- rate field exactly right: strict 9/23, tolerant 10/23

| msg | reading | gold numbers | strict | tolerant |
|---|---|---|---|---|
| L17 | hint_mr | [415.0, 420.0] | [20.0] | [415.0, 420.0] |
| L20 | plain | [18.0, 50.0, 65.0] | [18.0, 50.0] | [18.0, 50.0, 65.0] |

## g12-demo2 voice transcripts (no gold): numbers added by tolerant parsing

- strict [20.0] -> tolerant [415.0, 420.0]; added [(420.0, 'चाशे वीस'), (415.0, 'चाशे पनरा')]
  - text: नमस्कार सहेब, अलक्राटे पीपीसी सिमेंट सरेट चाशे वीस रुपई बैग आहे, अम्बुजा पीपीसी चाशे पनरा रुपई बैग, साइट और पोहुत तेव।
- strict [50.0] -> tolerant [50.0]; added []
  - text: अल्त्र तैक पिपिसी सिमान पन्नास के जी बागुच्छा वैनल लई पाच्छे वुपे पती बागा, हवे जी ऐस्ती दार आहा, अनी हादक साइट पयात अवेट समरशा, अध्वांस लाग
- strict [13.0, 15.0] -> tolerant [15.0, 813.0]; added [(813.0, 'आशे तेरा')]
  - text: तानी अवद, अल्टरताथ पीपीसी सिमान 15 केची बाग सफेच आशे तेरा रूपे क्वाती बाग हरेक चाता है, जी आस ती आनी हदक्स सेट पर्यात फ्रेट दोनों सामवश आई, 
- strict [50.0] -> tolerant [50.0, 428.0]; added [(428.0, 'चाशे अठावीस')]
  - text: अल्टा तैक पीपीसी सिमन पन्नास केजी बाग साहे चाशे अठावीस उपे पाती बाग हरे तक्राप्ता जी आस ती आनी हदपस सेक पर्याद फईद दुनू सम्रश आईट अद्वांस आन
