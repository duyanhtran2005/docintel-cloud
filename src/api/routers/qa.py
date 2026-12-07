import time
import logging
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_db_session
from services.vector_store import VectorStore
from services.llm import LLMService
from services.cache import RedisCache
from pipelines.embedding import EmbeddingGenerator
from schemas.qa import QARequest, QAResponse, CitationItem

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/qa", tags=["RAG QA Engine"])

vector_store_service = VectorStore()
embedder_service = EmbeddingGenerator(dimension=768)
llm_service = LLMService()
cache_service = RedisCache()

@router.post("/query", response_model=QAResponse)
async def answer_question(
    request: QARequest,
    db: AsyncSession = Depends(get_db_session)
):
    """
    Endpoint RAG QA Đa Tài Liệu (Multi-Document RAG) kèm Redis Caching:
    1. Kiểm tra Redis Cache (trả về ngay nếu câu hỏi trùng lặp).
    2. Mã hóa câu hỏi thành Vector Embedding 768D.
    3. Retrieve Top K Chunks từ PostgreSQL HNSW Index (Kèm tên file gốc Document.filename).
    4. Đóng gói Context đa tài liệu & Prompt nâng cao.
    5. Gọi LLM sinh câu trả lời đối chiếu sâu kèm trích dẫn chi tiết & lưu cache.
    """
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Câu hỏi không được để rỗng!")

    start_time = time.time()
    cache_key = cache_service.make_key(
        "qa", {"question": request.question.strip(), "top_k": request.top_k}
    )

    try:
        # 0. Kiểm tra Redis Cache
        cached_data = await cache_service.get_json(cache_key)
        if cached_data is not None:
            logger.info(f"⚡ Redis Cache HIT cho QA: '{request.question[:40]}'")
            cached_data["execution_time_ms"] = round((time.time() - start_time) * 1000, 2)
            return QAResponse(**cached_data)

        # 1. Vector Search ngữ cảnh liên quan (HNSW Cosine Search)
        query_vector = await embedder_service.get_embedding(request.question, is_query=True)
        search_results = await vector_store_service.search_similar_chunks(
            db, query_vector=query_vector, top_k=request.top_k
        )

        if not search_results:
            return QAResponse(
                question=request.question,
                answer="Không tìm thấy thông tin ngữ cảnh nào trong cơ sở dữ liệu để trả lời câu hỏi này.",
                citations=[],
                execution_time_ms=round((time.time() - start_time) * 1000, 2)
            )

        # 2. Đóng gói contexts cho LLM & Citations chi tiết
        contexts_data = []
        citations = []
        for chunk, distance, filename in search_results:
            contexts_data.append({
                "chunk_id": chunk.id,
                "document_id": chunk.document_id,
                "filename": filename,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content
            })
            citations.append(CitationItem(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                filename=filename,
                chunk_index=chunk.chunk_index,
                content_snippet=chunk.content[:200] + "...",
                full_content=chunk.content,
                relevance_score=round(max(0.0, 1.0 - distance), 4)
            ))

        # 3. Sinh câu trả lời bằng LLM
        llm_answer = await llm_service.generate_answer(request.question, contexts_data)
        execution_time = round((time.time() - start_time) * 1000, 2)

        response = QAResponse(
            question=request.question,
            answer=llm_answer,
            citations=citations,
            execution_time_ms=execution_time
        )
        await cache_service.set_json(cache_key, response.model_dump(mode="json"))
        return response

    except Exception as e:
        logger.error(f"Lỗi khi thực thi RAG QA: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi hệ thống nội bộ: {str(e)}")
