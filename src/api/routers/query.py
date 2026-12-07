import logging
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_db_session
from services.vector_store import VectorStore
from services.cache import RedisCache
from pipelines.embedding import EmbeddingGenerator
from schemas.query import SearchRequest, SearchResponse, SearchResultItem

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/documents", tags=["Vector Search"])

vector_store_service = VectorStore()
embedder_service = EmbeddingGenerator(dimension=768)
cache_service = RedisCache()

@router.post("/search", response_model=SearchResponse)
async def search_documents(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db_session)
):
    """
    Endpoint tìm kiếm vector ngữ nghĩa (Semantic Vector Search) kèm Redis Caching:
    """
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Câu truy vấn tìm kiếm không được để rỗng!")

    cache_key = cache_service.make_key(
        "search", {"query": request.query.strip(), "top_k": request.top_k}
    )

    try:
        # 1. Kiểm tra Redis Cache trước (Cache Hit -> phản hồi chỉ vài ms)
        cached_data = await cache_service.get_json(cache_key)
        if cached_data is not None:
            logger.info(f"⚡ Redis Cache HIT cho truy vấn: '{request.query[:40]}'")
            return SearchResponse(**cached_data)

        # 2. Cache Miss -> Sinh query embedding & tìm kiếm HNSW trên pgvector
        query_vector = await embedder_service.get_embedding(request.query, is_query=True)

        raw_results = await vector_store_service.search_similar_chunks(
            db, query_vector=query_vector, top_k=request.top_k
        )

        formatted_results = [
            SearchResultItem(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                distance=distance
            )
            for chunk, distance, *rest in raw_results
        ]

        response = SearchResponse(
            query=request.query,
            total_results=len(formatted_results),
            results=formatted_results
        )

        # 3. Lưu kết quả vào Redis Cache
        await cache_service.set_json(cache_key, response.model_dump(mode="json"))
        return response

    except Exception as e:
        logger.error(f"Lỗi tìm kiếm vector search: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi hệ thống nội bộ: {str(e)}")
