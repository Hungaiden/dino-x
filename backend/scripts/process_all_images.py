#!/usr/bin/env python3
"""
CLI Batch Processor for DINO-X Detection & Cropping.

Usage:
    # 1. Preview images without calling DINO-X (dry-run):
    python scripts/process_all_images.py --dry-run

    # 2. Process a test batch of 5 images:
    python scripts/process_all_images.py --limit 5

    # 3. Process all pending/failed images with 1.5s delay:
    python scripts/process_all_images.py --all --delay 1.5

    # 4. Process with multiple tokens (rotation / failover):
    python scripts/process_all_images.py --all --tokens "token1,token2"
"""

import argparse
import logging
import os
import sys
import time
from pathlib import Path

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

from app.ai.detection.dino_client import dino_client  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.models.category import Category  # noqa: E402
from app.models.enums import ProcessingStatusEnum  # noqa: E402
from app.models.post import Post  # noqa: E402
from app.models.post_image import PostImage  # noqa: E402
from app.services.detection_service import detection_service  # noqa: E402

# Configure CLI logger
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("batch_processor")


def parse_tokens(cli_tokens: str | None) -> list[str]:
    """Resolves DINO-X API tokens from CLI, env var, or settings."""
    tokens = []
    if cli_tokens:
        tokens = [t.strip() for t in cli_tokens.split(",") if t.strip()]
    elif os.getenv("DINOX_API_TOKENS"):
        tokens = [t.strip() for t in os.getenv("DINOX_API_TOKENS", "").split(",") if t.strip()]
    elif getattr(settings, "DINOX_API_TOKENS", None):
        tokens = [t.strip() for t in settings.DINOX_API_TOKENS.split(",") if t.strip()]
    elif settings.DINOX_API_TOKEN:
        tokens = [settings.DINOX_API_TOKEN.strip()]

    return tokens


def query_images(
    db,
    limit: int | None,
    all_images: bool,
    force: bool,
    post_id: str | None = None,
    category_id: str | None = None,
) -> list[PostImage]:
    """Queries images that require DINO-X detection and cropping."""
    query = db.query(PostImage).join(Post, PostImage.post_id == Post.id)

    if not force:
        query = query.filter(
            (PostImage.processing_status == ProcessingStatusEnum.pending)
            | (PostImage.processing_status == ProcessingStatusEnum.failed)
        )

    if post_id:
        query = query.filter(PostImage.post_id == post_id)

    if category_id:
        query = query.filter(Post.category_id == category_id)

    # Oldest or newest first (oldest first so initial posts get detected)
    query = query.order_by(PostImage.created_at.asc())

    if not all_images and limit:
        query = query.limit(limit)

    return query.all()


