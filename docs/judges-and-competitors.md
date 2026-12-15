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

Prices are the source's and vary by source; none was verified by us. "Not stated" means the pages we read are silent.
Deeper notes and more products are in [prior-art.md](prior-art.md).

| Product | What it does | For whom | Pricing (public) | What Molbhav handles that it, as far as the pages say, does not |
|---|---|---|---|---|
| [Pactum](https://pactum.com/) | AI negotiation of supplier contracts; "Autonomous procurement" digital workers, human makes the final call ([Fortune](https://fortune.com/2021/04/27/a-i-startup-pactum-negotiating-software-saving-walmart-money/)) | Large enterprises: Walmart, Wesco, Maersk named; "50+ global enterprises" | Contact sales ([Toolradar](https://toolradar.com/tools/pactum-ai/pricing)) | WhatsApp, Indian languages, voice/photo/PDF quotes, small buyers: not stated on pages we read |
| [Procol](https://www.procol.ai/) (India) | Buyer-side agents, including a Negotiation Agent, supplier discovery, approval routing; Gmail, Outlook, Teams, Slack integrations | Indian mid/large enterprises | No plan prices found ([TrustRadius](https://www.trustradius.com/products/procol/pricing)) | WhatsApp is not on its integration list; photo/voice/PDF quote reading and local languages: not stated |
| [Peakflo](https://peakflo.co/) | Payables and receivables automation; WhatsApp AI agent and vendor portal; bills as photos; approval hierarchies | Finance teams, India and SEA | Listed from US$499 a month ([G2](https://www.g2.com/products/peakflo/pricing)); one review says its page now routes to sales ([xpay](https://www.xpay.sh/saas-pricing/peakflo-co/)) | It handles invoices after the buy; it does not say it asks suppliers for quotes or bargains |
| [Hostinger procurement agent](https://www.hostinger.com/pk/procurement-ai-agent) | Drafts RFQs, compares quotes, gives negotiation talking points; WhatsApp connectable | Small buyers | Not read | Prepares; does not say it negotiates or computes landed cost with GST, freight and credit |
| [Infra.Market](https://inc42.com/startups/how-infra-market-is-using-tech-to-bring-the-unorganized-real-estate-and-construction-materials-industry-online) | B2B construction-materials marketplace and own brands (profile dated about 2019) | Contractors, developers | Not stated | It sells material; Molbhav compares the quotes a buyer's own suppliers send and negotiates with them |
| [Meta Business AI on WhatsApp](https://about.fb.com/news/2026/05/introducing-business-ai-on-whatsapp-for-small-businesses-in-india/), [Haptik](https://www.businesstoday.in/technology/news/story/haptik-launches-whatsapp-ai-agents-for-smbs-starting-at-rs10000-492296-2025-09-04) | WhatsApp agents answering customers; Haptik from ₹10,000, "22 Indian languages" | Sellers | Haptik per its launch article | These sit on the sell side; Molbhav is the buyer's agent |
| [IndiaMART](https://www.indiamart.com/) | Marketplace, "Post Your Requirement" | Buyers and sellers | Not stated | Discovery, not quote reading, comparison or bargaining |

Gaps in this research: no source named the judges; Zetwerk, BuildersMART and Material Depot returned nothing useful;
we did not trial any product. One Substack post describes an AI marketplace that delivers construction materials
over WhatsApp ([source](https://cutstruct.substack.com/p/ai-powered-marketplace-delivering)); we did not assess it.
