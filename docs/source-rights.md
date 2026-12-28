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

## Why GitHub releases are on

- GitHub offers release notes through its public API, and its
  [acceptable use policy](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies)
  says that collecting information through the API is not scraping. Its terms limit how often we ask, and
  forbid using the data for spam or to sell personal information.
- Each repository above publishes its code under an open source licence (MIT, BSD or Apache 2.0),
  read in its licence file on the day it was checked.
- What we assume: that the licence, or the right to quote with a link, also covers release notes, which
  are not files in the repository. A lawyer should confirm this before the first paying customer.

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
