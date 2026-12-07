import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from services.llm import LLMService
from pipelines.embedding import EmbeddingGenerator


def test_llm_format_prompt_multi_document_citations():
    llm = LLMService()
    contexts = [
        {"filename": "DeepSeek_V3.pdf", "chunk_index": 2, "content": "DeepSeek-V3 uses MLA architecture."},
        {"filename": "Mixtral_8x7B.pdf", "chunk_index": 5, "content": "Mixtral uses Sparse MoE with 8 experts."},
    ]

    prompt = llm.format_prompt("So sánh kiến trúc DeepSeek-V3 và Mixtral 8x7B", contexts)

    assert "DeepSeek_V3.pdf" in prompt
    assert "Mixtral_8x7B.pdf" in prompt
    assert "[Nguồn 1 | File: DeepSeek_V3.pdf | Chunk #2]" in prompt
    assert "[Nguồn 2 | File: Mixtral_8x7B.pdf | Chunk #5]" in prompt
    assert "So sánh kiến trúc DeepSeek-V3 và Mixtral 8x7B" in prompt


def test_e5_embedding_prefix_formatting():
    embedder = EmbeddingGenerator(dimension=768, model_name="intfloat/multilingual-e5-base")

    assert embedder._format_e5_input("What is HNSW?", is_query=True) == "query: What is HNSW?"
    assert embedder._format_e5_input("HNSW is a graph index.", is_query=False) == "passage: HNSW is a graph index."
    # Không thêm trùng prefix nếu đã có sẵn
    assert embedder._format_e5_input("query: already prefixed", is_query=True) == "query: already prefixed"
