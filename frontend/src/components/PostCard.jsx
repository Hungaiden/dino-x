import React from 'react';
import { Link } from 'react-router-dom';
import { Camera, CheckCircle2, Clock, CreditCard, MapPin, Route, ShieldCheck } from 'lucide-react';
import { formatRelativeTime } from '../utils/formatters';
import SafeImage from './SafeImage';

const PostCard = ({ post }) => {
  const isLost = post.post_type === 'lost';
  const isResolved = post.status === 'resolved';
  const routeCount = Array.isArray(post.route_points) ? post.route_points.length : 0;
  const imgCount =
    typeof post.image_count === 'number'
      ? post.image_count
      : Array.isArray(post.image_urls)
        ? post.image_urls.length
        : 0;
  const aiStatus = post.ai_processing_status || 'completed';
  const isAiPending = aiStatus === 'pending' || aiStatus === 'processing';
  const isPendingHiddenImage = !post.primary_image_url && imgCount > 0 && isAiPending;
  const isProtectedHiddenImage = !post.primary_image_url && imgCount > 0 && !isAiPending;
  const fallbackText = post.primary_image_url
    ? 'Không thể tải ảnh'
    : isPendingHiddenImage
      ? 'Ảnh đang xử lý'
      : isProtectedHiddenImage
        ? 'Ảnh đang được bảo vệ'
        : 'Không có ảnh';

  return (
    <Link
      to={`/posts/${post.id}`}
      className="group bg-white rounded-2xl border border-slate-200/90 overflow-hidden hover:border-[#0f766e]/50 hover:shadow-lg hover:shadow-slate-200/70 transition-all duration-200 flex flex-col"
    >
      {/* Thumbnail */}
      <div className="relative aspect-[4/3] bg-slate-100 overflow-hidden">
        <SafeImage
          src={post.primary_image_url}
          alt={post.title}
          loading="lazy"
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
          fallbackText={fallbackText}
          fallbackIcon={!post.primary_image_url && imgCount > 0 ? ShieldCheck : undefined}
          fallbackIconClassName={
            !post.primary_image_url && imgCount > 0 ? 'text-[#0f766e]/75' : 'opacity-70'
          }
        />

        {/* Top-left Type Pill */}
        <div className="absolute top-3 left-3 flex items-center gap-1.5">
          <span
            className={`px-2.5 py-1 rounded-full text-[11px] font-extrabold tracking-wide uppercase shadow-sm ${
              isLost ? 'bg-[#dc2626] text-white' : 'bg-[#0f766e] text-white'
            }`}
          >
            {isLost ? 'Báo mất' : 'Nhặt được'}
          </span>
          {isResolved && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-emerald-600 text-white inline-flex items-center gap-1 shadow-sm">
              <CheckCircle2 size={12} /> Đã trả đồ
            </span>
          )}
        </div>

        {/* Bottom badges */}
        <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between gap-2">
          {post.has_card_ocr ? (
            <span className="px-2 py-0.5 rounded-lg bg-[#0d1c2e]/80 backdrop-blur-xs text-white text-[11px] font-semibold inline-flex items-center gap-1">
              <CreditCard size={12} className="text-teal-300" /> AI OCR Thẻ
            </span>
          ) : (
            <span />
          )}
          {imgCount > 0 && (
            <span className="px-2 py-0.5 rounded-lg bg-[#0d1c2e]/75 backdrop-blur-xs text-white text-[11px] font-semibold inline-flex items-center gap-1">
              <Camera size={11} /> {imgCount} ảnh
            </span>
          )}
        </div>
      </div>

      {/* Content */}
      <div className="p-4 flex-1 flex flex-col">
        <div className="flex items-center justify-between gap-2 mb-1.5">
          <span className="text-[11px] font-bold text-[#0f766e] bg-[#f0fdfa] border border-[#ccfbf1] px-2 py-0.5 rounded-md truncate">
            {post.category?.name_vi || post.category?.name || 'Đồ vật khác'}
          </span>
          <span className="text-[11px] text-[#64748b] inline-flex items-center gap-1 shrink-0">
            <Clock size={11} /> {formatRelativeTime(post.created_at)}
          </span>
        </div>

        <h3 className="text-[15px] font-bold text-[#0d1c2e] line-clamp-2 group-hover:text-[#0f766e] transition-colors leading-snug mb-2">
          {post.title}
        </h3>

        <div className="mt-auto pt-2.5 border-t border-slate-100 space-y-1.5 text-xs text-[#475569]">
          <div className="flex items-start gap-1.5">
            <MapPin size={14} className="text-[#64748b] shrink-0 mt-0.5" />
            <span className="line-clamp-1">
              {post.location_name || 'Chưa cập nhật địa điểm'}
            </span>
          </div>
          {routeCount > 1 && (
            <div className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#0f766e] bg-[#eff4ff] px-2 py-0.5 rounded-md">
              <Route size={12} /> Lộ trình {routeCount} điểm • {Math.round(post.radius_meters || 300)}m
            </div>
          )}
        </div>
      </div>
    </Link>
  );
};

export default PostCard;
