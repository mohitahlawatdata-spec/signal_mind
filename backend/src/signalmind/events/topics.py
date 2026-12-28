"""The topics that events are filed under and people follow.

`event.topics` and `topic_preference.topic` both hold these keys, so a key is never renamed
without a migration. Add one here and it appears in onboarding.
"""

from typing import NamedTuple


class Topic(NamedTuple):
    key: str
    name: str
    covers: str


TOPICS = (
    Topic("models", "New models", "Releases, retirements and what changed between versions"),
    Topic("inference", "Speed and cost", "Running models faster, cheaper or on your own machines"),
    Topic("agents", "Agents", "Tools, memory, planning and agent frameworks"),
    Topic("coding", "Coding tools", "Assistants, editors and automated code changes"),
    Topic("retrieval", "Search and retrieval", "RAG, embeddings and vector search"),
    Topic("documents", "Documents and OCR", "Reading files, forms and handwriting"),
    Topic("speech", "Speech and audio", "Transcription, voices and live conversation"),
    Topic("vision", "Images and video", "Understanding and generating pictures and video"),
    Topic("training", "Training and fine-tuning", "Adapting models, and the data to do it"),
    Topic("evaluation", "Testing and evaluation", "Benchmarks, test sets and monitoring"),
    Topic("data", "Data platforms", "Databases, pipelines and warehouses with AI features"),
    Topic("security", "Security and safety", "Vulnerabilities, misuse and protections"),
    Topic("policy", "Rules and licences", "Regulation, licence changes and terms of use"),
)
TOPIC_KEYS = frozenset(topic.key for topic in TOPICS)
