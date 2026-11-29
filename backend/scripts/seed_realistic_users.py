#!/usr/bin/env python3
"""
Idempotent CLI tool to seed realistic Vietnamese users, backfill `posts.user_id`,
and populate sample moderation reports (`post_reports`) for the Lost & Found system.

Usage:
    # Dry-run (default - read-only inspection & integrity report):
    .venv/bin/python scripts/seed_realistic_users.py --dry-run

    # Apply changes in a single atomic transaction:
    .venv/bin/python scripts/seed_realistic_users.py --apply

    # Optional flags:
    #   --seed 20261129      Deterministic RNG seed
    #   --no-reports         Skip creating sample post_reports
"""

from __future__ import annotations

import argparse
import os
import random
import re
import sys
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

# Ensure backend root is on sys.path and .env resolves cleanly regardless of CWD
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.security import hash_password  # noqa: E402
from app.models.card_ocr_result import CardOCRResult  # noqa: E402
from app.models.ground_truth import GroundTruth  # noqa: E402
from app.models.match_result import MatchResult  # noqa: E402
from app.models.post import Post  # noqa: E402
from app.models.post_report import PostReport  # noqa: E402
from app.models.user import User  # noqa: E402

DEFAULT_DEMO_PASSWORD = "TimLai@2026"
DEFAULT_RNG_SEED = 20261129

VIETNAM_MOBILE_PREFIXES = (
    "090",
    "091",
    "093",
    "094",
    "096",
    "097",
    "098",
    "032",
    "033",
    "034",
    "035",
    "036",
    "037",
    "038",
    "039",
    "070",
    "079",
    "081",
    "082",
    "083",
    "084",
    "085",
    "086",
    "088",
    "089",
)

EMAIL_DOMAINS_WEIGHTED: tuple[tuple[str, float], ...] = (
    ("gmail.com", 0.72),
    ("hust.edu.vn", 0.06),
    ("vnu.edu.vn", 0.05),
    ("fpt.edu.vn", 0.05),
    ("outlook.com", 0.07),
    ("icloud.com", 0.05),
)

DEMO_ADMIN_SPEC = {
    "email": "dieuphoi@timlai.vn",
    "full_name": "Trần Hoàng Nam",
    "phone": "0908451209",
    "role": "admin",
    "is_active": True,
    "persona_group": "admin_demo",
}

DEMO_LOST_SPEC = {
    "email": "minhanh.demo@timlai.vn",
    "full_name": "Lê Minh Anh",
    "phone": "0917382645",
    "role": "user",
    "is_active": True,
    "persona_group": "demo_lost",
}

DEMO_FOUND_SPEC = {
    "email": "quocbao.demo@timlai.vn",
    "full_name": "Phạm Quốc Bảo",
    "phone": "0984629153",
    "role": "user",
    "is_active": True,
    "persona_group": "demo_found",
}

REGIONAL_HUB_SPECS: tuple[dict[str, Any], ...] = (
    {
        "email": "hung.baove.ptit@gmail.com",
        "full_name": "Nguyễn Văn Hùng (Bảo vệ PTIT)",
        "phone": "0983124679",
        "keywords": ("ptit", "buu chinh", "hoc vien", "toa a2", "phong hoc 602"),
        "max_posts": 14,
    },
    {
        "email": "thutrang.clb@stu.ptit.edu.vn",
        "full_name": "Lê Thị Thu Trang",
        "phone": "0367482915",
        "keywords": ("ptit", "buu chinh", "hoc vien", "nha de xe", "toa a2"),
        "max_posts": 12,
    },
    {
        "email": "ducthang.baove.bk@gmail.com",
        "full_name": "Phạm Đức Thắng (Bảo vệ ĐH Bách Khoa)",
        "phone": "0909537184",
        "keywords": ("bach khoa", "ly thuong kiet", "quan 10", "q.10", "q10", "toa nha b1"),
        "max_posts": 14,
    },
    {
        "email": "ngoclan.thuvien.bk@gmail.com",
        "full_name": "Trịnh Ngọc Lan (Thư viện Bách Khoa)",
        "phone": "0918462735",
        "keywords": ("bach khoa", "thu vien", "giang duong", "quan 10", "q.10"),
        "max_posts": 10,
    },
    {
        "email": "hoangminh.langdh@gmail.com",
        "full_name": "Võ Hoàng Minh",
        "phone": "0358291746",
        "keywords": (
            "thu duc",
            "cong nghe thong tin",
            "uit",
            "khu cong nghe cao",
            "quan 9",
            "mien dong",
        ),
        "max_posts": 12,
    },
    {
        "email": "thanhtam.letan.q7@gmail.com",
        "full_name": "Huỳnh Thanh Tâm",
        "phone": "0937615284",
        "keywords": (
            "quan 7",
            "q.7",
            "q7",
            "crescent",
            "ton duc thang",
            "phu my hung",
            "ton dat tien",
        ),
        "max_posts": 10,
    },
    {
        "email": "quanghai.hanoi94@gmail.com",
        "full_name": "Đỗ Quang Hải",
        "phone": "0975839126",
        "keywords": (
            "ha noi",
            "keangnam",
            "dong da",
            "thong nhat",
            "ta quang buu",
            "cau giay",
            "thanh xuan",
            "nam tu liem",
            "hoan kiem",
            "lang",
        ),
        "max_posts": 12,
    },
    {
        "email": "minhnhut.ctu@gmail.com",
        "full_name": "Bùi Minh Nhựt",
        "phone": "0839471625",
        "keywords": ("can tho", "ninh kieu", "mien tay", "dh can tho"),
        "max_posts": 8,
    },
)

