# Prior art

Last checked 2026-12-01. Every claim is what the linked public page says. We did not use or trial
any of these products. Quotes are short; figures are the vendor's or a journalist's, not ours, and
say who stated them. "Not stated" means the pages we read are silent, not that the feature is absent.

## Pactum (the closest product anywhere we found)

- What it is: per [Fortune, 2021-04-27](https://fortune.com/2021/04/27/a-i-startup-pactum-negotiating-software-saving-walmart-money/),
  it uses "artificial intelligence and a chatbot interface to automate contract negotiations", aimed at
  the "long tail" of suppliers. Customers named there: Walmart, Wesco International, Maersk (trialing).
  The current [home page](https://pactum.com/) sells "Autonomous procurement" as AI "digital workers" for
  indirect procurement that "take every request from intake to purchase order", run in Coupa, SAP Ariba
  or via API, and says "Your team makes the final call" at contract award. "Trusted by 50+ global enterprises."
- Humans: Fortune says Pactum's negotiation experts set targets, trade-offs and "red lines that the
  company cannot cross" at setup.
- Numbers (all claims, none audited by us): Pactum's cofounder told Fortune 2.8% to 6.8% profitability
  gain per Walmart supplier deal; [Engadget, 2023-04-28](https://www.engadget.com/walmarts-suppliers-would-rather-negotiate-with-ai-than-a-human-162131831.html)
  reports "three percent" average savings (attributed to the HBR case) and that Walmart says three in four
  suppliers prefer the AI to a human; Pactum's own site claims 11% average saving on competed buys.
- The [HBR case](https://store.hbr.org/product/pactum-s-ai-in-contract-negotiations-walmart-and-maersk/TB0756)
  "Pactum's AI in Contract Negotiations: Walmart and Maersk" was only readable as a store listing, not the full text.
- Not stated on any page we read: WhatsApp or voice as channels, supported languages, voice-note,
  photo or PDF inputs, and any small-business offering. Subpages (pricing, integrations, security) were not read.

## Enterprise procurement agents

| Product | What its page says | Not stated / not read |
|---|---|---|
| [Keelvar](https://keelvar.com/) | FAQ: AI agents "engage suppliers, run the negotiation, analyze bids, and recommend an award — with humans setting the rules and approving outcomes." | Channels, languages |
| [Fairmarkit](https://fairmarkit.com/) | "AI Agents for Autonomous Sourcing"; an Evaluation Agent that "analyzes bids and negotiates savings"; supplier quoting suite. | Channels beyond the portal, languages, approval |
| [Arkestro](https://arkestro.com/) | "Predictive procurement platform"; "leads with data-backed offers before suppliers quote". | Whether it negotiates by itself |
| [Procol](https://www.procol.ai/) (India) | Buyer-side agents including a "Negotiation Agent", supplier discovery and approval routing; says strategic negotiation "will benefit from human insight". Integrations listed: Gmail, Outlook, Teams, Slack, Google Chat, Apple Mail. | WhatsApp is not on its integration list; languages; voice/photo/PDF |
| GEP Qi | Pages returned 403 to us; a search snippet says GEP describes a Negotiation Agent that recommends counteroffers (vendor claim, unread). | Everything, because we could not read it |

## Indian WhatsApp commerce and procurement tools

| Product | Side | What its page says | Negotiates with suppliers? |
|---|---|---|---|
| [Peakflo](https://peakflo.co/) | Buyer finance | Back-office automation; WhatsApp AI agent and vendor portal; bills sent as photos on WhatsApp; approval hierarchies. | Not mentioned |
| [Hostinger procurement agent](https://www.hostinger.com/pk/procurement-ai-agent) | Buyer | Drafts RFQs, compares quotes, writes supplier emails, gives "talking points" to prepare to negotiate; WhatsApp is listed as a connectable app; "approve it when you're ready". | Prepares, does not say it negotiates |
| [Meta Business AI, India](https://about.fb.com/news/2026/05/introducing-business-ai-on-whatsapp-for-small-businesses-in-india/) (2026-05) | Seller | Replies to customers, "all native Indian languages", owner can take over; UPI payment in chat "starting soon". | No (sells to customers) |
| [Haptik WhatsApp agents](https://www.businesstoday.in/technology/news/story/haptik-launches-whatsapp-ai-agents-for-smbs-starting-at-rs10000-492296-2025-09-04) (2025-09) | Seller | SMB customer-query agents from ₹10,000, "22 Indian languages". | No |
| [Interakt](https://interakt.shop/), [Zoko](https://zoko.io/) | Seller | WhatsApp marketing, CRM and AI agents (Interakt); WhatsApp commerce for Shopify brands (Zoko). | No |
| [IndiaMART](https://www.indiamart.com/) | Marketplace | "Post Your Requirement"; image upload to find matching suppliers (discovery, not quote reading); Hindi site. | Not mentioned |
| [OfBusiness](https://www.ofbusiness.com/), [Udaan](https://www.udaan.com/), [Moglix](https://www.moglix.com/), [Bizongo](https://www.bizongo.com/), [Jumbotail](https://www.jumbotail.com/), [mjunction](https://www.mjunction.in/) | Marketplace / e-auction | SME and retailer ordering, financing, RFQ, vendor digitisation, e-auctions. mjunction's negotiation is competitive e-auction bidding. | No agent negotiation described |

Not read: Flipkart with Sarvam's voice-led wholesale ordering on WhatsApp (page returned HTTP 500; a search
snippet describes ordering, not supplier negotiation), Interakt's pages in full, business.moglix.com, Haptik's own site.

## SupplierLoop and open-source prototypes

- SupplierLoop: we found no product or repository. `supplierloop.com` redirects to a parked GoDaddy "for sale"
  page, `supplierloop.ai` and `.io` do not resolve, and the GitHub organisation `supplierloop` exists with no public
  repositories and no public members (checked 2026-12-01). Nothing else is findable by us.
- [NegotiateAI](https://huggingface.co/spaces/prasanthdj8/negotiateai-openenv/blob/main/Blog.md): an adversarial
  procurement arena on OpenEnv where an agent picks among seven actions against adversarial suppliers; authors
  trained a small model with GRPO and report small gains. A training environment, not a deployed buyer.
- [addy1997/procurement-agent](https://github.com/addy1997/procurement-agent): an AWS Lambda multi-agent
  supervisor with sub-agents including contract negotiation (per its README).

## Where this leaves Molbhav

The closest product is Pactum: an enterprise, buyer-side negotiator that, on the pages we read, works through a chat
interface and procurement-system integrations, with the buyer's red lines set up front and the team making the
final call. Procol is the closest Indian buyer-side agent, and Peakflo and Hostinger cover the WhatsApp photo and RFQ
pieces, but none of the pages we read describes an agent that sits in a small buyer's own WhatsApp, reads
suppliers' Hindi, Marathi and Hinglish texts, voice notes, handwritten-slip photos and PDF quotations into typed
lines, matches messy item names to the owner's catalogue with a confidence margin and asks when unsure, computes
a comparable landed cost in code, bargains in each supplier's language inside the owner's limits, blocks any
message whose claims aren't backed by a record, and waits for the owner before committing money. That is the
claim, worded as "on the pages we read"; we could not try Pactum or the others, so we do not claim ours bargains better.
