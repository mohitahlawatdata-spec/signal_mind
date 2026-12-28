# Source rights

What we may do with each source. A source with no row in the first table is not collected, and a source
whose terms are unclear stays switched off. This is our reading of published terms, not legal advice.

The first table is the list in `backend/src/signalmind/sources/starter.py`, and a test compares the two.

| Source | Access method | What we may store | How long | May a model process it | Attribution | Terms | Checked on |
| ------ | ------------- | ----------------- | -------- | ---------------------- | ----------- | ----- | ---------- |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) | GitHub API | Full release notes | No limit | Yes | Anthropic Python SDK contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [Google Gen AI Python SDK](https://github.com/googleapis/python-genai) | GitHub API | Full release notes | No limit | Yes | Google Gen AI Python SDK contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [LangChain](https://github.com/langchain-ai/langchain) | GitHub API | Full release notes | No limit | Yes | LangChain contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | GitHub API | Full release notes | No limit | Yes | LangGraph contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [LlamaIndex](https://github.com/run-llama/llama_index) | GitHub API | Full release notes | No limit | Yes | LlamaIndex contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | GitHub API | Full release notes | No limit | Yes | MCP Python SDK contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [Mistral Python SDK](https://github.com/mistralai/client-python) | GitHub API | Full release notes | No limit | Yes | Mistral Python SDK contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [Ollama](https://github.com/ollama/ollama) | GitHub API | Full release notes | No limit | Yes | Ollama contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [OpenAI Python SDK](https://github.com/openai/openai-python) | GitHub API | Full release notes | No limit | Yes | OpenAI Python SDK contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [PyTorch](https://github.com/pytorch/pytorch) | GitHub API | Full release notes | No limit | Yes | PyTorch contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [Transformers](https://github.com/huggingface/transformers) | GitHub API | Full release notes | No limit | Yes | Transformers contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [vLLM](https://github.com/vllm-project/vllm) | GitHub API | Full release notes | No limit | Yes | vLLM contributors, on GitHub | [GitHub](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) | 2026-12-28 |
| [arXiv: agents](https://arxiv.org/list/cs.AI/recent?keywords=LLM+agent%2Cagent+framework) | arXiv API | Title, authors and abstract | No limit | Yes | The paper's authors, on arXiv | [arXiv](https://info.arxiv.org/help/api/tou.html) | 2026-12-28 |
| [arXiv: coding with models](https://arxiv.org/list/cs.SE/recent?keywords=coding+agent%2Ccode+generation) | arXiv API | Title, authors and abstract | No limit | Yes | The paper's authors, on arXiv | [arXiv](https://info.arxiv.org/help/api/tou.html) | 2026-12-28 |
| [arXiv: retrieval](https://arxiv.org/list/cs.IR/recent?keywords=retrieval-augmented) | arXiv API | Title, authors and abstract | No limit | Yes | The paper's authors, on arXiv | [arXiv](https://info.arxiv.org/help/api/tou.html) | 2026-12-28 |
| [arXiv: speed and cost](https://arxiv.org/list/cs.LG/recent?keywords=LLM+inference%2Cspeculative+decoding) | arXiv API | Title, authors and abstract | No limit | Yes | The paper's authors, on arXiv | [arXiv](https://info.arxiv.org/help/api/tou.html) | 2026-12-28 |
| [Hugging Face: trending models](https://huggingface.co/models?sort=trending) | Hugging Face API | The listing | No limit | Yes | The model's publisher, on Hugging Face | [Hugging Face](https://huggingface.co/terms-of-service) | 2026-12-28 |
| [Hugging Face: trending papers](https://huggingface.co/papers/trending) | Hugging Face API | The listing | No limit | Yes | The paper's authors, found through Hugging Face | [Hugging Face](https://huggingface.co/terms-of-service) | 2026-12-28 |

## Channels that users add

| Source | Access method | What we may store | How long | May a model process it | Attribution | Terms | Checked on |
| ------ | ------------- | ----------------- | -------- | ---------------------- | ----------- | ----- | ---------- |
| Any YouTube channel | YouTube Data API | Title, channel, date and link | Deleted within 30 days | No | The channel, on YouTube | [YouTube](https://developers.google.com/youtube/terms/developer-policies) | 2026-12-28 |

Every channel comes under the same terms, so one that a user adds is switched on without a review. A
feed or repository that a user adds still waits for one.

- YouTube lets us keep this data for 30 days unless we refresh it. We delete it within 30 days of first
  storing it, with the entries in past briefs that show it.
- Its rules limit combining data across channels and with other data. So videos are a separate list:
  never merged with other sources, ranked or read by a model. The database refuses a video in an event
  or a claim.
- Pages and emails that show videos, and our privacy page and terms, must say that they come from YouTube, and link to
  [YouTube's terms](https://www.youtube.com/t/terms) and
  [Google's privacy policy](https://policies.google.com/privacy).

## Why GitHub releases are on

- GitHub offers release notes through its public API, and its
  [acceptable use policy](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies)
  says that collecting information through the API is not scraping. Its terms limit how often we ask, and
  forbid using the data for spam or to sell personal information.
- Each repository above publishes its code under an open source licence (MIT, BSD or Apache 2.0),
  read in its licence file on the day it was checked.
- What we assume: that the licence, or the right to quote with a link, also covers release notes, which
  are not files in the repository. A lawyer should confirm this before the first paying customer.

## Why arXiv and Hugging Face are on

- arXiv's [API terms](https://info.arxiv.org/help/api/tou.html) put titles, authors and abstracts in the
  public domain (CC0). The papers themselves are not, so we link to them and never store them. We make
  one request every three seconds, one at a time, and repeat a search once a day.
- We must not suggest that arXiv supports or endorses SignalMind.
- Hugging Face [documents its Hub API](https://huggingface.co/docs/hub/api) as open, within
  [rate limits](https://huggingface.co/docs/hub/rate-limits). From it we keep facts about a model (name,
  publisher, task, library, licence, what it is based on) and the authors' abstract of a paper.
  We do not keep model cards, or the summaries that Hugging Face writes.
- What we assume: that Hugging Face's claim to its own materials does not cover these facts. Its terms do
  not mention the API. A lawyer should confirm this before the first paying customer.

## Checked and left off

No company blog is collected yet. For each, this is what would have to change.

| Source | What we found on 2026-12-28 | Needed to switch it on |
| ------ | --------------------------- | ---------------------- |
| OpenAI news | [Terms of use](https://openai.com/policies/terms-of-use/) forbid automatically extracting data. They count associated websites as part of the service, and do not mention the feed. | Permission, or legal advice that the feed is an exception |
| Hugging Face blog | [Terms](https://huggingface.co/terms-of-service) reserve all rights in its own materials and forbid reproducing them. The feed is not mentioned. | Permission, or advice on storing only titles and links |
| Google and DeepMind blogs | [Google's terms](https://policies.google.com/terms) forbid copying parts of its services, and allow automated access only where robots.txt does. They do not mention feeds. | Permission, or advice on storing only titles and links |
| Mistral news | The [legal centre](https://legal.mistral.ai/terms/get-started/) pages we could read say nothing on reusing the site. | Written terms or permission |
| Microsoft Research blog | [Terms](https://www.microsoft.com/legal/terms-of-use) allow personal and non-commercial use unless a page says otherwise. | Permission for commercial use |
| PyTorch blog | The page footer reserves all rights, but points to [Linux Foundation terms](https://www.linuxfoundation.org/legal/terms) that license site content under CC BY 3.0. | Confirmation that the licence covers the blog; the most likely one to clear |
| vLLM blog | No licence in the feed or in the site's repository. | A licence or permission |
| Simon Willison's blog | No reuse terms on the site. | Permission |
| Anthropic and Meta AI | No official feed. | A feed. We do not scrape pages |
