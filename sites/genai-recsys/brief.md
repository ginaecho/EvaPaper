Topic: recommendation and personalization

0) Taxonomy of GenAI in RS
Interesting literature review paper referred to the broader LLM‑enhanced RS survey taxonomy [arXiv 2412.13432](https://arxiv.org/abs/2412.13432).
Another paper that tries the effort of categorizing LLMs and GenAI models contribution into RS [[2404.00579v2] A Review of Modern Recommender Systems Using Generative Models (Gen-RecSys)](https://arxiv.org/abs/2404.00579v2)

1) Semantic enrichment and multimodal grounding
LLMs/MLLMs inject high‑level semantics (from text, images, audio, video, KG structure) so classic recommenders "see" intent, attributes, style, and context beyond IDs.

* VL-CLIP (Walmart 2025): Enhancing Multimodal Recommendations via Visual Grounding and LLM-Augmented CLIP Embeddings

Problem: Vanilla CLIP misses fine product attributes and e-commerce context
What's new: Adds object-level grounding + LLM-augmented text to create sharper cross model signals
Impact: Significantly improves retrieval accuracy, multimodal retrieval effectiveness, and recommendation quality across tens of millions of items at Walmart., increasing CTR by 18.6%, ATC by 15.5%, and GMV by 4.0%.
[VL-CLIP: Enhancing Multimodal Recommendations via Visual Grounding and LLM-Augmented CLIP Embeddings](https://arxiv.org/pdf/2507.17080)

* Describe What You See with Multimodal Large Language Models to Enhance Video Recommendations (Spotify 2025)

Problem: current video recommender relies on user-defined meta data or low level visuals and acoustic signal from specialized encoders which misses deeper semantic meaning of the video clip (humor, parody, intent).
What's new: prompt MLLM to summarize the clip in a rich text description. this output is then embedded and passed to collaborative filtering.
Impact: Improvement compared to classical technique tested on Microlens-100k which emulates user interaction with tik-tok.
[[2508.09789] Describe What You See with Multimodal Large Language Models to Enhance Video Recommendations](https://arxiv.org/abs/2508.09789)

* LLM-Powered Nuanced Video Attribute Annotation for Enhanced Recommendations (google 225)

Problem. Hand‑built classifiers don't capture "vibes" and are slow to iterate.
What's new. Treats LLMs as scalable annotators for subtle video attributes, then distills to efficient models for deployment—richer features than typical supervised tag
[LLM-Powered Nuanced Video Attribute Annotation for Enhanced Recommendations | Proceedings of the Nineteenth ACM Conference on Recommender Systems](https://dl.acm.org/doi/abs/10.1145/3705328.3748103)

* K‑RagRec (ACL'25)

Problem: LLMs ignore structure/hallucinate; Vanilla RAG introduces noise and ignores structural relationships in the knowledge.
What's new: retrieval‑augmented generation with knowledge‑graph structure;
Impact: higher‑quality language‑native recommendations.
[Knowledge Graph Retrieval-Augmented Generation for LLM-based Recommendation](https://arxiv.org/abs/2501.02226?utm_source)

2) Generative Recommender System
Recommenders are moving from "retrieve‑then‑rank" to generate the slate/IDs directly. This is viable at scale and can unify personalized search and recommendation under one backbone.

* A Survey and Visionary Discussions: arguing why we should move to GR

[Large Language Models for Generative Recommendation: A Survey and Visionary Discussions](https://aclanthology.org/2024.lrec-main.886.pdf)

* PinRec: Outcome-Conditioned, Multi-Token Generative Retrieval for Industry-Scale Recommendation Systems (Pinterest 2025)

Probelm: transformer based recsys lacks industry level scaling
What's new: outcome‑conditioned multi‑token generative retrieval;
Impact: production‑ready GR at Pinterest scale.
[[2504.10507] PinRec: Outcome-Conditioned, Multi-Token Generative Retrieval for Industry-Scale Recommendation Systems](https://arxiv.org/abs/2504.10507)

* LIGER (meta, 2024): Unifying Generative and Dense Retrieval for Sequential Recommendation

Problem: dense vs generative retrieval trade‑offs;
What's new: unify both;
Impact: better cold‑start + efficiency
[[2411.18814] Unifying Generative and Dense Retrieval for Sequential Recommendation](https://arxiv.org/abs/2411.18814?utm_source=chatgpt.com)

* SynerGen (Amazon 2025): Contextualized Generative Recommender for Unified Search and Recommendation

Problem: split between search and rec in generative mdoels;
What's new: one generative backbone for both modes;
Impact: unified retrieval+ranking without effectiveness loss.
[[2509.21777] SynerGen: Contextualized Generative Recommender for Unified Search and Recommendation](https://arxiv.org/abs/2509.21777)

* ULIM (Alibaba 2025): User Long-Term Multi-Interest Retrieval Model for Recommendation

Problem: retrieval struggles with ultra‑long, multi‑interest user histories.
What's new: category‑aware hierarchical dual‑interest modeling + a pointer‑enhanced cascaded retrieval.
Impact: +5.54% clicks, +11.01% orders, +4.03% GMV on Taobao.
[User Long-Term Multi-Interest Retrieval Model for Recommendation](https://arxiv.org/pdf/2507.10097)

* GENIUS (Amazon, CVPR'25): A Generative Framework for Universal Multimodal Search

Problem: multimodal retrieval is fragmented; generative methods struggled to generalize across modalities/tasks.
What's new: a universal generative multimodal search framework with modality‑decoupled semantic quantization.
Impact: expands query expressiveness (image<-> text), valuable for retail/product discovery and cross‑surface search+rec experiences.
[GENIUS: A Generative Framework for Universal Multimodal Search](https://openaccess.thecvf.com/content/CVPR2025/papers/Kim_GENIUS_A_Generative_Framework_for_Universal_Multimodal_Search_CVPR_2025_paper.pdf?utm_source=chatgpt.com)

* LLM4Rec: CoLLM: Integrating Collaborative Embeddings into Large Language Models for Recommendation

Problem: how to tweak foundational LLMs for Recommendation tasks.
[CoLLM: Integrating Collaborative Embeddings into Large Language Models for Recommendation](https://arxiv.org/pdf/2310.19488)

* LLM4Rec: TisLLM: Temporal Integration-Enhanced Fine-Tuning of Large Language Models for Sequential Recommendation

[TisLLM: Temporal Integration-Enhanced Fine-Tuning of Large Language Models for Sequential Recommendation | MDPI](https://www.mdpi.com/2078-2489/16/9/818#Methodology)
Problem: how to tweak foundational LLMs for Recommendation tasks, only with SFT
[Enhance Large Language Models as Recommendation Systems with Collaborative Filtering](https://arxiv.org/pdf/2510.15647)
[Towards Comprehensible Recommendation with Large Language Model Fine-tuning](https://arxiv.org/html/2508.07595v1)

3) Agentic recommenders
Agents plan, call tools (retrievers, rankers, KG lookups), critique themselves, and iterate—much closer to how human assistants behave. Beyond "LLM as reranker," these systems plan, call tools, keep memory, and reflect, or even act as a user's proxy. The value: autonomy for complex tasks (tool routing, constraint checking), and auditable control over what gets recommended.

* RecMind (2024 Amazon)

Problem: static pipelines;
What's new: LLM agent orchestrates retrieval/ranking/tools end‑to‑end;
Impact: stronger interactive rec + autonomy.
[[2308.14296] RecMind: Large Language Model Powered Agent For Recommendation](https://arxiv.org/abs/2308.14296)

* iAgent: LLM Agent as a Shield between User and Recommender Systems (2025)

Problem: user control & safety; Classical RS are designed to optimize the platform interest without having the user interest directly in the loop.
What's new: user‑side agent shield with tools + memory;
Impact: instruction‑faithful, user‑protective recommendations.
[[2502.14662] iAgent: LLM Agent as a Shield between User and Recommender Systems](https://arxiv.org/abs/2502.14662)

* InteRecAgent (Microsoft Research & Co): Integrating Large Language Models for Interactive Recommendations

Problem: LLMs don't know catalog structure or constraints; RS models lack dialogue.
What's new: LLM as brain, classic RS as tools with memory, dynamic planning, reflection.
Impact: Turns existing RS into interactive assistants without re‑training everything
[[2308.16505] Recommender AI Agent: Integrating Large Language Models for Interactive Recommendations](https://arxiv.org/abs/2308.16505)

* You Say Search, I Say Recs: A Scalable Agentic Approach to Query Understanding and Exploratory Search at Spotify

Problem: deploying such agentic systems at scale remains a significant challenge.
What's new: present a scalable agentic approach to query understanding and exploratory search at Spotify scale
Impact: substantial improvements across several exploratory use cases, including discovering similar artists (+115%), broad podcast searches (+15%), new music releases (+91%), and broad music searches (+25%).
[You Say Search, I Say Recs: A Scalable Agentic Approach to Query Understanding and Exploratory Search at Spotify | Proceedings of the Nineteenth ACM Conference on Recommender Systems](https://dl.acm.org/doi/10.1145/3705328.3748127)

* Operational Twin–Driven AI Recommender for Strategic Service Planning (Siemens Healthineers 2025)

Problem: Strategic service planning (e.g., field personnel allocation) is complex; manual planning underuses data and constraints.
What's new: An operational twin (digital counterpart of service ops) + search/optimization to generate actionable long‑horizon recommendations under domain constraints.
Impact: deployed the system at Siemens Healthineers to support over 300,000 equipment across the U.S. and report productivity gains from over a year of real-world use and key lessons for adoption at scale.
https://dl.acm.org/doi/10.1145/3705328.3748099?

* Agentic Personalisation of Cross‑Channel Marketing Experiences — (Aampe, 2025)

Problem: Manual customer relationship management (CRM) orchestration (subject lines, timing, frequency) is labor‑intensive and not truly personalized.
What's new: a general agentic framework to tackle these problems, combining and adapting elements from research areas such as

4) Generative Conversational Recommender System (CRS) and Personalizing LLMs
From "recommend items" to "have a helpful conversation that ends in a good pick," with critiques, narratives, and instruction‑following: Instead of "top‑N cosine similarity," systems now talk, critique, and explain.

* CRAG (Netflix, 2025)

Problem: dialog recommenders hallucinate/have stale knowledge;
What's new: collaborative RAG with entity linking & source tracing;
Impact: production‑grade conversational rec on catalog
[Collaborative Retrieval for Large Language Model-based Conversational Recommender Systems](https://arxiv.org/html/2502.14137v1)

* REGEN + LUMEN (Google + collaborators, 2025) — A Dataset and Benchmarks with Natural Language Critiques and Narratives

Problem: existing datasets focus on sequential item prediction, not conversations; lack of data for critiques + narratives;
What's new: REGEN dataset with synthetic user critiques and personalized narratives; LUMEN trains end‑to‑end to output both recs and narratives.
Impact: benchmark + modeling recipe for end‑to‑end CRS; a practical recipe for conversion‑oriented dialog (reasons to buy), useful for retail and marketplaces.
[REGEN: A Dataset and Benchmarks with Natural Language Critiques and Narratives](https://arxiv.org/pdf/2503.11924)

* USER‑LLM (Google, 2024): Efficient LLM Contextualization with User Embeddings

Problem: generic LLMs ignore user embeddings;
What's new: directly contextualize LLM with user vectors;
Impact: better personalization with minimal overhead.
[[2402.13598] User-LLM: Efficient LLM Contextualization with User Embeddings](https://arxiv.org/abs/2402.13598)

* Personalized Interest Graphs for Theme‑Driven User Behavior (eBay, 2025)

Problem: Cross‑category, theme‑driven interests (e.g., "Star Wars" spanning toys/art/games) are hard to capture with short‑term signals.
What's new: An LLM‑generated multi‑granularity interest graph that balances relevance and serendipity and plugs into production re‑ranking.
Impact: Deployed at scale; A/B showed higher engagement with previously unseen categories and gains in purchases and buyer count.
[Personalized Interest Graphs for Theme-Driven User Behavior | Proceedings of the Nineteenth ACM Conference on Recommender Systems](https://dl.acm.org/doi/10.1145/3705328.3748133)

* KG‑RAG Personalization

Problem: static profiles;
What's new: retrieve KG‑facts for RAG personalization;
Impact: more grounded rec rationales.
[Personalizing Large Language Models using Retrieval Augmented Generation and Knowledge Graph | Companion Proceedings of the ACM on Web Conference 2025](https://dl.acm.org/doi/10.1145/3701716.3715473)

5) Foundation Model
Companies are moving from dozens of task-specific models to a few shared backbone models trained on cross-surface behavior and content. This shift reduces infrastructure complexity, accelerates product launches, and enables cross-task knowledge transfer—such as improving search with recommendation insights or enhancing ads with organic engagement data. This simplifies infra, speeds launches, and unlocks cross‑task transfer.

* 360Brew (LinkedIn, 2025)

Problem: siloed rankers;
What's new: 150B decoder‑only foundation model for ranking/rec
Impact: single backbone across LinkedIn surfaces.
[360Brew : A Decoder-only Foundation Model for Personalized Ranking and Recommendation](https://arxiv.org/html/2501.16450v3)

* Netflix Foundation Model for Personalized Recommendation (2025)

Problem: Maintenance of various RecSys developed and optimized for increasingly large business problems are costly and knowledge transfer from one model to the other is not possible.
What's new: one large foundation model; transition from maintaining numerous small, specialized models to building a scalable, efficient system.
Impact: unified representation backbone for downstream ranking/retrieval/UX.
[Foundation Model for Personalized Recommendation | by Netflix Technology Blog | Netflix TechBlog](https://netflixtechblog.com/foundation-model-for-personalized-recommendation-1a0bd8e02d39)

* Netflix FM‑Intent

Problem: user intent prediction is essential for better recommendation but the current approaches typically employ simple multi-task learning that adds intent prediction heads to next-item prediction models without establishing a hierarchical relationship between these tasks.
What's new: hierarchical multi‑task heads atop their foundation model.
Impact: establishes a clear hierarchy where intent predictions directly inform item recommendations, creating a more coherent and effective recommendation pipeline.
[FM-Intent: Predicting User Session Intent with Hierarchical Multi-Task Learning | by Netflix Technology Blog | Netflix TechBlog](https://netflixtechblog.com/fm-intent-predicting-user-session-intent-with-hierarchical-multi-task-learning-94c75e18f4b8)

* LFM4Ads Large Foundation Model for Ads Recommendation

Problem: transferring only user reps from FMs wastes signal;
What's new: transfer user, item, and interaction representations with multi‑granularity adapters;
Impact: deployed at WeChat ads, 2.45% GMV lift.
[Large Foundation Model for Ads Recommendation](https://arxiv.org/html/2508.14948v1)

* URM: Large Language Models Are Universal Recommendation Learners (Alibaba 2025)

Problem: different rec tasks need bespoke architectures.
What's new: LLM as a universal learner with multimodal fusion and sequence‑in/set‑out candidate generation.
Impact: one model family to cover many rec tasks—less bespoke engineering, faster iteration.
[2502.03041](https://arxiv.org/pdf/2502.03041)

6) LLMs for inferring user preferences and profiles from user historical behaviors and interactions
Transform long click/view sequences into compact, interpretable preference summaries that downstream rankers consume as features.
Evidence & methods:

* LLM‑TRSR segments text‑rich sequential histories and uses hierarchical/recurrent LLM summarization before fine‑tuning for recommendation [arXiv 2403.13325](https://arxiv.org/abs/2403.13325),
* LIBER introduces lifelong behavior partitioning + cascaded LLM inference to maintain evolving user interests efficiently; deployed in Huawei Music with play‑count/time lifts (3.01% / 7.69%) [arXiv 2411.14713](https://arxiv.org/abs/2411.14713), consistent with representation‑alignment frameworks like RLMRec that tie LLM semantic space to collaborative signals [arXiv 2310.15950](https://arxiv.org/abs/2310.15950).
