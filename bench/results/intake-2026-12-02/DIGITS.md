# Confusable-character digit stream on OCR text (photos and scanned PDFs, dev inputs)

- inputs: 23; gold numeric values: 41
- found by the agent's current number parse (digits and words): 30
- found in the exact digit stream: 29
- found when confusable readings are added: 30  (recovered: 1)
- fuzzy tokens produced: 1, of which not a gold value (would ground a wrong claim): 0

Fuzzy tokens:
- L15: 'SS,400' -> 55400 (gold value)
