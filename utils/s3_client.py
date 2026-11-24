#!/usr/bin/env python3
"""
S3 兼容底层存储工具

基于 boto3 实现预签名 URL、生命周期规则、对象列举/元信息/批量删除等能力。
这些操作是 opendal AsyncOperator 不支持的，因此单独用 boto3 实现。
所有存储配置均来源于 s3_storage 表（S3Storage 模型），不读取 .env。
"""

from __future__ import annotations

import asyncio
import mimetypes
import uuid

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Callable, TypeVar

import boto3

from botocore.config import Config
from botocore.exceptions import ClientError

from backend.common.log import log
from backend.plugin.s3.model import S3Storage
from backend.plugin.s3.utils.file_ops import normalize_object_key

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

# 线程池用于执行同步的 boto3 操作
_executor = ThreadPoolExecutor(max_workers=4)
T = TypeVar('T')


def build_s3_client(s3_storage: S3Storage) -> S3Client:
    """
    基于 S3 存储配置构建 boto3 客户端

    :param s3_storage: S3 存储
    :return:
    """
    config = Config(
        signature_version='s3v4',
        s3={'addressing_style': 'path'},
        retries={'max_attempts': 3, 'mode': 'standard'},
    )
    return boto3.client(
        's3',
        endpoint_url=s3_storage.endpoint,
        aws_access_key_id=s3_storage.access_key,
        aws_secret_access_key=s3_storage.secret_key,
        region_name=s3_storage.region or 'us-east-1',
        config=config,
    )


async def run_in_executor(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """在线程池中运行同步的 boto3 调用。"""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, lambda: func(*args, **kwargs))


def generate_object_key(filename: str, prefix: str = '') -> str:
    """
    生成唯一的对象 key

    :param filename: 原始文件名
    :param prefix: 存储路径前缀
    :return:
    """
    timestamp = datetime.now(UTC).strftime('%Y%m%d_%H%M%S')
    unique_id = uuid.uuid4().hex[:8]

    ext = ''
    if '.' in filename:
        ext = '.' + filename.rsplit('.', 1)[-1].lower()

    clean_name = ''.join(
        c if c.isalnum() or c in ('_', '-') else '_' for c in filename.rsplit('.', 1)[0]
    )
    clean_name = clean_name[:50]

    key = f'{clean_name}_{timestamp}_{unique_id}{ext}'
    if prefix:
        key = f'{prefix.strip("/")}/{key}'
    return key


def guess_content_type(filename: str) -> str:
    """
    根据文件名推断 MIME 类型

    :param filename: 文件名
    :return:
    """
    content_type, _ = mimetypes.guess_type(filename)
    return content_type or 'application/octet-stream'


async def upload_bytes(*, s3_storage: S3Storage, key: str, content: bytes, content_type: str) -> str:
    """
    写入对象并返回对象 key

    :param s3_storage: S3 存储
    :param key: 对象键
    :param content: 对象内容
    :param content_type: MIME 类型
    :return:
    """
    object_key = normalize_object_key(key)
    client = build_s3_client(s3_storage)

    def _upload() -> None:
        client.put_object(
            Bucket=s3_storage.bucket,
            Key=object_key,
            Body=content,
            ContentType=content_type,
        )

    await run_in_executor(_upload)
    return object_key


async def download_object(*, s3_storage: S3Storage, key: str) -> tuple[bytes, str]:
    """
    读取对象内容

    :param s3_storage: S3 存储
    :param key: 对象键
    :return: (content, content_type)
    """
    object_key = normalize_object_key(key)
    client = build_s3_client(s3_storage)

    def _download() -> tuple[bytes, str]:
        response = client.get_object(Bucket=s3_storage.bucket, Key=object_key)
        content = response['Body'].read()
        content_type = response.get('ContentType', 'application/octet-stream')
        return content, content_type

    return await run_in_executor(_download)


async def delete_objects(*, s3_storage: S3Storage, keys: list[str]) -> dict[str, Any]:
    """
    批量删除对象

    :param s3_storage: S3 存储
    :param keys: 对象键列表
    :return:
    """
    if not keys:
        return {'deleted': [], 'deleted_count': 0, 'errors': [], 'error_count': 0}
    client = build_s3_client(s3_storage)
    objects = [{'Key': normalize_object_key(key)} for key in keys]

    def _delete_batch() -> dict[str, Any]:
        return client.delete_objects(Bucket=s3_storage.bucket, Delete={'Objects': objects, 'Quiet': False})

    response = await run_in_executor(_delete_batch)
    deleted = [obj['Key'] for obj in response.get('Deleted', [])]
    errors = response.get('Errors', [])
    return {
        'deleted': deleted,
        'deleted_count': len(deleted),
        'errors': errors,
        'error_count': len(errors),
    }