LOCKED_USER_SPECS: tuple[dict[str, str], ...] = (
    {
        "email": "quangcao.simso88@gmail.com",
        "full_name": "Ngô Thanh Tùng",
        "phone": "0798142536",
    },
    {
        "email": "hoanganh.clone09@gmail.com",
        "full_name": "Đinh Hoàng Anh",
        "phone": "0846293718",
    },
    {
        "email": "tuankiet.sp2026@outlook.com",
        "full_name": "Lý Tuấn Kiệt",
        "phone": "0394817265",
    },
)

REGULAR_VIETNAMESE_NAMES: tuple[str, ...] = (
    "Nguyễn Thị Khánh Linh",
    "Trần Gia Huy",
    "Lê Hoàng Phúc",
    "Phạm Ngọc Diệp",
    "Hoàng Anh Tuấn",
    "Vũ Thị Thanh Huyền",
    "Đặng Quốc Khánh",
    "Bùi Phương Thảo",
    "Đỗ Minh Khôi",
    "Hồ Bảo Trâm",
    "Ngô Nhật Minh",
    "Dương Thùy Dương",
    "Lý Đức Mạnh",
    "Nguyễn Hải Đăng",
    "Trần Thị Hồng Nhung",
    "Lê Quang Vinh",
    "Phạm Tấn Phát",
    "Huỳnh Mỹ Duyên",
    "Võ Thành Đạt",
    "Phan Thị Kim Ngân",
    "Trương Minh Trí",
    "Nguyễn Ngọc Bảo Hân",
    "Trần Hữu Nghĩa",
    "Lê Thị Bích Ngọc",
    "Phạm Nhật Hào",
    "Đoàn Thảo Nguyên",
    "Vũ Công Thành",
    "Nguyễn Lâm Gia Bảo",
    "Bùi Thị Mai Phương",
    "Đặng Hoàng Long",
    "Hoàng Yến Nhi",
    "Tạ Quang Dũng",
    "Nguyễn Thị Ánh Tuyết",
    "Trần Chí Công",
    "Lê Đình Khoa",
    "Phạm Thị Quỳnh Anh",
    "Ngô Văn Kiên",
    "Hồ Tấn Tài",
    "Võ Thị Hồng Hạnh",
    "Đỗ Mạnh Cường",
    "Phan Anh Thư",
    "Trịnh Xuân Bách",
    "Nguyễn Trọng Hiếu",
    "Trần Phương Uyên",
    "Lê Bảo Long",
    "Phạm Minh Thư",
    "Huỳnh Quốc Việt",
    "Đặng Thị Kiều Oanh",
    "Vũ Nhật Nam",
    "Bùi Gia Kiệt",
    "Nguyễn Thị Thanh Trúc",
    "Hoàng Gia Thịnh",
    "Lâm Ngọc Quỳnh",
)


@dataclass(frozen=True)
class ExistingUserRecord:
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool
    created_at: datetime | None


@dataclass(frozen=True)
class PostRecord:
    id: uuid.UUID
    post_type: str
    status: str
    user_id: uuid.UUID | None
    title: str
    location_name: str | None
    created_at: datetime | None


@dataclass(frozen=True)
class CardOCRRecord:
    post_id: uuid.UUID
    card_type: str
    holder_name: str | None
    issuer_org: str | None


@dataclass
class PlannedUser:
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    role: str
    is_active: bool
    created_at: datetime
    persona_group: str
    is_existing: bool = False


@dataclass
class PlannedReport:
    id: uuid.UUID
    post_id: uuid.UUID
    reporter_id: uuid.UUID
    reason: str
    details: str
    status: str
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime


@dataclass
class SeedPlan:
    new_users: list[PlannedUser]
    all_users_by_id: dict[uuid.UUID, PlannedUser]
    post_assignments: dict[uuid.UUID, uuid.UUID]
    new_reports: list[PlannedReport]
    demo_credentials: list[dict[str, str]]
    stats: dict[str, Any] = field(default_factory=dict)


def normalize_vn_name(raw_name: str) -> str:
    """Normalize a Vietnamese full name to clean Title Case."""
    cleaned = re.sub(r"\s+", " ", (raw_name or "").strip())
    if not cleaned:
        return ""
    return " ".join(part[:1].upper() + part[1:].lower() for part in cleaned.split(" "))


def slugify_vn(text: str) -> str:
    """Strip Vietnamese diacritics (including đ/Đ) into lowercase ASCII space-separated words."""
    replaced = (text or "").replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", replaced)
    ascii_only = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", ascii_only).lower()
    return re.sub(r"\s+", " ", cleaned).strip()


def _pick_domain(rng: random.Random, issuer_org: str | None = None) -> str:
    if issuer_org:
        org_slug = slugify_vn(issuer_org)
        if "buu chinh" in org_slug or "ptit" in org_slug:
            return "stu.ptit.edu.vn"
        if "bach khoa" in org_slug:
            return "hcmut.edu.vn"
        if "ngoai thuong" in org_slug:
            return "ftu.edu.vn"
        if "su pham" in org_slug:
            return "hcmue.edu.vn"

    roll = rng.random()
    cumulative = 0.0
    for domain, weight in EMAIL_DOMAINS_WEIGHTED:
        cumulative += weight
        if roll <= cumulative:
            return domain
    return "gmail.com"


