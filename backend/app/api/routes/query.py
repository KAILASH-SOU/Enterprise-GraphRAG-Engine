from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user, get_retrieval_service
from app.api.schemas.query import QueryRequest, QueryResponse
from app.core.security import TokenPayload
from app.services.retrieval_service import RetrievalService

router = APIRouter(prefix="/api/v1/query", tags=["query"])


@router.post("", response_model=QueryResponse)
async def query_knowledge_base(
    body: QueryRequest,
    current_user: TokenPayload = Depends(get_current_user),
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
) -> QueryResponse:
    result = await retrieval_service.answer_query(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        question=body.question,
        retrieval_mode=body.retrieval_mode,
        top_k=body.top_k,
        use_cache=body.use_cache,
        document_ids=body.document_ids,
    )
    return QueryResponse(**result)
