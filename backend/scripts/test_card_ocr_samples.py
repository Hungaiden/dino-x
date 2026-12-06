"""
Script kiểm thử OCR thực tế (Read-Only trên DB) đối với các ảnh thẻ/giấy tờ đang có trong PostgreSQL + Supabase Storage.
Chạy:
    cd backend
    .venv/Scripts/python.exe scripts/test_card_ocr_samples.py --limit 10
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.ocr.card_parser import is_card_candidate
from app.ai.ocr.ocr_engine import card_ocr_engine
from app.core.database import SessionLocal
from app.infrastructure.storage.s3 import storage_client
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.post import Post
from app.models.post_image import PostImage


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark Card OCR on real card crops in DB/Supabase Storage."
    )
    parser.add_argument("--limit", type=int, default=8, help="Max number of card objects to test")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        rows = (
            db.query(DetectedObject, Post, Category, PostImage)
            .join(Post, Post.id == DetectedObject.post_id)
            .outerjoin(Category, Category.id == Post.category_id)
            .outerjoin(PostImage, PostImage.id == DetectedObject.image_id)
            .filter(DetectedObject.is_primary.is_(True))
            .order_by(Post.created_at.desc())
            .all()
        )

        card_rows = [
            (obj, post, cat, img)
            for obj, post, cat, img in rows
            if is_card_candidate(
                label=obj.label,
                title=post.title,
                description=post.description,
                category_name=cat.name if cat else None,
            )
        ]

        print(
            f"Found {len(card_rows)} card candidate objects in DB. Testing first {min(args.limit, len(card_rows))}...\n"
        )
        tested = 0
        total_ms = 0.0

        for obj, post, _cat, img in card_rows[: args.limit]:
            img_url = obj.crop_image_url or (img.original_url if img else None)
            if not img_url:
                continue
            try:
                raw_bytes = storage_client.get_file_bytes(img_url)
            except Exception as err:
                print(f"[SKIP] Post '{post.title}' ({obj.id}): cannot download image ({err})")
                continue

            t0 = time.perf_counter()
            parsed = card_ocr_engine.extract_card(
                raw_bytes,
                post_title=post.title,
                post_description=post.description,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            tested += 1
            total_ms += elapsed_ms

            print(
                f"=== #{tested} | {elapsed_ms:.0f} ms | Post ({post.post_type.value}): {post.title} ==="
            )
            print(f"  Label DINO-X   : {obj.label} (conf={obj.confidence:.2f})")
            print(f"  Card Type      : {parsed.card_type}")
            print(f"  Holder Name    : {parsed.holder_name}  (norm: {parsed.holder_name_norm})")
            print(
                f"  Card Number    : {parsed.card_number_masked}  (last4: {parsed.card_number_last4})"
            )
            print(f"  Issuer Org     : {parsed.issuer_org}")
            print(f"  Birth/Expiry   : {parsed.birth_or_expiry}")
            print(f"  OCR Confidence : {parsed.ocr_confidence:.3f}")
            print(f"  Auto Desc      : {parsed.auto_description}")
            print(f"  Raw (sanitized): {parsed.raw_ocr_text.replace(chr(10), ' | ')[:180]}")
            print()

        if tested:
            print(
                f"Done! Tested {tested} card crops. Avg latency: {total_ms / tested:.0f} ms/card."
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()