def build_realistic_email(
    full_name: str,
    *,
    used_emails: set[str],
    rng: random.Random,
    issuer_org: str | None = None,
) -> str:
    """Generate a realistic unique Vietnamese email derived from the user's full name."""
    words = slugify_vn(full_name).split()
    domain = _pick_domain(rng, issuer_org=issuer_org)

    if len(words) >= 3:
        ho, ten_dem, ten = words[0], words[-2], words[-1]
        if domain.endswith(".edu.vn"):
            base = f"{ten_dem}{ten}.{ho}"
        else:
            base = rng.choice(
                [
                    f"{ten_dem}{ten}.{ho}",
                    f"{ten}.{ho}{ten_dem[0]}",
                    f"{ho}.{ten_dem}{ten}",
                ]
            )
    elif len(words) == 2:
        ho, ten = words[0], words[1]
        base = (
            f"{ten}.{ho}"
            if domain.endswith(".edu.vn")
            else rng.choice([f"{ten}.{ho}", f"{ho}.{ten}"])
        )
    else:
        base = words[0] if words else "nguoidung"

    if domain.endswith(".edu.vn"):
        candidate = f"{base}@{domain}"
        if candidate not in used_emails:
            used_emails.add(candidate)
            return candidate

    birth_years = ("95", "96", "97", "98", "99", "00", "01", "02", "03", "04", "05", "2002", "2003")
    for suffix in ("", rng.choice(birth_years), str(rng.randint(10, 99))):
        candidate = f"{base}{suffix}@{domain}"
        if candidate not in used_emails:
            used_emails.add(candidate)
            return candidate

    counter = 1
    while True:
        candidate = f"{base}{counter}@{domain}"
        if candidate not in used_emails:
            used_emails.add(candidate)
            return candidate
        counter += 1


def build_realistic_phone(rng: random.Random, used_phones: set[str]) -> str:
    """Generate a unique realistic 10-digit Vietnamese mobile number."""
    for _ in range(100):
        prefix = rng.choice(VIETNAM_MOBILE_PREFIXES)
        suffix = f"{rng.randint(1000000, 9999999)}"
        if len(set(suffix)) <= 2:
            continue
        phone = f"{prefix}{suffix}"
        if phone not in used_phones:
            used_phones.add(phone)
            return phone
    fallback = f"090{rng.randint(1000000, 9999999)}"
    used_phones.add(fallback)
    return fallback


def _deterministic_uuid(rng: random.Random) -> uuid.UUID:
    return uuid.UUID(int=rng.getrandbits(128), version=4)


def _normalize_dt(dt: datetime | None, fallback: datetime) -> datetime:
    if dt is None:
        return fallback
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _build_conflict_graph(
    pairs: list[tuple[uuid.UUID, uuid.UUID]],
) -> dict[uuid.UUID, set[uuid.UUID]]:
    graph: dict[uuid.UUID, set[uuid.UUID]] = {}
    for a, b in pairs:
        if a == b:
            continue
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    return graph


def _forbidden_users_for_post(
    post_id: uuid.UUID,
    *,
    conflict_graph: dict[uuid.UUID, set[uuid.UUID]],
    assigned_user: dict[uuid.UUID, uuid.UUID],
    extra_forbidden: dict[uuid.UUID, set[uuid.UUID]],
) -> set[uuid.UUID]:
    forbidden = set(extra_forbidden.get(post_id, set()))
    for neighbor_post_id in conflict_graph.get(post_id, set()):
        neighbor_uid = assigned_user.get(neighbor_post_id)
        if neighbor_uid is not None:
            forbidden.add(neighbor_uid)
    return forbidden


def _match_hub_index(location_name: str | None) -> list[int]:
    if not location_name:
        return []
    loc_slug = slugify_vn(location_name)
    matched: list[int] = []
    for idx, spec in enumerate(REGIONAL_HUB_SPECS):
        if any(kw in loc_slug for kw in spec["keywords"]):
            matched.append(idx)
    return matched


