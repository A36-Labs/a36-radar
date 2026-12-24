# Radar feed checks

Update 2026-12-17: the registry has since grown to 91 sources, and NCSC UK and NASA News are approved for cleared copy within their scoped rights. The table below is the original 2026-12-16 register and is kept as history.

The bot-only `HEADLINE_LINK_ENABLED` gate defaults to off. It allows fresh, relevant entries from any enabled source to post with only the category, headline, source name, publication time and original canonical link. Paused feeds remain excluded. The mode keeps publisher access rules and the cleared-copy and shared-news rights checks. See the [five-minute schedule and polling limits](README.md#scheduling-and-costs).

One supervised discovery sample on 2026-12-16 UTC. Only the feed and robots policy were requested. Each listed endpoint passed the current access check and returned HTTP 200 with at least one same-domain, timezone-dated entry within 30 days. Counts cover up to 35 items per feed. Fresh means the ordinary 14-hour news window, before editorial filtering. A single observation cannot establish ongoing reliability.

**No live approvals.** This register preserves the original discovery sample. Of 62 feeds, 50 passed that sample. Twelve were already paused. A further nine now have access holds, leaving 41 discovery-enabled. See the [offline approval proposal](APPROVAL_PROPOSAL.md).

## Publisher decisions on 2026-12-16

Each row links to publisher terms, an official licensing statement or the best available publisher page when no applicable policy could be verified. Unverified references are research leads only. One row groups shared terms. Separate rows distinguish materially different properties such as PSF blogs and Apple websites. Counts are by feed.

- **Permitted (12)** means a documented path exists for the specified first-party material only. One SEC feed remains paused. No feed has blanket approval.
- **Restricted (20)** means access, format, attribution or use conditions prevent the proposed distribution as designed.
- **Unverified (30)** means no applicable affirmative grant was confirmed. This includes inaccessible policies and terms limited to other products. Never infer rights from robots, public code, availability, RSS or attribution alone.
- All usable items require a named publisher, author when available, the original canonical article link and all applicable license notices. For blocked rows no attribution alone is sufficient. Keep all delivery and shared exports closed until item review is enforceable.
- Additional discovery holds cover Crunchbase News, OpenAI, TechCabal, Startup Daily, JetBrains, Access Now, Grafana, Elastic and Apple Machine Learning. OpenAI is a precaution pending scope clarification. These decisions do not erase prior discovery evidence.
- Review supplements include [BIS speeches](https://www.bis.org/speeches/central-bank/download), [Access Now media policy](https://www.accessnow.org/trademarks-copyright-and-media-usage/), [Optech podcast exception](https://bitcoinops.org/en/podcast/), [PSF website legal notice](https://www.python.org/about/legal/) and [Federal Reserve RSS](https://www.federalreserve.gov/feeds/feeds.htm). Recheck terms at acceptance and upon policy changes.

| Feed or publisher group | Decision | Official source | Conditions and exclusions |
| --- | --- | --- | --- |
| TechCrunch Startups, TechCrunch AI | Restricted | [Reference](https://techcrunch.com/rss-terms-of-use/) | Credit TechCrunch and retain full links. Feed display only, no modification or ads. Original rewrites need separate clearance. |
| Crunchbase News | Restricted | [Reference](https://about.crunchbase.com/terms-of-service/) | Automated collection restricted. Data snapshot licenses do not clear news articles. |
| VentureBeat AI | Unverified | [Reference](https://venturebeat.com/terms-of-service) | Terms page did not establish a news syndication grant. |
| Y Combinator | Unverified | [Reference](https://www.ycombinator.com/legal) | Legal page did not establish blog reuse. Hacker News discussions are insufficient. |
| MIT Technology Review | Restricted | [Reference](https://www.technologyreview.com/privacy-terms-of-service-policies/) | Syndication, modification and distribution need permission. |
| Ars Technica | Unverified | [Reference](https://arstechnica.com/uncategorized/2009/01/rss-feeds/) | Feed announcement only. External feed host and current reuse terms unresolved. |
| GitHub Blog | Unverified | [Reference](https://github.blog/) | No blog-wide grant established. Repository licenses do not cover editorial posts. |
| Stack Overflow Blog | Permitted | [Reference](https://stackoverflow.blog/cc-by-sa/) | Only articles explicitly listed or marked CC BY-SA 4.0. Credit author and Stack Overflow, link license, label changes and share adaptations alike. Exclude podcasts and unmarked posts. |
| BleepingComputer | Restricted | [Reference](https://www.bleepingcomputer.com/terms-of-use/) | Copying, archiving and broadcasting restricted. Require written clearance. |
| The Hacker News | Unverified | [Reference](https://thehackernews.com/p/about-us.html) | No main-site grant established. Awards terms and external feed hosting do not clear reuse. |
| CoinDesk | Restricted | [Reference](https://www.coindesk.com/terms) | Personal use limits. No independent republication or modifications without clearance. |
| Decrypt | Unverified | [Reference](https://decrypt.co/terms-of-service) | Rights reserved to owners. Submission licenses grant rights to Decrypt, not Radar. |
| Cointelegraph | Restricted | [Reference](https://cointelegraph.com/terms-and-privacy) | Redistribution and automated content pipelines restricted. Maintain editorial pause. |
| SEC Press Releases | Permitted | [Reference](https://www.sec.gov/about/webmaster-frequently-asked-questions) | US government-authored releases only. Credit SEC, omit third-party items. Paused for access, outside pilot. |
| OpenAI | Unverified | [Reference](https://openai.com/policies/terms-of-use/) | Individual services terms restrict extraction. RSS scope unresolved, pause pending explicit feed clearance. |
| MIT News | Restricted | [Reference](https://news.mit.edu/terms-of-use) | Web reprints require headline, subheading, byline, linked MIT News credit and a prescribed footer with homepage link. Does not clear Radar digest format. |
| Ethereum Foundation | Unverified | [Reference](https://blog.ethereum.org/) | No confirmed license for Foundation blog posts. Other Ethereum projects have different rights. |
| Stripe | Unverified | [Reference](https://stripe.com/legal/ssa) | Service terms do not establish permission to republish blog material. |
| ECB | Permitted | [Reference](https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html) | Use accurate unsigned institutional releases only. Cite ECB, disclose edits, direct unframed link. Exclude signed work, licensed data and paid distribution. |
| Cloudflare | Unverified | [Reference](https://www.cloudflare.com/website-terms/) | Contributor grant to Cloudflare does not authorize third-party blog reuse. |
| Hugging Face | Unverified | [Reference](https://github.com/huggingface/blog) | Open contribution process alone gives no blanket grant for author posts or model assets. |
| Google Research, Google Open Source | Unverified | [Reference](https://policies.google.com/terms) | Google Research and Google Open Source blogs lack a confirmed blanket grant. Dataset and code licenses do not establish one. |
| TechCabal | Restricted | [Reference](https://techcabal.com/terms-use/) | Personal use only. Automated collection and storage prohibited. |
| Startup Daily | Restricted | [Reference](https://www.startupdaily.net/terms-conditions/) | Personal access, storage and adaptation limits. Require permission. |
| LatAm List | Unverified | [Reference](https://latamlist.com/) | No editorial redistribution policy established. |
| Seedcamp | Unverified | [Reference](https://seedcamp.com/) | No license established for articles or founder contributions. |
| Python Insider | Restricted | [Reference](https://blog.python.org/) | CC BY-NC-SA 3.0. Credit, noncommercial use and share-alike required. Business use unresolved. |
| Rust Blog | Permitted | [Reference](https://github.com/rust-lang/blog.rust-lang.org) | Blog explicitly dual licensed. Use MIT option for covered posts, credit named authors and retain required copyright and permission notices. Exclude external assets. |
| Go Blog | Permitted | [Reference](https://go.dev/copyright) | CC BY 4.0 unless excepted. Credit author and Go team, link license and mark changes. Exclude code. |
| NCSC UK | Permitted | [Reference](https://www.ncsc.gov.uk/section/about-this-website/terms-and-conditions) | Crown material only. Credit UK NCSC and link OGL v3. Exclude third-party text, logos and personal information. |
| NASA News | Permitted | [Reference](https://www.nasa.gov/nasa-brand-center/images-and-media/) | Factual informational news only. Cite NASA. Exclude third-party matter, endorsements, logos, media and marketing. |
| Bitcoin Core | Unverified | [Reference](https://github.com/bitcoin-core/bitcoincore.org/blob/master/LICENSE) | Website MIT file does not unambiguously identify the current feed articles as licensed text. |
| BIS Speeches | Restricted | [Reference](https://www.bis.org/terms_conditions.htm) | General redistribution limited to noncommercial use. Limited extracts need BIS credit and original link. Guest speech ownership unresolved. |
| Federal Reserve | Permitted | [Reference](https://www.federalreserve.gov/disclaimer.htm) | Board-authored public-domain releases only. Cite Board of Governors of the Federal Reserve System. Omit third-party works and seals. |
| Disrupt Africa | Unverified | [Reference](https://disruptafrica.com/) | Copyright notice without a verified syndication grant. |
| SiliconANGLE | Restricted | [Reference](https://siliconangle.com/terms-of-use/) | Redistribution requires specific designation. No clearance for rewritten feed content. |
| Sifted | Unverified | [Reference](https://sifted.eu/privacy-policy) | Privacy notice alone is insufficient. No applicable editorial license confirmed. |
| Open Source Initiative | Unverified | [Reference](https://opensource.org/tos) | Contributor permissions benefit OSI. Current site-wide outbound license for articles unresolved. |
| Open Knowledge Foundation | Permitted | [Reference](https://blog.okfn.org/) | CC BY 4.0 for covered blog text. Credit named authors and foundation, label changes and link license. Exclude externally licensed reports. |
| Node.js | Unverified | [Reference](https://github.com/nodejs/nodejs.org/blob/main/LICENSE) | Website software and documentation MIT notice alone does not establish rights to every blog contribution. |
| JetBrains | Restricted | [Reference](https://www.jetbrains.com/legal/docs/company/useterms/) | Automated harvesting and republication restricted. Require explicit feed exception. |
| Django | Unverified | [Reference](https://www.djangoproject.com/weblog/) | No news-text license confirmed. Django code and trademark terms are separate. |
| Wikimedia Diff | Permitted | [Reference](https://diff.wikimedia.org/about/) | Default CC BY-SA 4.0. Credit contributors and Diff, link license, identify changes, share adaptations alike. Exclude exceptions and media. |
| PostgreSQL | Unverified | [Reference](https://www.postgresql.org/about/policies/news-and-events/) | Submission review does not establish downstream rights for community or vendor announcements. |
| Zcash Foundation | Unverified | [Reference](https://zfnd.org/copyright-policy/) | Takedown process only. Historical repository license scope for current posts unresolved. |
| Bitcoin Optech | Permitted | [Reference](https://github.com/bitcoinops/bitcoinops.github.io) | Optech declares its own documentation public domain. Credit Bitcoin Optech. Original newsletter text only, exclude podcasts, transcripts and quoted material. |
| Schneier on Security | Unverified | [Reference](https://www.schneier.com/crypto-gram/archives/2023/0615.html) | Whole newsletter reprint terms do not clear blog excerpts or syndicated essays. |
| SpaceNews | Unverified | [Reference](https://spacenews.com/) | No verified editorial grant. Employment site rules are out of scope. |
| Tezos | Unverified | [Reference](https://spotlight.tezos.com/) | Copyright notice only. No applicable blog license established. |
| JAXA | Restricted | [Reference](https://global.jaxa.jp/policy.html) | Business use requires prior permission. Press exception not assumed. |
| Reserve Bank of Australia | Restricted | [Reference](https://www.rba.gov.au/copyright/index.html) | CC BY 4.0 with RBA credit for covered work. Cash rate and data exclusions plus section 8 third-party website link restriction require clarification for Telegram. |
| Berkeley AI Research | Unverified | [Reference](https://bair.berkeley.edu/blog/) | No blanket text license confirmed. Research papers and code have separate terms. |
| Balderton Capital | Unverified | [Reference](https://www.balderton.com/legal/legal-information/) | Ownership reserved to Balderton or licensors. No editorial reuse grant established. |
| European Digital Rights | Permitted | [Reference](https://edri.org/our-work/edrigramprivacy/) | Site footer states CC BY 4.0 unless excepted. Credit EDRi and author, link license, mark edits. Confirm current item notice. |
| Python Software Foundation | Unverified | [Reference](https://pyfound.blogspot.com/) | PSF main website terms and Python Insider notice do not establish rights for this separate blog. |
| Access Now | Restricted | [Reference](https://www.accessnow.org/access-nows-website-terms-of-use/) | Automated access prohibited. Media licenses do not override the access restriction. |
| Grafana | Restricted | [Reference](https://grafana.com/legal/terms/) | Spidering and harvesting restricted. No approved feed exception. |
| Elastic | Restricted | [Reference](https://www.elastic.co/legal/terms-of-use) | Site retrieval and republication restricted. Software licenses are separate. |
| WebKit | Unverified | [Reference](https://webkit.org/terms-of-use/) | Apple contributor and software-project rights do not establish third-party rights to blog articles. |
| Apple Machine Learning | Restricted | [Reference](https://www.apple.com/legal/internet-services/terms/site.html) | Automated collection and republication restricted. No research blog exception established. |

## Discovery evidence

| Feed | Checked UTC | Latest entry UTC | Dated | Fresh |
| --- | --- | --- | ---: | ---: |
| [Access Now](https://www.accessnow.org/feed/) | 2026-12-16 11:28 | 2026-12-15 09:00 | 15 | 0 |
| [Apple Machine Learning](https://machinelearning.apple.com/rss.xml) | 2026-12-16 11:28 | 2026-12-10 00:00 | 10 | 0 |
| [BIS Speeches](https://www.bis.org/doclist/cbspeeches.rss) | 2026-12-16 11:25 | 2026-12-16 00:00 | 35 | 4 |
| [Balderton Capital](https://www.balderton.com/feed/) | 2026-12-16 11:28 | 2026-12-08 08:30 | 15 | 0 |
| [Berkeley AI Research](https://bair.berkeley.edu/blog/feed.xml) | 2026-12-16 11:26 | 2026-12-14 09:00 | 10 | 0 |
| [Bitcoin Core](https://bitcoincore.org/en/rss.xml) | 2026-12-16 11:25 | 2026-11-20 05:00 | 35 | 0 |
| [Bitcoin Optech](https://bitcoinops.org/feed.xml) | 2026-12-16 11:26 | 2026-12-15 00:00 | 10 | 0 |
| [Crunchbase News](https://news.crunchbase.com/feed/) | 2026-12-16 11:25 | 2026-12-15 19:09 | 10 | 0 |
| [Decrypt](https://decrypt.co/feed) | 2026-12-16 11:25 | 2026-12-15 22:32 | 35 | 1 |
| [Disrupt Africa](https://disruptafrica.com/feed/) | 2026-12-16 11:26 | 2026-12-16 10:01 | 10 | 4 |
| [Django](https://www.djangoproject.com/rss/weblog/) | 2026-12-16 11:26 | 2026-12-10 20:06 | 10 | 0 |
| [ECB](https://www.ecb.europa.eu/rss/press.html) | 2026-12-16 11:25 | 2026-12-14 16:40 | 15 | 0 |
| [Elastic](https://www.elastic.co/blog/feed) | 2026-12-16 11:28 | 2026-12-15 00:00 | 35 | 0 |
| [European Digital Rights](https://edri.org/feed/) | 2026-12-16 11:28 | 2026-12-15 10:43 | 20 | 0 |
| [Federal Reserve](https://www.federalreserve.gov/feeds/press_all.xml) | 2026-12-16 11:25 | 2026-12-11 16:00 | 20 | 0 |
| [Go Blog](https://go.dev/blog/feed.atom) | 2026-12-16 11:25 | 2026-12-14 00:00 | 10 | 0 |
| [Google Open Source](https://opensource.googleblog.com/feeds/posts/default?alt=rss) | 2026-12-16 11:26 | 2026-12-15 19:30 | 25 | 0 |
| [Google Research](https://research.google/blog/rss/) | 2026-12-16 11:25 | 2026-12-15 20:59 | 35 | 0 |
| [Grafana](https://grafana.com/blog/index.xml) | 2026-12-16 11:28 | 2026-12-10 16:54 | 10 | 0 |
| [Hugging Face](https://huggingface.co/blog/feed.xml) | 2026-12-16 11:25 | 2026-12-15 18:00 | 35 | 0 |
| [JAXA](https://global.jaxa.jp/rss/press.rdf) | 2026-12-16 11:26 | 2026-12-16 02:00 | 18 | 1 |
| [JetBrains](https://blog.jetbrains.com/feed/) | 2026-12-16 11:26 | 2026-12-16 07:37 | 12 | 1 |
| [LatAm List](https://latamlist.com/feed/) | 2026-12-16 11:25 | 2026-12-15 19:29 | 10 | 0 |
| [NASA News](https://www.nasa.gov/news-release/feed/) | 2026-12-16 11:25 | 2026-12-16 05:05 | 10 | 3 |
| [NCSC UK](https://www.ncsc.gov.uk/api/1/services/v1/all-rss-feed.xml) | 2026-12-16 11:25 | 2026-12-09 12:00 | 20 | 0 |
| [Node.js](https://nodejs.org/en/feed/blog.xml) | 2026-12-16 11:26 | 2026-12-09 23:46 | 35 | 0 |
| [Open Knowledge Foundation](https://blog.okfn.org/feed/) | 2026-12-16 11:26 | 2026-12-09 19:19 | 10 | 0 |
| [Open Source Initiative](https://opensource.org/feed) | 2026-12-16 11:26 | 2026-12-14 17:12 | 10 | 0 |
| [OpenAI](https://openai.com/news/rss.xml) | 2026-12-16 11:25 | 2026-12-16 00:00 | 35 | 1 |
| [PostgreSQL](https://www.postgresql.org/news.rss) | 2026-12-16 11:26 | 2026-12-15 00:00 | 10 | 0 |
| [Python Insider](https://blog.python.org/feeds/posts/default) | 2026-12-16 11:25 | 2026-12-15 00:00 | 35 | 0 |
| [Python Software Foundation](https://pyfound.blogspot.com/feeds/posts/default) | 2026-12-16 11:28 | 2026-12-01 13:57 | 25 | 0 |
| [Reserve Bank of Australia](https://www.rba.gov.au/rss/rss-cb-media-releases.xml) | 2026-12-16 11:26 | 2026-12-10 05:45 | 1 | 0 |
| [Rust Blog](https://blog.rust-lang.org/feed.xml) | 2026-12-16 11:25 | 2026-11-27 00:00 | 10 | 0 |
| [Schneier on Security](https://www.schneier.com/feed/atom/) | 2026-12-16 11:26 | 2026-12-15 12:03 | 10 | 0 |
| [Seedcamp](https://seedcamp.com/feed/) | 2026-12-16 11:25 | 2026-12-11 16:50 | 9 | 0 |
| [Sifted](https://sifted.eu/feed) | 2026-12-16 11:26 | 2026-12-16 11:11 | 24 | 5 |
| [SiliconANGLE](https://siliconangle.com/feed/) | 2026-12-16 11:26 | 2026-12-16 11:00 | 30 | 6 |
| [SpaceNews](https://spacenews.com/feed/) | 2026-12-16 11:26 | 2026-12-12 01:10 | 8 | 0 |
| [Stack Overflow Blog](https://stackoverflow.blog/feed/) | 2026-12-16 11:25 | 2026-12-15 08:40 | 35 | 0 |
| [Startup Daily](https://www.startupdaily.net/feed/) | 2026-12-16 11:25 | 2026-12-15 22:23 | 10 | 1 |
| [Stripe](https://stripe.com/blog/feed.rss) | 2026-12-16 11:25 | 2026-12-15 00:00 | 10 | 0 |
| [TechCabal](https://techcabal.com/feed/) | 2026-12-16 11:25 | 2026-12-16 10:08 | 10 | 8 |
| [TechCrunch AI](https://techcrunch.com/category/artificial-intelligence/feed/) | 2026-12-16 11:25 | 2026-12-16 03:42 | 20 | 4 |
| [TechCrunch Startups](https://techcrunch.com/category/startups/feed/) | 2026-12-16 11:25 | 2026-12-16 06:45 | 20 | 2 |
| [Tezos](https://spotlight.tezos.com/feed.xml) | 2026-12-16 11:26 | 2026-12-13 14:00 | 10 | 0 |
| [WebKit](https://webkit.org/feed/) | 2026-12-16 11:28 | 2026-12-14 18:00 | 10 | 0 |
| [Wikimedia Diff](https://diff.wikimedia.org/feed/) | 2026-12-16 11:26 | 2026-12-16 11:00 | 10 | 3 |
| [Y Combinator](https://www.ycombinator.com/blog/rss) | 2026-12-16 11:25 | 2026-12-08 16:36 | 15 | 0 |
| [Zcash Foundation](https://zfnd.org/feed/) | 2026-12-16 11:26 | 2026-12-15 13:22 | 20 | 0 |


## Expansion sample on 2026-12-17

Twenty-nine additional free official or primary feeds returned HTTP 200 in a supervised check and were added discovery-only (`verified=false`, `publication_approved=false`): Bank of England, ESMA, FCA, BLS, Google DeepMind, Google AI, Microsoft Research, NVIDIA, Meta Engineering, Kubernetes, CNCF, Docker, GitLab, Mozilla Hacks, TypeScript, Java, PHP, Ruby, ESA, NIST, NSF, Krebs on Security, Microsoft Security, Antler, FTC, Creative Commons, EFF, Internet Archive and Mozilla. Rights and article clearance remain unreviewed; no new source is approved for cleared copy.
