import os
import random
import logging
from typing import List, Optional
import httpx
from dotenv import load_dotenv

# Load biến môi trường từ file .env
load_dotenv()

logger = logging.getLogger(__name__)

# Thử import sentence_transformers nếu có (Local CPU Embeddings - Không cần API Key)
try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False

# Thử import SDK google.generativeai nếu có
try:
    import google.generativeai as genai
    HAS_GENAI_SDK = True
except ImportError:
    HAS_GENAI_SDK = False


class EmbeddingGenerator:
    """
    Bộ phát sinh Vector Embedding 768 chiều chuẩn hóa với cơ chế:
    - Lazy-loaded Shared Singleton cho SentenceTransformers (tránh load model lặp 3 lần ở các router).
    - Model mặc định: `intfloat/multilingual-e5-base` (native 768D, hỗ trợ cả Tiếng Anh & Tiếng Việt).
    - Chuỗi Fallback 4 tầng: SentenceTransformers Local -> Ollama -> Gemini -> Mock.
    """

    _shared_st_model: Optional["SentenceTransformer"] = None
    _shared_st_model_name: Optional[str] = None
    _st_load_attempted: bool = False

    def __init__(self, dimension: int = 768, model_name: Optional[str] = None):
        self.dimension = dimension
        self.st_model_name = (
            model_name
            or os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-base").strip()
        )
        self.ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434/api/embeddings")
        self.ollama_model = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self._ollama_available = None

        # Khởi tạo Gemini SDK nếu có key
        if self.gemini_api_key and HAS_GENAI_SDK:
            try:
                genai.configure(api_key=self.gemini_api_key)
            except Exception as e:
                logger.warning(f"Không thể cấu hình Google GenAI SDK: {e}")

    def _get_st_model(self):
        """Lazy-load SentenceTransformer một lần duy nhất và dùng chung toàn ứng dụng."""
        if not HAS_SENTENCE_TRANSFORMERS:
            return None

        if (
            EmbeddingGenerator._shared_st_model is not None
            and EmbeddingGenerator._shared_st_model_name == self.st_model_name
        ):
            return EmbeddingGenerator._shared_st_model

        if EmbeddingGenerator._st_load_attempted and EmbeddingGenerator._shared_st_model_name == self.st_model_name:
            return EmbeddingGenerator._shared_st_model

        EmbeddingGenerator._st_load_attempted = True
        EmbeddingGenerator._shared_st_model_name = self.st_model_name
        try:
            logger.info(
                f"📦 Đang tải/khởi tạo mô hình SentenceTransformers local ({self.st_model_name})..."
            )
            EmbeddingGenerator._shared_st_model = SentenceTransformer(self.st_model_name)
        except Exception as e:
            logger.warning(f"Không thể load SentenceTransformers ({self.st_model_name}): {e}")
            EmbeddingGenerator._shared_st_model = None
        return EmbeddingGenerator._shared_st_model

    def _format_e5_input(self, text: str, is_query: bool) -> str:
        """Các model họ E5 (như multilingual-e5-base) đạt độ chính xác cao nhất với prefix query:/passage:."""
        if "e5" in self.st_model_name.lower():
            prefix = "query: " if is_query else "passage: "
            if not text.startswith(("query: ", "passage: ")):
                return prefix + text
        return text

    async def _check_ollama(self) -> bool:
        """Kiểm tra nhanh trong 0.3 giây xem Ollama local có đang chạy không."""
        if self._ollama_available is not None:
            return self._ollama_available
        try:
            async with httpx.AsyncClient(timeout=0.3) as client:
                resp = await client.get("http://localhost:11434/api/version")
                self._ollama_available = resp.status_code == 200
        except Exception:
            self._ollama_available = False
        return self._ollama_available

    async def get_embedding(self, text: str, is_query: bool = False) -> List[float]:
        """
        Tạo vector embedding chuẩn 768 chiều.
        Ưu tiên: SentenceTransformers Local -> Ollama -> Gemini -> Mock.
        """
        # 1. Dùng SentenceTransformers Local (Native 768D với multilingual-e5-base)
        st_model = self._get_st_model()
        if st_model is not None:
            try:
                formatted = self._format_e5_input(text, is_query=is_query)
                vec = st_model.encode(
                    formatted, convert_to_numpy=True, normalize_embeddings=True
                ).tolist()
                if len(vec) == self.dimension:
                    return vec
                logger.warning(
                    f"Kích thước vector ({len(vec)}) khác chuẩn DB ({self.dimension}), tự động căn chỉnh."
                )
                if len(vec) < self.dimension:
                    vec = vec + [0.0] * (self.dimension - len(vec))
                return vec[: self.dimension]
            except Exception as e:
                logger.warning(f"Lỗi SentenceTransformers: {e}")

        # 2. Thử gọi Ollama Local nếu đang chạy
        if await self._check_ollama():
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    response = await client.post(
                        self.ollama_url,
                        json={"model": self.ollama_model, "prompt": text},
                    )
                    if response.status_code == 200:
                        data = response.json()
                        embedding = data.get("embedding", [])
                        if len(embedding) == self.dimension:
                            return embedding
            except Exception:
                pass

        # 3. Thử gọi qua SDK google.generativeai chính thức
        if self.gemini_api_key and HAS_GENAI_SDK:
            task_type = "retrieval_query" if is_query else "retrieval_document"
            for model_name in ["models/text-embedding-004", "models/embedding-001"]:
                try:
                    result = genai.embed_content(
                        model=model_name,
                        content=text[:2000],
                        task_type=task_type,
                    )
                    values = result.get("embedding", [])
                    if len(values) > 0:
                        if len(values) < self.dimension:
                            values = values + [0.0] * (self.dimension - len(values))
                        return values[: self.dimension]
                except Exception:
                    pass

        # 4. Fallback: Mock Generator
        random.seed(hash(text))
        return [random.uniform(-1.0, 1.0) for _ in range(self.dimension)]

    async def get_embeddings_batch(
        self, texts: List[str], is_query: bool = False
    ) -> List[List[float]]:
        """
        Tạo vector embedding theo batch (tối ưu tốc độ encode trên CPU khi dùng SentenceTransformers).
        """
        st_model = self._get_st_model()
        if st_model is not None:
            logger.info(
                f"🚀 Đang dùng SentenceTransformers ({self.st_model_name}) batch-encode {len(texts)} đoạn..."
            )
            try:
                formatted_texts = [self._format_e5_input(t, is_query=is_query) for t in texts]
                vectors = st_model.encode(
                    formatted_texts,
                    batch_size=32,
                    convert_to_numpy=True,
                    normalize_embeddings=True,
                ).tolist()
                aligned = []
                for vec in vectors:
                    if len(vec) < self.dimension:
                        vec = vec + [0.0] * (self.dimension - len(vec))
                    aligned.append(vec[: self.dimension])
                return aligned
            except Exception as e:
                logger.warning(f"Lỗi batch-encode SentenceTransformers, chuyển sang tuần tự: {e}")

        if await self._check_ollama():
            logger.info("⚡ Đang dùng Ollama Local (nomic-embed-text) phát sinh embeddings...")
        elif self.gemini_api_key:
            logger.info("✨ Đang dùng Google Gemini API phát sinh embeddings...")
        else:
            logger.warning("⚠️ Đang dùng Mock Vector Generator giả lập...")

        embeddings = []
        for text in texts:
            emb = await self.get_embedding(text, is_query=is_query)
            embeddings.append(emb)
        return embeddings