def build_seed_plan(
    *,
    existing_users: list[ExistingUserRecord],
    posts: list[PostRecord],
    ground_truth_pairs: list[tuple[uuid.UUID, uuid.UUID]],
    match_pairs: list[tuple[uuid.UUID, uuid.UUID]],
    card_ocr_records: list[CardOCRRecord],
    existing_report_count: int = 0,
    include_reports: bool = True,
    rng_seed: int = DEFAULT_RNG_SEED,
    demo_password: str = DEFAULT_DEMO_PASSWORD,
) -> SeedPlan:
    """Build a deterministic, conflict-free, idempotent user/post/report seeding plan."""
    rng = random.Random(rng_seed)
    now = datetime.now(timezone.utc)

    post_by_id = {p.id: p for p in posts}
    unassigned_posts = [p for p in posts if p.user_id is None]

    # Pre-seed tracking of existing users (never overwritten)
    existing_by_email: dict[str, PlannedUser] = {}
    all_users_by_id: dict[uuid.UUID, PlannedUser] = {}
    used_emails: set[str] = set()
    used_phones: set[str] = set()

    for eu in existing_users:
        email_norm = eu.email.strip().lower()
        pu = PlannedUser(
            id=eu.id,
            email=email_norm,
            full_name=eu.full_name or email_norm,
            phone=None,
            role=eu.role or "user",
            is_active=bool(eu.is_active),
            created_at=_normalize_dt(eu.created_at, now),
            persona_group="existing",
            is_existing=True,
        )
        existing_by_email[email_norm] = pu
        all_users_by_id[pu.id] = pu
        used_emails.add(email_norm)

    # Determine timeline bounds from existing posts
    post_times = [_normalize_dt(p.created_at, now) for p in posts if p.created_at is not None]
    min_post_time = min(post_times) if post_times else now - timedelta(days=45)
    max_post_time = max(post_times) if post_times else now

    new_users: list[PlannedUser] = []

    def _get_or_create_fixed_user(spec: dict[str, Any]) -> PlannedUser:
        email_norm = spec["email"].strip().lower()
        if email_norm in existing_by_email:
            return existing_by_email[email_norm]
        used_emails.add(email_norm)
        phone = spec.get("phone")
        if phone:
            used_phones.add(phone)
        pu = PlannedUser(
            id=_deterministic_uuid(rng),
            email=email_norm,
            full_name=spec["full_name"],
            phone=phone,
            role=spec.get("role", "user"),
            is_active=bool(spec.get("is_active", True)),
            created_at=min_post_time - timedelta(days=rng.randint(3, 14)),
            persona_group=spec["persona_group"],
            is_existing=False,
        )
        new_users.append(pu)
        existing_by_email[email_norm] = pu
        all_users_by_id[pu.id] = pu
        return pu

    # If there are no unassigned posts AND demo users already exist, short-circuit idempotently
    demo_emails = {
        DEMO_ADMIN_SPEC["email"].lower(),
        DEMO_LOST_SPEC["email"].lower(),
        DEMO_FOUND_SPEC["email"].lower(),
    }
    if not unassigned_posts and demo_emails.issubset(existing_by_email.keys()):
        return SeedPlan(
            new_users=[],
            all_users_by_id=all_users_by_id,
            post_assignments={},
            new_reports=[],
            demo_credentials=[],
            stats={
                "existing_users": len(existing_users),
                "new_users": 0,
                "posts_backfilled": 0,
                "self_match_conflicts": 0,
                "ocr_lost_matched": 0,
                "hub_assigned": 0,
                "new_reports": 0,
            },
        )

    # 1. Fixed Admin + Demo 2-way confirmation accounts
    admin_demo_user = _get_or_create_fixed_user(DEMO_ADMIN_SPEC)
    demo_lost_user = _get_or_create_fixed_user(DEMO_LOST_SPEC)
    demo_found_user = _get_or_create_fixed_user(DEMO_FOUND_SPEC)

    # 2. Regional Found Hubs
    hub_users: list[PlannedUser] = []
    for h_spec in REGIONAL_HUB_SPECS:
        hub_users.append(
            _get_or_create_fixed_user(
                {
                    "email": h_spec["email"],
                    "full_name": h_spec["full_name"],
                    "phone": h_spec["phone"],
                    "role": "user",
                    "is_active": True,
                    "persona_group": "regional_hub",
                }
            )
        )

    # 3. OCR Card Holder users (for unassigned `lost` posts with holder_name)
    ocr_by_post: dict[uuid.UUID, CardOCRRecord] = {}
    for rec in card_ocr_records:
        if rec.holder_name and rec.holder_name.strip():
            # Prefer record with issuer_org if multiple exist for same post
            prev = ocr_by_post.get(rec.post_id)
            if prev is None or (rec.issuer_org and not prev.issuer_org):
                ocr_by_post[rec.post_id] = rec

    ocr_holder_users_by_norm_name: dict[str, PlannedUser] = {}
    existing_by_norm_name = {
        normalize_vn_name(u.full_name): u for u in all_users_by_id.values() if u.full_name
    }

    for rec in sorted(ocr_by_post.values(), key=lambda r: str(r.post_id)):
        post = post_by_id.get(rec.post_id)
        if post is None or post.post_type != "lost" or post.user_id is not None:
            continue
        norm_name = normalize_vn_name(rec.holder_name or "")
        if not norm_name:
            continue
        if norm_name in ocr_holder_users_by_norm_name:
            continue
        if norm_name in existing_by_norm_name:
            ocr_holder_users_by_norm_name[norm_name] = existing_by_norm_name[norm_name]
            continue

        email = build_realistic_email(
            norm_name,
            used_emails=used_emails,
            rng=rng,
            issuer_org=rec.issuer_org,
        )
        phone = build_realistic_phone(rng, used_phones)
        pu = PlannedUser(
            id=_deterministic_uuid(rng),
            email=email,
            full_name=norm_name,
            phone=phone,
            role="user",
            is_active=True,
            created_at=min_post_time - timedelta(days=rng.randint(2, 12)),
            persona_group="ocr_holder",
            is_existing=False,
        )
        new_users.append(pu)
        existing_by_email[email] = pu
        all_users_by_id[pu.id] = pu
        existing_by_norm_name[norm_name] = pu
        ocr_holder_users_by_norm_name[norm_name] = pu

    # 4. Regular Vietnamese users (~53) + Locked users (3)
    regular_users: list[PlannedUser] = []
    for idx, full_name in enumerate(REGULAR_VIETNAMESE_NAMES):
        norm_name = normalize_vn_name(full_name)
        if norm_name in existing_by_norm_name:
            existing_u = existing_by_norm_name[norm_name]
            if existing_u.is_active and existing_u.role == "user":
                regular_users.append(existing_u)
            continue
        email = build_realistic_email(norm_name, used_emails=used_emails, rng=rng)
        # ~10% of regular users have no phone saved yet (realistic nullable phone field)
        phone = None if (idx % 10 == 3) else build_realistic_phone(rng, used_phones)
        pu = PlannedUser(
            id=_deterministic_uuid(rng),
            email=email,
            full_name=norm_name,
            phone=phone,
            role="user",
            is_active=True,
            created_at=min_post_time - timedelta(days=rng.randint(1, 14)),
            persona_group="regular",
            is_existing=False,
        )
        new_users.append(pu)
        existing_by_email[email] = pu
        all_users_by_id[pu.id] = pu
        existing_by_norm_name[norm_name] = pu
        regular_users.append(pu)

    for l_spec in LOCKED_USER_SPECS:
        _get_or_create_fixed_user(
            {
                "email": l_spec["email"],
                "full_name": l_spec["full_name"],
                "phone": l_spec["phone"],
                "role": "user",
                "is_active": False,
                "persona_group": "locked",
            }
        )

    # Build full conflict graph from ground_truths + match_results
    all_conflict_pairs = list(ground_truth_pairs) + list(match_pairs)
    conflict_graph = _build_conflict_graph(all_conflict_pairs)

    # Track current owner for every post (pre-populated with existing assigned posts)
    assigned_user: dict[uuid.UUID, uuid.UUID] = {
        p.id: p.user_id for p in posts if p.user_id is not None
    }
    post_assignments: dict[uuid.UUID, uuid.UUID] = {}
    user_post_counts: dict[uuid.UUID, int] = {}
    for uid in assigned_user.values():
        user_post_counts[uid] = user_post_counts.get(uid, 0) + 1

    # Extra semantic constraint: a `found` post with OCR holder_name MUST NOT be owned by that card holder
    extra_forbidden: dict[uuid.UUID, set[uuid.UUID]] = {}
    for post_id, rec in ocr_by_post.items():
        post = post_by_id.get(post_id)
        if post is not None and post.post_type == "found":
            norm_name = normalize_vn_name(rec.holder_name or "")
            holder_user = ocr_holder_users_by_norm_name.get(norm_name)
            if holder_user is not None:
                extra_forbidden.setdefault(post_id, set()).add(holder_user.id)

    def _assign(post_id: uuid.UUID, user_id: uuid.UUID) -> None:
        assigned_user[post_id] = user_id
        post_assignments[post_id] = user_id
        user_post_counts[user_id] = user_post_counts.get(user_id, 0) + 1

    # Phase 1: Assign 5 clean non-OCR ground truth pairs to demo_lost & demo_found
    demo_pairs_assigned = 0
    for lp_id, fp_id in ground_truth_pairs:
        if demo_pairs_assigned >= 5:
            break
        lp = post_by_id.get(lp_id)
        fp = post_by_id.get(fp_id)
        if lp is None or fp is None:
            continue
        if lp.id in assigned_user or fp.id in assigned_user:
            continue
        if lp.id in ocr_by_post or fp.id in ocr_by_post:
            continue
        lp_forb = _forbidden_users_for_post(
            lp.id,
            conflict_graph=conflict_graph,
            assigned_user=assigned_user,
            extra_forbidden=extra_forbidden,
        )
        fp_forb = _forbidden_users_for_post(
            fp.id,
            conflict_graph=conflict_graph,
            assigned_user=assigned_user,
            extra_forbidden=extra_forbidden,
        )
        if demo_lost_user.id in lp_forb or demo_found_user.id in fp_forb:
            continue
        _assign(lp.id, demo_lost_user.id)
        _assign(fp.id, demo_found_user.id)
        demo_pairs_assigned += 1

    # Phase 2: Assign unassigned `lost` OCR posts to their matching card holder user
    ocr_lost_matched = 0
    for post in unassigned_posts:
        if post.id in assigned_user or post.post_type != "lost":
            continue
        rec = ocr_by_post.get(post.id)
        if rec is None:
            continue
        norm_name = normalize_vn_name(rec.holder_name or "")
        holder_user = ocr_holder_users_by_norm_name.get(norm_name)
        if holder_user is None:
            continue
        forb = _forbidden_users_for_post(
            post.id,
            conflict_graph=conflict_graph,
            assigned_user=assigned_user,
            extra_forbidden=extra_forbidden,
        )
        if holder_user.id not in forb:
            _assign(post.id, holder_user.id)
            ocr_lost_matched += 1

    # Phase 3: Assign regional `found` posts to matching regional hub users
    hub_assigned = 0
    for post in unassigned_posts:
        if post.id in assigned_user or post.post_type != "found":
            continue
        hub_indices = _match_hub_index(post.location_name)
        if not hub_indices:
            continue
        forb = _forbidden_users_for_post(
            post.id,
            conflict_graph=conflict_graph,
            assigned_user=assigned_user,
            extra_forbidden=extra_forbidden,
        )
        eligible_hubs = [
            hub_users[i]
            for i in hub_indices
            if hub_users[i].id not in forb
            and user_post_counts.get(hub_users[i].id, 0) < REGIONAL_HUB_SPECS[i]["max_posts"]
        ]
        if eligible_hubs:
            chosen_hub = min(eligible_hubs, key=lambda u: user_post_counts.get(u.id, 0))
            _assign(post.id, chosen_hub.id)
            hub_assigned += 1

    # Phase 4: Long-tail assignment for all remaining unassigned posts
    # Reserve last 6 regular users as 0-post lurkers/new signups (when pool is large enough)
    zero_post_reserve = 6 if len(regular_users) >= 20 else 0
    active_regular_pool = (
        regular_users[:-zero_post_reserve] if zero_post_reserve > 0 else list(regular_users)
    )
    # Assign soft capacity targets to mimic natural long-tail distribution (1-4 posts/user)
    soft_capacities: dict[uuid.UUID, int] = {}
    for idx, reg_u in enumerate(active_regular_pool):
        if idx < 10:
            soft_capacities[reg_u.id] = 4
        elif idx < 25:
            soft_capacities[reg_u.id] = 3
        else:
            soft_capacities[reg_u.id] = 2

    # Sort remaining posts by conflict degree descending (graph-coloring heuristic)
    remaining_posts = [p for p in unassigned_posts if p.id not in assigned_user]
    remaining_posts.sort(key=lambda p: len(conflict_graph.get(p.id, set())), reverse=True)

    reserved_zero_users = regular_users[-zero_post_reserve:] if zero_post_reserve > 0 else []
    primary_fallback_pool = list(active_regular_pool) + list(hub_users)
    for post in remaining_posts:
        forb = _forbidden_users_for_post(
            post.id,
            conflict_graph=conflict_graph,
            assigned_user=assigned_user,
            extra_forbidden=extra_forbidden,
        )
        # Prefer active regular users still under their soft capacity
        under_cap = [
            u
            for u in active_regular_pool
            if u.id not in forb and user_post_counts.get(u.id, 0) < soft_capacities.get(u.id, 2)
        ]
        if under_cap:
            # Pick among least-loaded candidates with slight deterministic randomness
            min_load = min(user_post_counts.get(u.id, 0) for u in under_cap)
            top_choices = [u for u in under_cap if user_post_counts.get(u.id, 0) <= min_load + 1]
            chosen = rng.choice(top_choices)
            _assign(post.id, chosen.id)
            continue

        # Fallback: expand load on active regulars/hubs before touching reserved 0-post accounts
        any_valid = [u for u in primary_fallback_pool if u.id not in forb]
        if not any_valid:
            any_valid = [u for u in reserved_zero_users if u.id not in forb]
        if not any_valid:
            raise RuntimeError(f"Unable to find conflict-free user for post {post.id}")
        chosen = min(any_valid, key=lambda u: user_post_counts.get(u.id, 0))
        _assign(post.id, chosen.id)

    # Phase 5: Align `created_at` of all new users strictly before their earliest post
    earliest_post_by_user: dict[uuid.UUID, datetime] = {}
    for p in posts:
        uid = assigned_user.get(p.id)
        if uid is None or p.created_at is None:
            continue
        p_dt = _normalize_dt(p.created_at, now)
        prev_dt = earliest_post_by_user.get(uid)
        if prev_dt is None or p_dt < prev_dt:
            earliest_post_by_user[uid] = p_dt

    span_seconds = max(3600, int((max_post_time - min_post_time).total_seconds()))
    for nu in new_users:
        earliest = earliest_post_by_user.get(nu.id)
        if earliest is not None:
            delta_hours = rng.randint(6, 14 * 24)
            nu.created_at = earliest - timedelta(hours=delta_hours)
        else:
            offset_sec = rng.randint(0, span_seconds)
            nu.created_at = min_post_time + timedelta(seconds=offset_sec)

    # Phase 6: Seed sample `post_reports` only when table is currently empty
    new_reports: list[PlannedReport] = []
    if include_reports and existing_report_count == 0 and posts:
        admin_ids = [u.id for u in all_users_by_id.values() if u.role == "admin" and u.is_active]
        reviewer_admin_id = admin_ids[0] if admin_ids else admin_demo_user.id

        report_templates: list[tuple[str, str, str, bool]] = [
            (
                "pii_exposure",
                "Ảnh chụp thẻ vẫn thấy rõ một phần thông tin cá nhân, nhờ quản trị viên kiểm tra che mờ thêm.",
                "pending",
                True,
            ),
            (
                "pii_exposure",
                "Bài đăng chụp cận mặt trước giấy tờ tùy thân, đề nghị xác minh đã che số định danh.",
                "pending",
                True,
            ),
            (
                "false_info",
                "Địa điểm ghi nhận trên tiêu đề và vị trí ghim bản đồ hơi lệch nhau, cần người đăng kiểm tra lại.",
                "pending",
                False,
            ),
            (
                "spam",
                "Nghi ngờ đăng lặp lại nội dung tương tự bài đã đăng trước đó vài giờ.",
                "pending",
                False,
            ),
            (
                "other",
                "Ảnh hơi mờ khó nhận diện chi tiết đồ vật, đề nghị nhắc người đăng bổ sung ảnh rõ hơn.",
                "pending",
                False,
            ),
            (
                "pii_exposure",
                "Báo cáo kiểm tra che thông tin trên thẻ sinh viên.",
                "dismissed",
                True,
            ),
            (
                "inappropriate",
                "Kiểm tra nội dung mô tả bài đăng có đúng chuẩn cộng đồng hay không.",
                "dismissed",
                False,
            ),
            (
                "false_info",
                "Người dùng phản ánh nhầm lẫn thời gian nhặt đồ, đã đối chiếu bình thường.",
                "dismissed",
                False,
            ),
        ]

        active_posts_list = [p for p in posts if p.status == "active"]
        ocr_posts_list = [p for p in active_posts_list if p.id in ocr_by_post]
        non_ocr_posts_list = [p for p in active_posts_list if p.id not in ocr_by_post]
        used_report_posts: set[uuid.UUID] = set()
        active_reporter_pool = [
            u for u in all_users_by_id.values() if u.is_active and u.role == "user"
        ]

        for reason, details, status, prefer_ocr in report_templates:
            pool = ocr_posts_list if (prefer_ocr and ocr_posts_list) else non_ocr_posts_list
            candidates = [p for p in pool if p.id not in used_report_posts]
            if not candidates:
                candidates = [p for p in active_posts_list if p.id not in used_report_posts]
            if not candidates:
                break
            target_post = candidates[0]
            used_report_posts.add(target_post.id)

            owner_id = assigned_user.get(target_post.id)
            eligible_reporters = [u for u in active_reporter_pool if u.id != owner_id]
            if not eligible_reporters:
                continue
            reporter = rng.choice(eligible_reporters)

            p_created = _normalize_dt(target_post.created_at, min_post_time)
            rep_created = min(
                now - timedelta(minutes=30), p_created + timedelta(hours=rng.randint(2, 48))
            )
            if rep_created < p_created:
                rep_created = p_created + timedelta(minutes=5)

            reviewed_by: uuid.UUID | None = None
            reviewed_at: datetime | None = None
            if status == "dismissed":
                reviewed_by = reviewer_admin_id
                reviewed_at = min(now, rep_created + timedelta(hours=rng.randint(1, 18)))
                if reviewed_at < rep_created:
                    reviewed_at = rep_created + timedelta(minutes=10)

            new_reports.append(
                PlannedReport(
                    id=_deterministic_uuid(rng),
                    post_id=target_post.id,
                    reporter_id=reporter.id,
                    reason=reason,
                    details=details,
                    status=status,
                    reviewed_by=reviewed_by,
                    reviewed_at=reviewed_at,
                    created_at=rep_created,
                )
            )

    # Final conflict audit
    conflicts = 0
    for lp_id, fp_id in all_conflict_pairs:
        l_uid = assigned_user.get(lp_id)
        f_uid = assigned_user.get(fp_id)
        if l_uid is not None and f_uid is not None and l_uid == f_uid:
            conflicts += 1

    users_with_zero_posts = sum(
        1 for u in new_users if u.is_active and user_post_counts.get(u.id, 0) == 0
    )
    demo_credentials = [
        {
            "label": "Admin điều phối",
            "email": admin_demo_user.email,
            "full_name": admin_demo_user.full_name,
            "password": demo_password,
            "role": "admin",
        },
        {
            "label": "Demo Người mất (có sẵn cặp GT)",
            "email": demo_lost_user.email,
            "full_name": demo_lost_user.full_name,
            "password": demo_password,
            "role": "user",
        },
        {
            "label": "Demo Người nhặt (có sẵn cặp GT)",
            "email": demo_found_user.email,
            "full_name": demo_found_user.full_name,
            "password": demo_password,
            "role": "user",
        },
    ]

    stats = {
        "existing_users": len(existing_users),
        "new_users": len(new_users),
        "posts_backfilled": len(post_assignments),
        "demo_gt_pairs_assigned": demo_pairs_assigned,
        "ocr_lost_matched": ocr_lost_matched,
        "hub_assigned": hub_assigned,
        "users_with_zero_posts": users_with_zero_posts,
        "locked_users": sum(1 for u in new_users if not u.is_active),
        "users_without_phone": sum(1 for u in new_users if u.phone is None),
        "self_match_conflicts": conflicts,
        "new_reports": len(new_reports),
    }

    return SeedPlan(
        new_users=new_users,
        all_users_by_id=all_users_by_id,
        post_assignments=post_assignments,
        new_reports=new_reports,
        demo_credentials=demo_credentials,
        stats=stats,
    )


