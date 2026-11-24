from typing import Literal

from pydantic import BaseModel, Field

from backend.common.schema import SchemaBase


class S3FileUploadQueryParam(SchemaBase):
    """S3 文件上传查询参数"""

    storage: int = Field(description='S3 存储 ID')


class GetS3FileDetail(SchemaBase):
    """S3 对象详情"""

    storage_id: int = Field(description='S3 存储 ID')
    key: str = Field(description='对象键')


class PreviewFileResponse(BaseModel):
    """预览文件响应"""

    key: str = Field(..., description='预览文件在存储中的唯一标识')
    preview_url: str = Field(..., description='预览文件访问 URL（预签名）')
    size: int = Field(..., description='预览文件大小（字节）')
    content_type: str = Field(..., description='预览文件 MIME 类型')
    filename: str = Field(..., description='预览文件原始文件名')
    bucket: str = Field(..., description='存储桶名称')


class FileUploadResponse(BaseModel):
    """文件上传响应"""

    key: str = Field(..., description='文件在存储中的唯一标识')
    preview_url: str = Field(..., description='文件访问 URL（预签名）')
    size: int = Field(..., description='文件大小（字节）')
    content_type: str = Field(..., description='文件 MIME 类型')
    filename: str = Field(..., description='原始文件名')
    bucket: str = Field(..., description='存储桶名称')
    preview: PreviewFileResponse | None = Field(
        default=None,
        description='生成的预览文件信息（如果请求生成预览）',
    )


class FileInfoResponse(BaseModel):
    """文件信息响应"""

    key: str = Field(..., description='文件 key')
    size: int = Field(..., description='文件大小（字节）')
    content_type: str = Field(..., description='文件 MIME 类型')
    last_modified: str = Field(..., description='最后修改时间')
    etag: str = Field('', description='文件 ETag')


class FileListItem(BaseModel):
    """文件列表项"""

    key: str = Field(..., description='文件 key')
    size: int = Field(..., description='文件大小（字节）')
    last_modified: str = Field(..., description='最后修改时间')
    etag: str = Field('', description='文件 ETag')


class FileListResponse(BaseModel):
    """文件列表响应"""

    files: list[FileListItem] = Field(default_factory=list, description='文件列表')
    total: int = Field(0, description='当前页文件数量')
    prefix: str = Field('', description='查询前缀')
    is_truncated: bool = Field(False, description='是否有更多文件')
    next_token: str | None = Field(None, description='下一页 token')


class DeleteFilesRequest(BaseModel):
    """批量删除请求"""

    keys: list[str] = Field(..., description='要删除的文件 key 列表', min_length=1)


class DeleteFilesResponse(BaseModel):
    """批量删除响应"""

    deleted: list[str] = Field(default_factory=list, description='已删除的文件 key 列表')
    deleted_count: int = Field(0, description='成功删除数量')
    errors: list[dict] = Field(default_factory=list, description='删除失败的文件信息')
    error_count: int = Field(0, description='删除失败数量')


class PresignedUrlRequest(BaseModel):
    """预签名 URL 请求"""

    key: str = Field(..., description='文件 key')
    expires_in: int = Field(3600, description='URL 有效期（秒）', ge=60, le=604800)
    for_upload: bool = Field(False, description='是否用于上传')


class PresignedUrlResponse(BaseModel):
    """预签名 URL 响应"""

    url: str = Field(..., description='预签名 URL')
    key: str = Field(..., description='文件 key')
    expires_in: int | None = Field(None, description='有效期（秒）')
    for_upload: bool = Field(False, description='是否为上传 URL')


class GenerateUploadUrlRequest(BaseModel):
    """生成上传 URL 请求（前端直传）"""

    filename: str = Field(..., description='文件名')
    prefix: str = Field('', description='存储路径前缀')
    content_type: str = Field('application/octet-stream', description='文件类型')
    expires_in: int = Field(3600, description='URL 有效期（秒）', ge=60, le=604800)


class GenerateUploadUrlResponse(BaseModel):
    """生成上传 URL 响应"""

    upload_url: str = Field(..., description='上传用预签名 URL')
    download_url: str = Field(..., description='下载用预签名 URL')
    key: str = Field(..., description='文件 key')
    expires_in: int = Field(..., description='有效期（秒）')


class PresignedUrlItem(BaseModel):
    """预签名 URL 项"""

    key: str = Field(..., description='文件 key')
    url: str | None = Field(None, description='预签名 URL')


class FileUpload(BaseModel):
    """文件上传基础模型"""

    name: str
    url: str
    size: int | None = None
    type: str | None = None
    status: Literal['done', 'uploading', 'error', 'removed'] | None = 'done'
    preview: PreviewFileResponse | None = None  # 存储预览信息
