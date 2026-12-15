# Judges and competitors

Research from public pages only, read 2026-12-15. Nothing was contacted or posted. Third-party figures are the
source's, not ours; our own claims point to a file.

## 1. Who the judges are: not published

No public page names the Infer-a-Thon judges. We read the organisers' and listing pages; none has a judge, jury,
mentor or panel name:

- [Geek Room event page](https://www.geekroom.co.in/event/infer-a-thon): "Mentoring and evaluation follow on 12 December"; finalists are "top 5 per track".
- [Luma](https://luma.com/f7ef30j2): hosts Geek Room, Superlinked and Alexandra Gyetvai (no role or company given); "Evaluation and feedback from technical experts".
- [Internshala](https://internshala.com/competitions/infer-a-thon-with-superlinked/), [Web3Voyager](https://web3voyager.com/event/infer-a-thon), [VibeCodingList](https://vibecodinglist.com/vibe-jams/infer-a-thon-superlinked-december-2026-ai-agent-hackathon): no names.
- Searches for a finalist or jury announcement returned nothing for this event.

So we cannot list judges, roles or what they have said. Do not put names in the deck from guesswork. When the
finalist announcement or the finals invite names them, add each judge's public role and posts here, from their own
pages. Until then, prepare for the evaluator the organisers describe: "technical experts" from Superlinked (a
vector-search / inference company whose SIE we use) and Geek Room.

What the organisers say they care about (Luma, Web3Voyager; criteria "will be released on December 5", and we do not
have a copy beyond the brief in the repo):

| Stated value | Words on the page |
|---|---|
| The agent itself | "Focus on the agent. The quality of your agent, its capabilities, reasoning, and ability to solve the given problem will matter." |
| Working software | "Build something functional." |
| Not a wrapper | "Build beyond basic LLM wrappers"; "functional agents, not basic LLM wrappers or collections of prompts" |
| Originality | "Originality matters." |
| SIE used for real | "Use SIE meaningfully." |

## 2. Likely questions and our answer

Money, bluffing and approval questions are in [judge-qa.md](judge-qa.md). These are the ones the stated values add.

| Question | Short answer | Proof |
|---|---|---|
| Is this just an LLM wrapper? | No. Money, limits, matching thresholds, the claim check and the approval gate are plain code; models read messages and nothing they say becomes a number or a send without a check. | [`src/molbhav/ledger/landed.py`](../src/molbhav/ledger/landed.py), [`src/molbhav/negotiate/claims.py`](../src/molbhav/negotiate/claims.py), [`src/molbhav/policy/rules.py`](../src/molbhav/policy/rules.py) |
| Where is SIE used, and would it work without it? | Reading photos, PDFs and voice, extraction, embeddings and reranking for catalogue matching, intent and the guard screen. A per-component note says which call goes where and what each costs. | [`bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](../bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md) |
| Does it work on real inputs, not your own synthetic ones? | We ran six real public rate pages (dealer lists, a Hindi news rate post, as text, a screenshot and a PDF) against hand labels written first. The first run had Claude read every one because Gemma missed the hedge window; a warm re-run is a second section. Field and match counts are in the file. They are rate lists, not supplier quotation PDFs or slips; we say so. | [`bench/results/real-quotes-2026-12-15/SUMMARY.md`](../bench/results/real-quotes-2026-12-15/SUMMARY.md), [`src/molbhav/sie/real_quotes.py`](../src/molbhav/sie/real_quotes.py) |
| What does it get wrong? | Cold start on the Serverless Gemma replica: the warm call's deadline was too short and failed; now fixed and tested. Table rows that omit the grade give no SKU, so the agent asks. A 28 mm "Price on Request" row yields a line with no rate, never an invented price. | same `SUMMARY.md`; [`tests/sie/test_warm_gemma_deadline.py`](../tests/sie/test_warm_gemma_deadline.py) |
| How fast is a turn? | Measured from rehearsal runs, with the critical path split by stage. | [`bench/results/turn-latency-2026-12-15/SUMMARY.md`](../bench/results/turn-latency-2026-12-15/SUMMARY.md) |
| What is original here? | Buying from strangers: a quote arrives as text, voice, photo or PDF; it becomes one landed cost per unit; the bargaining stays inside limits and every claim in a message is checked against a record. | [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/judge-qa.md`](judge-qa.md) |
| Can it be tried? | The demo and console run on simulated suppliers; real WhatsApp numbers are used only if the owner sets up a test number. | [`docs/whatsapp-setup.md`](whatsapp-setup.md) |

## 3. Competitors

Prices are the source's, vary by source and were not verified by us. "Not stated" means the pages we read are silent.
Deeper notes and more products are in [prior-art.md](prior-art.md).

| Company | Who it is for | What it handles | Languages / WhatsApp | Price (public) | Source |
|---|---|---|---|---|---|
| Pactum | Large enterprises (Walmart, Wesco, Maersk named) | AI negotiation of supplier contracts; human makes final call | Not stated | Contact sales | https://pactum.com/ ; https://toolradar.com/tools/pactum-ai/pricing |
| Procol (India) | Indian mid and large enterprises | Buyer agents: negotiation, supplier discovery, approval routing | Gmail, Outlook, Teams, Slack; WhatsApp not listed | No plan prices found | https://www.procol.ai/ |
| Peakflo | Finance teams, India and SEA | Payables and receivables automation; vendor portal, bills as photos | WhatsApp AI agent | From US$499 a month (G2); one review says contact sales | https://peakflo.co/ ; https://www.g2.com/products/peakflo/pricing |
| Hostinger procurement agent | Small buyers | Drafts RFQs, compares quotes, writes negotiation talking points | WhatsApp connectable; languages not stated | Not read | https://www.hostinger.com/pk/procurement-ai-agent |
| Infra.Market | Contractors and developers | Construction-materials marketplace and own brands | Not stated | Not stated | https://inc42.com/startups/how-infra-market-is-using-tech-to-bring-the-unorganized-real-estate-and-construction-materials-industry-online |
| Haptik / Meta Business AI | Sellers answering customers | Customer-query agents on WhatsApp | Haptik: "22 Indian languages"; Meta: Indian languages | Haptik from ₹10,000 | https://www.businesstoday.in/technology/news/story/haptik-launches-whatsapp-ai-agents-for-smbs-starting-at-rs10000-492296-2025-09-04 ; https://about.fb.com/news/2026/05/introducing-business-ai-on-whatsapp-for-small-businesses-in-india/ |
| IndiaMART | Buyers and sellers | Marketplace; post a requirement | Hindi site; WhatsApp not stated | Not stated | https://www.indiamart.com/ |
| Molbhav | Small Indian business owners buying from strangers | Reads text, photo, PDF quotes (voice: Hindi, English); one landed cost; bargains within limits; owner approves | English, Hinglish, Hindi, Marathi; WhatsApp-style chat (simulated suppliers), bridge for test numbers | Not priced (hackathon entry) | docs/judge-qa.md ; docs/ARCHITECTURE.md |

**Competitor line:** Others negotiate or automate for large enterprises, or serve sellers; none we read reads photo and PDF quotes and bargains in Indian languages.

What Molbhav handles that these pages do not state: WhatsApp-style bargaining in Hindi and Marathi (simulated suppliers by default), photo and PDF quote reading, voice notes in Hindi and English, and a landed cost with GST, freight and credit. "Not stated" is not "absent"; we did not trial any product.

Gaps in this research: no source named the judges; Zetwerk, BuildersMART and Material Depot returned nothing useful;
we did not trial any product. One Substack post describes an AI marketplace that delivers construction materials
over WhatsApp ([source](https://cutstruct.substack.com/p/ai-powered-marketplace-delivering)); we did not assess it.