def validate_seed_plan(
    plan: SeedPlan,
    posts: list[PostRecord],
    conflict_pairs: list[tuple[uuid.UUID, uuid.UUID]],
) -> list[str]:
    """Verify all data integrity invariants before writing to PostgreSQL."""
    violations: list[str] = []
    post_by_id = {p.id: p for p in posts}

    final_owner: dict[uuid.UUID, uuid.UUID] = {}
    for p in posts:
        if p.user_id is not None:
            if p.id in plan.post_assignments:
                violations.append(f"Pre-assigned post {p.id} would be overwritten.")
            final_owner[p.id] = p.user_id
        else:
            uid = plan.post_assignments.get(p.id)
            if uid is None:
                violations.append(f"Unassigned post {p.id} still has no owner.")
            elif uid not in plan.all_users_by_id:
                violations.append(f"Post {p.id} assigned to unknown user {uid}.")
            else:
                final_owner[p.id] = uid

    # Check zero self-match across all conflict pairs
    for lp_id, fp_id in conflict_pairs:
        l_uid = final_owner.get(lp_id)
        f_uid = final_owner.get(fp_id)
        if l_uid is not None and f_uid is not None and l_uid == f_uid:
            violations.append(f"Self-match detected for pair ({lp_id}, {fp_id}) -> user {l_uid}.")

    # Check chronological order for newly created users
    new_user_ids = {u.id for u in plan.new_users}
    for p in posts:
        uid = final_owner.get(p.id)
        if uid in new_user_ids and p.created_at is not None:
            u = plan.all_users_by_id[uid]
            p_dt = _normalize_dt(p.created_at, u.created_at)
            if u.created_at > p_dt:
                violations.append(
                    f"User {u.email} created_at ({u.created_at}) is after post {p.id} ({p_dt})."
                )

    # Check reports
    for r in plan.new_reports:
        p = post_by_id.get(r.post_id)
        if p is None:
            violations.append(f"Report {r.id} references missing post {r.post_id}.")
            continue
        if final_owner.get(r.post_id) == r.reporter_id:
            violations.append(f"Report {r.id} reporter equals post owner.")
        if p.created_at is not None and r.created_at < _normalize_dt(p.created_at, r.created_at):
            violations.append(f"Report {r.id} created_at is earlier than post created_at.")
        if r.status != "pending":
            if r.reviewed_by is None or r.reviewed_at is None:
                violations.append(f"Reviewed report {r.id} missing reviewed_by/reviewed_at.")
            elif plan.all_users_by_id[r.reviewed_by].role != "admin":
                violations.append(f"Report {r.id} reviewer is not an admin.")

    return violations