async def list_objects(
    *,
    s3_storage: S3Storage,
    prefix: str = '',
    max_keys: int = 100,
    continuation_token: str | None = None,
) -> dict[str, Any]:
    """
    列举对象

    :param s3_storage: S3 存储
    :param prefix: 前缀过滤
    :param max_keys: 最大返回数量
    :param continuation_token: 分页 token
    :return:
    """
    client = build_s3_client(s3_storage)

    def _list() -> dict[str, Any]:
        params = {'Bucket': s3_storage.bucket, 'MaxKeys': max_keys}
        if prefix:
            params['Prefix'] = prefix.strip('/')
        if continuation_token:
            params['ContinuationToken'] = continuation_token
        return client.list_objects_v2(**params)

    response = await run_in_executor(_list)

    files = [
        {
            'key': obj['Key'],
            'size': obj['Size'],
            'last_modified': obj['LastModified'].isoformat(),
            'etag': obj.get('ETag', '').strip('"'),
        }
        for obj in response.get('Contents', [])
    ]

    return {
        'files': files,
        'total': len(files),
        'prefix': prefix,
        'is_truncated': response.get('IsTruncated', False),
        'next_token': response.get('NextContinuationToken'),
    }


async def head_object(*, s3_storage: S3Storage, key: str) -> dict[str, Any] | None:
    """
    获取对象元信息，对象不存在时返回 None

    :param s3_storage: S3 存储
    :param key: 对象键
    :return:
    """
    object_key = normalize_object_key(key)
    client = build_s3_client(s3_storage)

    def _head() -> dict[str, Any]:
        return client.head_object(Bucket=s3_storage.bucket, Key=object_key)

    try:
        response = await run_in_executor(_head)
    except ClientError as exc:
        if exc.response.get('Error', {}).get('Code') == '404':
            return None
        log.error(f'获取对象元信息失败: {exc}')
        raise
    return {
        'key': object_key,
        'size': response['ContentLength'],
        'content_type': response.get('ContentType', 'application/octet-stream'),
        'last_modified': response['LastModified'].isoformat(),
        'etag': response.get('ETag', '').strip('"'),
    }


async def object_exists(*, s3_storage: S3Storage, key: str) -> bool:
    """
    检查对象是否存在

    :param s3_storage: S3 存储
    :param key: 对象键
    :return:
    """
    return (await head_object(s3_storage=s3_storage, key=key)) is not None


async def generate_presigned_url(
    *,
    s3_storage: S3Storage,
    key: str,
    expires_in: int | None = None,
    for_upload: bool = False,
) -> str:
    """
    生成预签名 URL

    :param s3_storage: S3 存储
    :param key: 对象键
    :param expires_in: 过期时间（秒）
    :param for_upload: 是否用于上传（PUT）
    :return:
    """
    object_key = normalize_object_key(key)
    client = build_s3_client(s3_storage)
    method = 'put_object' if for_upload else 'get_object'

    def _generate() -> str:
        return client.generate_presigned_url(
            ClientMethod=method,
            Params={'Bucket': s3_storage.bucket, 'Key': object_key},
            ExpiresIn=expires_in,
        )

    return await run_in_executor(_generate)


async def ensure_lifecycle_rule(
    *,
    s3_storage: S3Storage,
    rule_id: str,
    prefix: str,
    expiration_days: int,
) -> None:
    """
    确保指定前缀的对象按生命周期自动删除，不覆盖其他规则

    :param s3_storage: S3 存储
    :param rule_id: 规则 ID
    :param prefix: 对象前缀
    :param expiration_days: 保留天数
    :return:
    """
    if expiration_days < 1:
        raise ValueError('生命周期保留天数必须大于 0')
    normalized_prefix = prefix.strip('/') + '/'
    client = build_s3_client(s3_storage)

    def _configure() -> None:
        try:
            response = client.get_bucket_lifecycle_configuration(Bucket=s3_storage.bucket)
            rules = response.get('Rules', [])
        except ClientError as exc:
            code = exc.response.get('Error', {}).get('Code')
            if code in {'NoSuchLifecycleConfiguration', '404'}:
                rules = []
            else:
                raise

        rules = [rule for rule in rules if rule.get('ID') != rule_id]
        rules.append(
            {
                'ID': rule_id,
                'Status': 'Enabled',
                'Filter': {'Prefix': normalized_prefix},
                'Expiration': {'Days': expiration_days},
            },
        )
        client.put_bucket_lifecycle_configuration(
            Bucket=s3_storage.bucket,
            LifecycleConfiguration={'Rules': rules},
        )

    await run_in_executor(_configure)