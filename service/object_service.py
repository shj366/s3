#!/usr/bin/env python3
"""
S3 对象服务

提供与下游对象存储对等的对象操作能力：上传（含预览）、下载、删除、
列表、文件信息、存在性检查、预签名 URL、生命周期规则等。
存储配置来源于 s3_storage 表，未指定存储时使用默认存储。
"""

from __future__ import annotations

import asyncio
import mimetypes

from typing import TYPE_CHECKING, Any, BinaryIO

from backend.common.log import log
from backend.common.exception import errors
from backend.plugin.s3.model import S3Storage
from backend.plugin.s3.service.file_service import s3_file_service
from backend.plugin.s3.utils import s3_client
from backend.plugin.s3.utils.preview_generator import create_preview_from_content

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_URL_EXPIRES = 3600


class S3ObjectService:
    """S3 对象服务类"""

    @staticmethod
    async def upload_file(
        *,
        db: AsyncSession | None = None,
        file_obj: BinaryIO,
        filename: str,
        prefix: str = '',
        content_type: str | None = None,
        generate_preview: bool = False,
        preview_prefix: str = 'previews',
        storage_id: int | None = None,
        s3_storage: S3Storage | None = None,
    ) -> dict[str, Any]:
        """
        上传文件到 S3

        :param db: 数据库会话；（传 s3_storage 时可省略）
        :param file_obj: 文件对象（二进制模式）
        :param filename: 原始文件名
        :param prefix: 存储路径前缀（如 'documents', 'images'）
        :param content_type: 文件 MIME 类型
        :param generate_preview: 是否在上传时同步生成预览图
        :param preview_prefix: 预览文件存储路径前缀
        :param storage_id: S3 存储 ID，未指定时使用默认存储
        :param s3_storage: 已解析的 S3 存储对象；提供时跳过 storage 解析（用于并发批量上传）
        :return: 上传结果信息
        """
        if s3_storage is None:
            if db is None:
                raise ValueError('s3_storage 与 db 至少提供一个，用于解析 S3 存储')
            s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)

        key = s3_client.generate_object_key(filename, prefix)
        content = file_obj.read()
        file_size = len(content)
        if not content_type:
            content_type = s3_client.guess_content_type(filename)

        await s3_client.upload_bytes(
            s3_storage=s3_storage,
            key=key,
            content=content,
            content_type=content_type,
        )
        url = await s3_client.generate_presigned_url(s3_storage=s3_storage, key=key)

        preview_info = None
        if generate_preview:
            preview_result = create_preview_from_content(content, filename)
            if preview_result:
                preview_io, preview_filename = preview_result
                preview_bytes = preview_io.getvalue()
                preview_key = s3_client.generate_object_key(preview_filename, preview_prefix)
                preview_content_type = s3_client.guess_content_type(preview_filename)
                await s3_client.upload_bytes(
                    s3_storage=s3_storage,
                    key=preview_key,
                    content=preview_bytes,
                    content_type=preview_content_type,
                )
                preview_url = await s3_client.generate_presigned_url(
                    s3_storage=s3_storage,
                    key=preview_key,
                )
                preview_info = {
                    'key': preview_key,
                    'preview_url': preview_url,
                    'size': len(preview_bytes),
                    'content_type': preview_content_type,
                    'filename': preview_filename,
                    'bucket': s3_storage.bucket,
                }

        log.info(f'文件上传成功: {key}, 大小: {file_size} bytes')

        result = {
            'key': key,
            'url': url,
            'size': file_size,
            'content_type': content_type,
            'filename': filename,
            'bucket': s3_storage.bucket,
        }
        if preview_info:
            result['preview'] = preview_info
        return result

    @staticmethod
    async def generate_preview_for_existing_file(
        *,
        db: AsyncSession,
        key: str,
        preview_prefix: str = 'previews',
        original_filename: str | None = None,
        storage_id: int | None = None,
    ) -> dict[str, Any] | None:
        """
        为已存在的文件生成带水印预览并上传，返回 preview 信息

        :param db: 数据库会话
        :param key: 原文件对象键
        :param preview_prefix: 预览文件存储路径前缀
        :param original_filename: 原始文件名
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        try:
            content, _content_type = await s3_client.download_object(s3_storage=s3_storage, key=key)
        except Exception as exc:
            log.error(f'下载原文件失败，无法生成预览: {exc}')
            return None

        source_filename = original_filename or key.rsplit('/', 1)[-1]
        preview_result = create_preview_from_content(content, source_filename)
        if not preview_result:
            log.warning(f'文件 {key} 不支持生成预览，已跳过')
            return None

        preview_io, preview_filename = preview_result
        preview_bytes = preview_io.getvalue()
        preview_key = s3_client.generate_object_key(preview_filename, preview_prefix)
        preview_content_type = s3_client.guess_content_type(preview_filename)

        await s3_client.upload_bytes(
            s3_storage=s3_storage,
            key=preview_key,
            content=preview_bytes,
            content_type=preview_content_type,
        )

        return {
            'key': preview_key,
            'size': len(preview_bytes),
            'content_type': preview_content_type,
            'filename': preview_filename,
            'bucket': s3_storage.bucket,
        }

    @staticmethod
    async def ensure_lifecycle_rule(
        *,
        db: AsyncSession,
        rule_id: str,
        prefix: str,
        expiration_days: int,
        storage_id: int | None = None,
    ) -> None:
        """
        确保指定前缀的对象按生命周期自动删除，不覆盖其他规则

        :param db: 数据库会话
        :param rule_id: 规则 ID
        :param prefix: 对象前缀
        :param expiration_days: 过期天数
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        await s3_client.ensure_lifecycle_rule(
            s3_storage=s3_storage,
            rule_id=rule_id,
            prefix=prefix,
            expiration_days=expiration_days,
        )

    @staticmethod
    async def download_file(
        *,
        db: AsyncSession,
        key: str,
        storage_id: int | None = None,
    ) -> tuple[bytes, str, str]:
        """
        从 S3 下载文件

        :param db: 数据库会话
        :param key: 对象键
        :param storage_id: S3 存储 ID
        :return: (文件内容, content_type, 文件名)
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        try:
            content, content_type = await s3_client.download_object(s3_storage=s3_storage, key=key)
        except Exception as exc:
            log.error(f'下载文件失败: {exc}')
            raise errors.NotFoundError(msg='文件不存在') from exc

        filename = key.rsplit('/', 1)[-1] if '/' in key else key
        log.info(f'文件下载成功: {key}')
        return content, content_type, filename

    @staticmethod
    async def delete_file(
        *,
        db: AsyncSession,
        key: str,
        storage_id: int | None = None,
    ) -> bool:
        """
        删除单个文件

        :param db: 数据库会话
        :param key: 对象键
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        try:
            result = await s3_client.delete_objects(s3_storage=s3_storage, keys=[key])
            deleted = result.get('deleted_count', 0) > 0
        except Exception as exc:
            log.error(f'删除文件失败: {exc}')
            return False
        if deleted:
            log.info(f'文件删除成功: {key}')
        return deleted

    @staticmethod
    async def delete_files(
        *,
        db: AsyncSession,
        keys: list[str],
        storage_id: int | None = None,
    ) -> dict[str, Any]:
        """
        批量删除文件

        :param db: 数据库会话
        :param keys: 对象键列表
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        result = await s3_client.delete_objects(s3_storage=s3_storage, keys=keys)
        log.info(
            f'批量删除完成: 成功 {result["deleted_count"]} 个, 失败 {result["error_count"]} 个'
        )
        return result

    @staticmethod
    async def list_files(
        *,
        db: AsyncSession,
        prefix: str = '',
        max_keys: int = 100,
        continuation_token: str | None = None,
        storage_id: int | None = None,
    ) -> dict[str, Any]:
        """
        列出文件

        :param db: 数据库会话
        :param prefix: 前缀过滤
        :param max_keys: 最大返回数量
        :param continuation_token: 分页 token
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        return await s3_client.list_objects(
            s3_storage=s3_storage,
            prefix=prefix,
            max_keys=max_keys,
            continuation_token=continuation_token,
        )

    @staticmethod
    async def get_file_info(
        *,
        db: AsyncSession,
        key: str,
        storage_id: int | None = None,
    ) -> dict[str, Any] | None:
        """
        获取文件信息

        :param db: 数据库会话
        :param key: 对象键
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        return await s3_client.head_object(s3_storage=s3_storage, key=key)

    @staticmethod
    async def file_exists(
        *,
        db: AsyncSession,
        key: str,
        storage_id: int | None = None,
    ) -> bool:
        """
        检查文件是否存在

        :param db: 数据库会话
        :param key: 对象键
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        return await s3_client.object_exists(s3_storage=s3_storage, key=key)

    @staticmethod
    async def generate_presigned_url(
        *,
        db: AsyncSession,
        key: str,
        expires_in: int | None = None,
        for_upload: bool = False,
        storage_id: int | None = None,
    ) -> str:
        """
        生成预签名 URL

        :param db: 数据库会话
        :param key: 对象键
        :param expires_in: 过期时间（秒）
        :param for_upload: 是否用于上传（PUT）
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        if expires_in is None:
            expires_in = DEFAULT_URL_EXPIRES
        return await s3_client.generate_presigned_url(
            s3_storage=s3_storage,
            key=key,
            expires_in=expires_in,
            for_upload=for_upload,
        )

    @staticmethod
    async def generate_presigned_urls(
        *,
        db: AsyncSession,
        keys: list[str],
        expires_in: int | None = None,
        storage_id: int | None = None,
    ) -> list[dict[str, str | None]]:
        """
        批量生成预签名 URL

        :param db: 数据库会话
        :param keys: 对象键列表
        :param expires_in: 过期时间（秒）
        :param storage_id: S3 存储 ID
        :return: URL 列表 [{'key': '...', 'url': '...'}, ...]
        """
        if not keys:
            return []
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        if expires_in is None:
            expires_in = DEFAULT_URL_EXPIRES
        tasks = [
            s3_client.generate_presigned_url(
                s3_storage=s3_storage,
                key=key,
                expires_in=expires_in,
            )
            for key in keys
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        output: list[dict[str, str | None]] = []
        for key, result in zip(keys, results):
            item: dict[str, str | None] = {'key': key, 'url': None}
            if not isinstance(result, Exception):
                item['url'] = result
            else:
                log.error(f'生成预签名 URL 失败 ({key}): {result}')
            output.append(item)
        return output

    @staticmethod
    async def generate_upload_url(
        *,
        db: AsyncSession,
        filename: str,
        prefix: str = '',
        content_type: str = 'application/octet-stream',
        expires_in: int = 3600,
        storage_id: int | None = None,
    ) -> dict[str, Any]:
        """
        生成前端直传用的预签名 URL

        :param db: 数据库会话
        :param filename: 文件名
        :param prefix: 存储路径前缀
        :param content_type: 文件类型
        :param expires_in: 有效期（秒）
        :param storage_id: S3 存储 ID
        :return:
        """
        s3_storage = await s3_file_service._resolve_storage(db=db, storage_id=storage_id)
        key = s3_client.generate_object_key(filename, prefix)
        upload_url = await s3_client.generate_presigned_url(
            s3_storage=s3_storage,
            key=key,
            expires_in=expires_in,
            for_upload=True,
        )
        download_url = await s3_client.generate_presigned_url(
            s3_storage=s3_storage,
            key=key,
            expires_in=expires_in,
        )
        return {
            'upload_url': upload_url,
            'download_url': download_url,
            'key': key,
            'expires_in': expires_in,
        }

    @staticmethod
    async def cleanup_object_attachments(
        *,
        db: AsyncSession,
        objs: Any,
        fields: list[str] | None = None,
        storage_id: int | None = None,
    ) -> None:
        """
        清理对象的附件文件

        :param db: 数据库会话
        :param objs: 包含附件信息的对象列表
        :param fields: 存储附件信息的字段名列表
        :param storage_id: S3 存储 ID
        :return:
        """
        if fields is None:
            fields = ['file_url', 'preview_url']
        keys: list[str] = []
        for obj in objs:
            for field in fields:
                val = getattr(obj, field, None)
                if not val:
                    continue

                # 处理列表形式（JSON 数组）
                if isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict) and 'url' in item:
                            keys.append(item['url'])
                        elif isinstance(item, str):
                            keys.append(item)
                # 处理字典形式
                elif isinstance(val, dict) and 'url' in val:
                    keys.append(val['url'])
                # 处理字符串形式（直接存储 key）
                elif isinstance(val, str):
                    keys.append(val)

        if keys:
            log.info(f'开始清理附件文件，共 {len(keys)} 个')
            try:
                await S3ObjectService.delete_files(
                    db=db,
                    keys=keys,
                    storage_id=storage_id,
                )
            except Exception as exc:
                log.error(f'清理附件文件失败: {exc}')


s3_object_service: S3ObjectService = S3ObjectService()