def _load_db_snapshot(
    db: Session,
) -> tuple[
    list[ExistingUserRecord],
    list[PostRecord],
    list[tuple[uuid.UUID, uuid.UUID]],
    list[tuple[uuid.UUID, uuid.UUID]],
    list[CardOCRRecord],
    int,
]:
    users = [
        ExistingUserRecord(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role or "user",
            is_active=bool(u.is_active),
            created_at=u.created_at,
        )
        for u in db.query(User).all()
    ]
    posts = [
        PostRecord(
            id=p.id,
            post_type=getattr(p.post_type, "value", str(p.post_type)),
            status=getattr(p.status, "value", str(p.status)),
            user_id=p.user_id,
            title=p.title,
            location_name=p.location_name,
            created_at=p.created_at,
        )
        for p in db.query(Post).order_by(Post.created_at.asc()).all()
    ]
    gt_pairs = [
        (row[0], row[1])
        for row in db.query(GroundTruth.lost_post_id, GroundTruth.found_post_id).all()
        if row[0] is not None and row[1] is not None
    ]
    match_pairs = [
        (row[0], row[1])
        for row in db.query(MatchResult.lost_post_id, MatchResult.found_post_id).all()
        if row[0] is not None and row[1] is not None
    ]
    ocr_records = [
        CardOCRRecord(
            post_id=c.post_id,
            card_type=c.card_type,
            holder_name=c.holder_name,
            issuer_org=c.issuer_org,
        )
        for c in db.query(CardOCRResult).all()
    ]
    existing_report_count = db.query(PostReport).count()
    return users, posts, gt_pairs, match_pairs, ocr_records, existing_report_count