def run_batch_process(
    limit: int | None = 5,
    all_images: bool = False,
    force: bool = False,
    delay: float = 1.0,
    tokens: list[str] | None = None,
    post_id: str | None = None,
    category_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Core batch execution logic."""
    resolved_tokens = tokens or parse_tokens(None)
    if not resolved_tokens and not dry_run:
        logger.error(
            "No DINO-X API token configured! Pass --tokens or set DINOX_API_TOKEN in .env."
        )
        sys.exit(1)

    db = SessionLocal()
    try:
        images = query_images(db, limit, all_images, force, post_id, category_id)
        total_images = len(images)

        print("\n" + "=" * 70)
        print("  DINO-X BATCH DETECTION & CROPPING RUNNER")
        print("=" * 70)
        print(f"• Images selected       : {total_images}")
        print(f"• Tokens available      : {len(resolved_tokens)}")
        print(f"• Delay between calls   : {delay}s")
        print(f"• Force reprocess       : {force}")
        print(f"• Dry run mode          : {dry_run}")
        print("=" * 70 + "\n")

        if total_images == 0:
            logger.info("No matching images to process. All caught up!")
            return {"total": 0, "success": 0, "failed": 0, "objects_created": 0}

        if dry_run:
            print("Preview of images queued:")
            for idx, img in enumerate(images, start=1):
                post = db.query(Post).filter(Post.id == img.post_id).first()
                title = str(post.title) if post and post.title else "Unknown"
                category = (
                    db.query(Category).filter(Category.id == post.category_id).first()
                    if post and post.category_id
                    else None
                )
                cat_name = (
                    str(category.name) if category and getattr(category, "name", None) else "None"
                )
                status_val = str(getattr(img.processing_status, "value", img.processing_status))
                print(
                    f"  [{idx}/{total_images}] Image ID: {img.id} | Status: {status_val:<9} | "
                    f"Cat: {cat_name:<12} | Title: {title[:40]}"
                )
            print("\nDry run completed. Use without --dry-run to execute.")
            return {"total": total_images, "success": 0, "failed": 0, "objects_created": 0}

        success_count = 0
        failed_count = 0
        zero_detected_count = 0
        total_objects_created = 0
        token_index = 0

        start_time = time.time()

        for idx, img in enumerate(images, start=1):
            post = db.query(Post).filter(Post.id == img.post_id).first()
            post_title = post.title if post else "Unknown"

            # Select token
            current_token = resolved_tokens[token_index % len(resolved_tokens)]
            dino_client.token = current_token

            masked_token = (
                f"{current_token[:6]}...{current_token[-4:]}"
                if len(current_token) > 10
                else current_token
            )
            print(
                f'[{idx}/{total_images}] Post: "{post_title[:35]}" (Img: {str(img.id)[:8]}) | Token: {masked_token}',
                end="",
                flush=True,
            )

            img_start = time.time()
            try:
                res = detection_service.process_single_image(db, img, force_reprocess=force)
                elapsed = time.time() - img_start

                status = res.get("status")
                if status == "completed":
                    objs = res.get("objects", [])
                    obj_count = len(objs)
                    total_objects_created += obj_count

                    if obj_count > 0:
                        primary_label = objs[0].get("label", "item")
                        score = objs[0].get("confidence", 0.0)
                        print(
                            f" -> \033[92mSUCCESS\033[0m: Found {obj_count} obj(s) ('{primary_label}', score={score:.2f}) ({elapsed:.1f}s)"
                        )
                        success_count += 1
                    else:
                        print(f" -> \033[93mCOMPLETED\033[0m: 0 objects detected ({elapsed:.1f}s)")
                        zero_detected_count += 1
                        success_count += 1

                elif status == "skipped":
                    print(f" -> \033[94mSKIPPED\033[0m: Already completed ({elapsed:.1f}s)")

                else:
                    err_msg = res.get("error", "Unknown error")
                    print(f" -> \033[91mFAILED\033[0m: {err_msg[:45]} ({elapsed:.1f}s)")
                    failed_count += 1

                    # Check for quota/token exhaustion error to failover
                    if any(
                        keyword in str(err_msg).lower()
                        for keyword in ["quota", "balance", "token", "unauthorized", "limit"]
                    ):
                        if len(resolved_tokens) > 1:
                            logger.warning(
                                "Token appears exhausted or rate-limited. Rotating to next token."
                            )
                            token_index += 1

            except Exception as exc:
                elapsed = time.time() - img_start
                print(f" -> \033[91mERROR\033[0m: {exc!s} ({elapsed:.1f}s)")
                failed_count += 1

            # Advance token index for round-robin load balancing
            token_index += 1

            # Polite delay between API calls
            if idx < total_images and delay > 0:
                time.sleep(delay)

        total_elapsed = time.time() - start_time
        print("\n" + "=" * 70)
        print("  BATCH EXECUTION SUMMARY")
        print("=" * 70)
        print(f"• Total images processed : {total_images}")
        print(f"• Succeeded              : {success_count} (including {zero_detected_count} empty)")
        print(f"• Failed                 : {failed_count}")
        print(f"• New objects cropped    : {total_objects_created}")
        print(f"• Total execution time   : {total_elapsed:.1f}s")
        print("=" * 70 + "\n")

        return {
            "total": total_images,
            "success": success_count,
            "failed": failed_count,
            "objects_created": total_objects_created,
        }

    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Batch process images through DINO-X detection and cropping."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum number of images to process (default: 5).",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Process ALL pending/failed images in database.",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List candidate images without calling DINO-X API.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess images even if already completed.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay in seconds between DINO-X API calls (default: 1.0s).",
    )
    parser.add_argument(
        "--tokens",
        type=str,
        default=None,
        help="Comma-separated DINO-X API tokens for key rotation.",
    )
    parser.add_argument(
        "--post-id",
        type=str,
        default=None,
        help="Filter images by specific post UUID.",
    )
    parser.add_argument(
        "--category-id",
        type=str,
        default=None,
        help="Filter images by category UUID.",
    )

    args = parser.parse_args()

    limit = None if args.all else args.limit
    run_batch_process(
        limit=limit,
        all_images=args.all,
        force=args.force,
        delay=args.delay,
        tokens=parse_tokens(args.tokens),
        post_id=args.post_id,
        category_id=args.category_id,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
