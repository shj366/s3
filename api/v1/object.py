#!/usr/bin/env python3
"""
S3 对象 API 端点

提供与下游对象存储对等的对象操作能力：上传（含预览）、批量上传、下载、
预览、删除、批量删除、列表、文件信息、预签名 URL、前端直传上传 URL 与
存在性检查。存储配置来源于 s3_storage 表，未指定 storage 时使用默认存储。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Path, Query, UploadFile
from fastapi.responses import Response

from backend.common.response.response_code import CustomResponse
from backend.common.response.response_schema import ResponseModel, ResponseSchemaModel, response_base
from backend.common.security.jwt import DependsJwtAuth
from backend.common.security.permission import RequestPermission
from backend.common.security.rbac import DependsRBAC
from backend.database.db import CurrentSession
from backend.plugin.s3.schema.file import (
    DeleteFilesRequest,
    DeleteFilesResponse,
    FileInfoResponse,
    FileListResponse,
    FileUploadResponse,
    GenerateUploadUrlRequest,
    GenerateUploadUrlResponse,
    PresignedUrlItem,
    PresignedUrlResponse,
)
from backend.plugin.s3.service.object_service import s3_object_service

router = APIRouter()


@router.post(
    '/upload',
    summary='上传文件',
    description='上传单个文件到 S3 存储，可同步生成预览图',
    dependencies=[
        Depends(RequestPermission('s3:file:upload')),
        DependsRBAC,
    ],
)
async def upload_file(
    db: CurrentSession,
    file: Annotated[UploadFile, File(description='要上传的文件')],
    prefix: Annotated[str, Query(description='存储路径前缀')] = '',
    generate_preview: Annotated[
        bool,
        Query(description='是否在上传时同步生成预览图', examples=[False]),
    ] = False,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[FileUploadResponse]:
    """上传文件到 S3"""
    result = await s3_object_service.upload_file(
        db=db,
        file_obj=file.file,
        filename=file.filename or 'unnamed',
        prefix=prefix,
        content_type=file.content_type,
        generate_preview=generate_preview,
        storage_id=storage,
    )

    # 移除 url 字段，防止前端组件自动绑定预签名 URL
    if 'url' in result:
        result['preview_url'] = result.pop('url')

    return response_base.success(data=result)


@router.post(
    '/upload/multiple',
    summary='批量上传文件',
    description='批量上传多个文件到 S3 存储',
    dependencies=[
        Depends(RequestPermission('s3:file:upload')),
        DependsRBAC,
    ],
)
async def upload_multiple_files(
    db: CurrentSession,
    files: Annotated[list[UploadFile], File(description='要上传的文件列表')],
    prefix: Annotated[str, Query(description='存储路径前缀')] = '',
    generate_preview: Annotated[
        bool,
        Query(description='是否在上传时同步生成预览图', examples=[False]),
    ] = False,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[list[FileUploadResponse]]:
    """批量上传文件到 S3"""
    import asyncio

    tasks = [
        s3_object_service.upload_file(
            db=db,
            file_obj=file.file,
            filename=file.filename or 'unnamed',
            prefix=prefix,
            content_type=file.content_type,
            generate_preview=generate_preview,
            storage_id=storage,
        )
        for file in files
    ]
    results = await asyncio.gather(*tasks)

    # 统一将 url 字段重命名为 preview_url 以匹配前端期望
    for result in results:
        if 'url' in result:
            result['preview_url'] = result.pop('url')

    return response_base.success(data=results)


@router.get(
    '/download/{key:path}',
    summary='下载文件',
    description='从 S3 下载指定文件',
    dependencies=[DependsJwtAuth],
)
async def download_file(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> Response:
    """下载文件"""
    content, content_type, filename = await s3_object_service.download_file(
        db=db,
        key=key,
        storage_id=storage,
    )

    return Response(
        content=content,
        media_type=content_type,
        headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
            'Content-Length': str(len(content)),
        },
    )


@router.get(
    '/preview/{key:path}',
    summary='预览文件',
    description='在线预览文件内容',
    dependencies=[DependsJwtAuth],
)
async def preview_file(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> Response:
    """预览文件（不下载）"""
    content, content_type, filename = await s3_object_service.download_file(
        db=db,
        key=key,
        storage_id=storage,
    )

    return Response(
        content=content,
        media_type=content_type,
        headers={
            'Content-Disposition': f'inline; filename="{filename}"',
            'Content-Length': str(len(content)),
        },
    )


@router.delete(
    '/{key:path}',
    summary='删除单个文件',
    description='从 S3 删除指定文件',
    dependencies=[
        Depends(RequestPermission('s3:file:del')),
        DependsRBAC,
    ],
)
async def delete_file(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseModel:
    """删除单个文件"""
    success = await s3_object_service.delete_file(
        db=db,
        key=key,
        storage_id=storage,
    )
    if success:
        return response_base.success(data='文件删除成功')
    return response_base.fail(res=CustomResponse(code=400, msg='文件删除失败'))


@router.post(
    '/delete/batch',
    summary='批量删除文件',
    description='批量删除多个文件',
    dependencies=[
        Depends(RequestPermission('s3:file:del')),
        DependsRBAC,
    ],
)
async def delete_files_batch(
    db: CurrentSession,
    request: DeleteFilesRequest,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[DeleteFilesResponse]:
    """批量删除文件"""
    result = await s3_object_service.delete_files(
        db=db,
        keys=request.keys,
        storage_id=storage,
    )
    return response_base.success(data=result)


@router.get(
    '/list',
    summary='列出文件',
    description='列出 S3 中的文件',
    dependencies=[DependsJwtAuth],
)
async def list_files(
    db: CurrentSession,
    prefix: Annotated[str, Query(description='文件路径前缀过滤')] = '',
    max_keys: Annotated[int, Query(description='最大返回数量', ge=1, le=1000)] = 100,
    continuation_token: Annotated[str | None, Query(description='分页 token')] = None,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[FileListResponse]:
    """列出文件"""
    result = await s3_object_service.list_files(
        db=db,
        prefix=prefix,
        max_keys=max_keys,
        continuation_token=continuation_token,
        storage_id=storage,
    )
    return response_base.success(data=result)


@router.get(
    '/info/{key:path}',
    summary='获取文件信息',
    description='获取指定文件的元信息',
    dependencies=[DependsJwtAuth],
)
async def get_file_info(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[FileInfoResponse]:
    """获取文件信息"""
    info = await s3_object_service.get_file_info(
        db=db,
        key=key,
        storage_id=storage,
    )
    if info:
        return response_base.success(data=info)
    return response_base.fail(res=CustomResponse(code=400, msg='文件不存在'))


@router.get(
    '/presigned/{key:path}',
    summary='获取预签名URL',
    description='获取文件的预签名访问URL',
    dependencies=[DependsJwtAuth],
)
async def get_presigned_url(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    expires_in: Annotated[int | None, Query(description='URL有效期（秒）', ge=0, le=31536000)] = None,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[PresignedUrlResponse]:
    """获取预签名 URL"""
    url = await s3_object_service.generate_presigned_url(
        db=db,
        key=key,
        expires_in=expires_in,
        storage_id=storage,
    )
    return response_base.success(
        data={
            'url': url,
            'key': key,
            'expires_in': expires_in,
            'for_upload': False,
        }
    )


@router.post(
    '/urls',
    summary='批量获取预签名URL',
    description='批量获取文件的预签名访问URL',
    dependencies=[DependsJwtAuth],
)
async def get_presigned_urls(
    db: CurrentSession,
    keys: Annotated[list[str], Body(description='文件 key 列表')],
    expires_in: Annotated[int | None, Query(description='URL有效期（秒）', ge=0, le=31536000)] = None,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[list[PresignedUrlItem]]:
    """批量获取预签名 URL"""
    results = await s3_object_service.generate_presigned_urls(
        db=db,
        keys=keys,
        expires_in=expires_in,
        storage_id=storage,
    )
    return response_base.success(data=results)


@router.post(
    '/presigned/upload',
    summary='生成上传URL',
    description='生成前端直传用的预签名URL',
    dependencies=[
        Depends(RequestPermission('s3:file:upload')),
        DependsRBAC,
    ],
)
async def generate_upload_url(
    db: CurrentSession,
    request: GenerateUploadUrlRequest,
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[GenerateUploadUrlResponse]:
    """生成前端直传用的预签名 URL"""
    result = await s3_object_service.generate_upload_url(
        db=db,
        filename=request.filename,
        prefix=request.prefix,
        content_type=request.content_type,
        expires_in=request.expires_in,
        storage_id=storage,
    )
    return response_base.success(data=result)


@router.get(
    '/exists/{key:path}',
    summary='检查文件是否存在',
    description='检查指定文件是否存在',
    dependencies=[DependsJwtAuth],
)
async def check_file_exists(
    db: CurrentSession,
    key: Annotated[str, Path(description='文件 key')],
    storage: Annotated[int | None, Query(description='S3 存储 ID，不传使用默认存储')] = None,
) -> ResponseSchemaModel[dict]:
    """检查文件是否存在"""
    exists = await s3_object_service.file_exists(
        db=db,
        key=key,
        storage_id=storage,
    )
    return response_base.success(data={'key': key, 'exists': exists})