def run_seed(
    db: Session,
    *,
    apply: bool = False,
    include_reports: bool = True,
    rng_seed: int = DEFAULT_RNG_SEED,
    demo_password: str = DEFAULT_DEMO_PASSWORD,
    _preloaded: tuple[Any, ...] | None = None,
) -> SeedPlan:
    """Load DB state, compute and validate SeedPlan, and optionally apply atomically."""
    if _preloaded is not None:
        users, posts, gt_pairs, match_pairs, ocr_records, existing_report_count = _preloaded
    else:
        users, posts, gt_pairs, match_pairs, ocr_records, existing_report_count = _load_db_snapshot(
            db
        )

    plan = build_seed_plan(
        existing_users=users,
        posts=posts,
        ground_truth_pairs=gt_pairs,
        match_pairs=match_pairs,
        card_ocr_records=ocr_records,
        existing_report_count=existing_report_count,
        include_reports=include_reports,
        rng_seed=rng_seed,
        demo_password=demo_password,
    )

    violations = validate_seed_plan(plan, posts, gt_pairs + match_pairs)
    if violations:
        raise ValueError("Seed plan failed validation:\n- " + "\n- ".join(violations[:10]))

    if not apply:
        return plan

    if not plan.new_users and not plan.post_assignments and not plan.new_reports:
        return plan

    shared_password_hash = hash_password(demo_password)

    try:
        if plan.new_users:
            user_models = [
                User(
                    id=u.id,
                    email=u.email,
                    password_hash=shared_password_hash,
                    full_name=u.full_name,
                    phone=u.phone,
                    role=u.role,
                    is_active=u.is_active,
                    created_at=u.created_at,
                )
                for u in plan.new_users
            ]
            db.add_all(user_models)
            db.flush()

        for post_id, user_id in plan.post_assignments.items():
            db.query(Post).filter(Post.id == post_id, Post.user_id.is_(None)).update(
                {Post.user_id: user_id},
                synchronize_session=False,
            )

        if plan.new_reports:
            report_models = [
                PostReport(
                    id=r.id,
                    post_id=r.post_id,
                    reporter_id=r.reporter_id,
                    reason=r.reason,
                    details=r.details,
                    status=r.status,
                    reviewed_by=r.reviewed_by,
                    reviewed_at=r.reviewed_at,
                    created_at=r.created_at,
                )
                for r in plan.new_reports
            ]
            db.add_all(report_models)

        db.commit()
    except Exception:
        db.rollback()
        raise

    return plan


