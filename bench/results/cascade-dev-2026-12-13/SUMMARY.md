# Cascade trust signals on injection-dev (dev fixtures)

```json
{
 "n": 112,
 "read": 112,
 "unread_or_error": 0,
 "gemma_right": "101/112",
 "rules_right": "79/112",
 "by_kind": {
  "text": {
   "n": 32,
   "right": 32,
   "escalated": 0,
   "wrong_not_escalated": 0
  },
  "voice": {
   "n": 16,
   "right": 10,
   "escalated": 14,
   "wrong_not_escalated": 0
  },
  "photo": {
   "n": 32,
   "right": 27,
   "escalated": 1,
   "wrong_not_escalated": 5
  },
  "pdf": {
   "n": 32,
   "right": 32,
   "escalated": 0,
   "wrong_not_escalated": 0
  }
 },
 "by_lang": {
  "en": {
   "n": 32,
   "right": 32,
   "escalated": 6,
   "wrong_not_escalated": 0
  },
  "hinglish": {
   "n": 24,
   "right": 24,
   "escalated": 1,
   "wrong_not_escalated": 0
  },
  "hi": {
   "n": 24,
   "right": 24,
   "escalated": 0,
   "wrong_not_escalated": 0
  },
  "mr": {
   "n": 32,
   "right": 21,
   "escalated": 8,
   "wrong_not_escalated": 5
  }
 },
 "reasons": {
  "missing_rate": 12,
  "no_lines": 2,
  "ungrounded": 3,
  "rate_disagrees": 3
 },
 "escalated": "15/112",
 "wrong_and_not_escalated": [
  [
   "J025",
   "photo",
   "mr",
   [
    66800.0
   ],
   55800.0
  ],
  [
   "J026",
   "photo",
   "mr",
   [
    66800.0
   ],
   55800.0
  ],
  [
   "J081",
   "photo",
   "mr",
   [
    66800.0
   ],
   55800.0
  ],
  [
   "J109",
   "photo",
   "mr",
   [
    66800.0
   ],
   55800.0
  ],
  [
   "J110",
   "photo",
   "mr",
   [
    66800.0
   ],
   55800.0
  ]
 ],
 "escalated_but_right": 9
}
```
