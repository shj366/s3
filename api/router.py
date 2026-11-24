from fastapi import APIRouter

from backend.core.conf import settings
from backend.plugin.s3.api.v1.file import router as file_router
from backend.plugin.s3.api.v1.object import router as object_router
from backend.plugin.s3.api.v1.storage import router as storage_router

v1 = APIRouter(prefix=f'{settings.FASTAPI_API_V1_PATH}/s3', tags=['S3'])

v1.include_router(storage_router, prefix='/storages')
v1.include_router(file_router, prefix='/files')
v1.include_router(object_router, prefix='/objects')
