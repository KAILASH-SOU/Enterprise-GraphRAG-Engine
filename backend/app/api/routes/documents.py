from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import JSONResponse

from app.api.dependencies import get_current_user, get_document_service
from app.api.schemas.documents import (
    DeleteDocumentResponse,
    DocumentDetailResponse,
    DocumentSubmissionResponse,
    DocumentSummaryResponse,
    IngestionJobResponse,
    RetentionPurgeResponse,
    TextDocumentRequest,
)
from app.core.security import TokenPayload
from app.services.document_service import DocumentService

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.post("", response_model=DocumentSubmissionResponse)
async def ingest_text_document(
    body: TextDocumentRequest,
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> JSONResponse:
    result = await document_service.submit_text_document(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        user_role=current_user.role,
        title=body.title,
        content=body.content,
        source_type=body.source_type,
    )
    code = status.HTTP_200_OK if result["deduplicated"] else status.HTTP_202_ACCEPTED
    return JSONResponse(status_code=code, content=result)


@router.post("/upload", response_model=DocumentSubmissionResponse)
async def upload_document_file(
    file: UploadFile = File(...),
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> JSONResponse:
    raw_bytes = await file.read()
    result = await document_service.submit_file_upload(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        user_role=current_user.role,
        filename=file.filename or "uploaded.txt",
        raw_bytes=raw_bytes,
    )
    code = status.HTTP_200_OK if result["deduplicated"] else status.HTTP_202_ACCEPTED
    return JSONResponse(status_code=code, content=result)


@router.get("", response_model=list[DocumentSummaryResponse])
async def list_documents(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> list[DocumentSummaryResponse]:
    rows = await document_service.list_documents(current_user.tenant_id, limit=limit)
    return [DocumentSummaryResponse(**row) for row in rows]


@router.get("/jobs", response_model=list[IngestionJobResponse])
async def list_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> list[IngestionJobResponse]:
    rows = await document_service.list_jobs(current_user.tenant_id, limit=limit)
    return [IngestionJobResponse(**row) for row in rows]


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
async def get_job(
    job_id: str,
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> IngestionJobResponse:
    row = await document_service.get_job(current_user.tenant_id, job_id)
    return IngestionJobResponse(**row)


@router.post("/retention/purge", response_model=RetentionPurgeResponse)
async def purge_expired_documents(
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> RetentionPurgeResponse:
    result = await document_service.purge_expired_documents(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        user_role=current_user.role,
    )
    return RetentionPurgeResponse(**result)


@router.get("/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    document_id: str,
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentDetailResponse:
    row = await document_service.get_document_detail(current_user.tenant_id, document_id)
    return DocumentDetailResponse(**row)


@router.delete("/{document_id}", response_model=DeleteDocumentResponse)
async def delete_document(
    document_id: str,
    current_user: TokenPayload = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DeleteDocumentResponse:
    result = await document_service.delete_document(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        user_role=current_user.role,
        document_id=document_id,
    )
    return DeleteDocumentResponse(**result)
