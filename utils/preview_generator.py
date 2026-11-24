#!/usr/bin/env python3
"""
S3 文件预览生成工具

根据文件内容创建带水印的预览图（JPG），支持图片 / PDF / DOCX 类型。
"""

from __future__ import annotations

import io
import math

from pathlib import Path
from typing import BinaryIO

import pymupdf

from PIL import Image, ImageDraw, ImageFont
from docx import Document

from backend.common.log import log
from backend.core.path_conf import BASE_PATH

# 水印文本
WATERMARK_TEXT = '仅供预览样式，如需使用请获取最新的原件'
# 字体文件路径 (相对于项目根目录)
FONT_PATH = BASE_PATH / 'static' / 'fonts' / 'SourceHanSans.otf'


def add_watermark(image: Image.Image) -> Image.Image:
    """为图片添加一个从左下到右上横跨的、倾斜的水印"""
    log.info('开始为图片添加水印 (对角线样式 V3)...')
    base_image = image.convert('RGBA')
    watermark_text = WATERMARK_TEXT

    # 计算图像对角线长度
    diag_length = int((base_image.width**2 + base_image.height**2) ** 0.5)

    try:
        # --- 动态计算字体大小 ---
        temp_font_size = 100
        temp_font = ImageFont.truetype(str(FONT_PATH), temp_font_size)
        temp_draw = ImageDraw.Draw(Image.new('RGBA', (0, 0)))
        text_bbox = temp_draw.textbbox((0, 0), watermark_text, font=temp_font)
        temp_text_width = text_bbox[2] - text_bbox[0]
        final_font_size = int(temp_font_size * (diag_length / temp_text_width) * 0.95)  # 稍微增大以更好地填充
        font = ImageFont.truetype(str(FONT_PATH), final_font_size)
        log.info(f'成功加载字体 {FONT_PATH}，动态计算字号为: {final_font_size}')
    except OSError:
        log.error(f'字体文件未找到于 {FONT_PATH}。水印将使用备用英文字体。')
        final_font_size = int(base_image.height / 15)
        font = ImageFont.load_default(size=final_font_size)
        watermark_text = 'PREVIEW ONLY'

    # --- 使用 font.getbbox 解决字体裁剪问题 ---
    # getbbox 返回 (left, top, right, bottom)，其中 top 可能为负
    left, top, right, bottom = font.getbbox(watermark_text)
    text_width = right - left
    text_height = bottom - top
    log.info(f'最终水印文本精确尺寸: {text_width}x{text_height}')

    # 创建一个刚好能容纳文本的透明图层
    text_layer = Image.new('RGBA', (text_width, text_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_layer)
    text_color = (255, 0, 0, 128)  # 半透明红色
    # 使用 left, top 偏移量来绘制，确保所有部分都在画布上
    draw.text((-left, -top), watermark_text, font=font, fill=text_color)

    # --- 动态计算角度以实现 左下->右上 ---
    # 正数表示逆时针
    angle = math.degrees(math.atan2(base_image.height, base_image.width))
    rotated_text_layer = text_layer.rotate(angle, expand=1, resample=Image.Resampling.BICUBIC)
    log.info(f'文本图层已逆时针旋转 {angle:.2f} 度')

    # 计算粘贴位置，使其居中
    paste_x = (base_image.width - rotated_text_layer.width) // 2
    paste_y = (base_image.height - rotated_text_layer.height) // 2

    # 将旋转后的水印粘贴到原图上
    base_image.paste(rotated_text_layer, (paste_x, paste_y), rotated_text_layer)
    log.info('水印已合成到原图')

    return base_image.convert('RGB')


def create_preview_from_content(file_content: bytes, filename: str) -> tuple[BinaryIO, str] | None:
    """根据文件内容创建带水印的预览图，并返回 BytesIO 对象和新文件名"""
    file_suffix = Path(filename).suffix.lower()
    output_image = None

    try:
        if file_suffix in ['.jpg', '.jpeg', '.png', '.bmp']:
            image = Image.open(io.BytesIO(file_content))
            output_image = add_watermark(image)
        elif file_suffix == '.pdf':
            pdf_doc = pymupdf.open(stream=file_content, filetype='pdf')
            try:
                if pdf_doc.page_count > 0:
                    page = pdf_doc.load_page(0)
                    matrix = pymupdf.Matrix(2, 2)  # 2x zoom for better quality
                    pix = page.get_pixmap(matrix=matrix)
                    img_data = pix.tobytes('png')
                    image = Image.open(io.BytesIO(img_data))
                    output_image = add_watermark(image)
            finally:
                pdf_doc.close()
        elif file_suffix == '.docx':
            doc = Document(io.BytesIO(file_content))
            text = '\n'.join([p.text for p in doc.paragraphs[:5]])
            img = Image.new('RGB', (800, 600), color=(255, 255, 255))
            d = ImageDraw.Draw(img)
            try:
                font = ImageFont.truetype(str(FONT_PATH), 20)
            except OSError:
                font = ImageFont.load_default()
            d.text((10, 10), f'DOCX 文件预览 (部分内容):\n\n{text}', fill=(0, 0, 0), font=font)
            output_image = add_watermark(img)
        else:
            log.info(f"不支持的文件类型 '{file_suffix}'，无法创建预览。")
            return None

        if output_image:
            output_io = io.BytesIO()
            output_image.save(output_io, 'JPEG')
            output_io.seek(0)
            output_filename = f'preview_{Path(filename).stem}.jpg'
            return output_io, output_filename

    except Exception as e:
        log.error(f"为文件 '{filename}' 创建预览失败: {e}")
        return None

    return None