def _print_summary(plan: SeedPlan, *, applied: bool) -> None:
    mode = "APPLIED (COMMITTED)" if applied else "DRY-RUN (NO CHANGES WRITTEN)"
    print(f"\n=== SEED REALISTIC USERS — {mode} ===")
    for key, val in plan.stats.items():
        print(f"  - {key}: {val}")

    group_counts: dict[str, int] = {}
    for u in plan.new_users:
        group_counts[u.persona_group] = group_counts.get(u.persona_group, 0) + 1
    if group_counts:
        print("\nNew users by persona group:")
        for grp, cnt in sorted(group_counts.items()):
            print(f"  - {grp}: {cnt}")

    if plan.demo_credentials:
        print("\nDemo accounts (Argon2id hashed):")
        for cred in plan.demo_credentials:
            print(
                f"  - [{cred['role']}] {cred['label']}: {cred['email']} | "
                f"{cred['full_name']} | pass: {cred['password']}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed realistic Vietnamese users and backfill posts.user_id safely."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist changes to the database (default is dry-run).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate seeding and print integrity report without writing to DB (default).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_RNG_SEED,
        help=f"Deterministic RNG seed (default: {DEFAULT_RNG_SEED}).",
    )
    parser.add_argument(
        "--no-reports",
        action="store_true",
        help="Skip creating sample post_reports.",
    )
    args = parser.parse_args()

    os.chdir(BACKEND_ROOT)
    from app.core.database import SessionLocal

    apply_changes = bool(args.apply and not args.dry_run)
    db = SessionLocal()
    try:
        plan = run_seed(
            db,
            apply=apply_changes,
            include_reports=not args.no_reports,
            rng_seed=args.seed,
        )
        _print_summary(plan, applied=apply_changes)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
