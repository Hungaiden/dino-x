import React, { useCallback, useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Copy,
  CreditCard,
  Flag,
  Loader2,
  Lock,
  Mail,
  MapPin,
  Phone,
  RefreshCw,
  Route,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
  X,
  XCircle,
} from 'lucide-react';
import {
  confirmMatch,
  getPostDetail,
  getPostMatches,
  rejectMatch,
  reportPost,
  resolveMatch,
  triggerPostDetection,
  triggerPostMatching,
} from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  CARD_TYPE_LABELS,
  OCR_STATUS_LABELS,
  POST_STATUS_LABELS,
  REPORT_REASON_LABELS,
  formatDateTime,
  formatPercent,
  formatRelativeTime,
  formatShortCode,
} from '../utils/formatters';
import { setupVietnamMapLayers } from '../utils/leafletVietnamMap';

const MiniRouteMap = ({ post }) => {
  const mapRef = useRef(null);

  useEffect(() => {
    if (!mapRef.current || !post) return undefined;
    const pts =
      Array.isArray(post.route_points) && post.route_points.length > 0
        ? post.route_points
        : post.latitude != null && post.longitude != null
          ? [{ order: 1, latitude: post.latitude, longitude: post.longitude }]
          : [];
    if (pts.length === 0) return undefined;

    const map = L.map(mapRef.current, {
      center: [pts[0].latitude, pts[0].longitude],
      zoom: 15,
      scrollWheelZoom: false,
    });
    setupVietnamMapLayers(map);

    const color = post.post_type === 'found' ? '#0f766e' : '#dc2626';
    const latlngs = pts.map((p) => [p.latitude, p.longitude]);

    if (latlngs.length === 1) {
      L.circle(latlngs[0], {
        radius: Number(post.radius_meters || 300),
        color,
        fillColor: color,
        fillOpacity: 0.14,
        weight: 2,
      }).addTo(map);
    } else {
      L.polyline(latlngs, { color, weight: 4, dashArray: '8, 6' }).addTo(map);
    }

    pts.forEach((pt, idx) => {
      L.marker([pt.latitude, pt.longitude], {
        icon: L.divIcon({
          className: 'mini-route-pin',
          html: `<div style="width:26px;height:26px;border-radius:9999px;background:${color};color:#fff;font-weight:800;font-size:12px;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.3);">${
            pts.length > 1 ? idx + 1 : '●'
          }</div>`,
          iconSize: [26, 26],
          iconAnchor: [13, 13],
        }),
      }).addTo(map);
    });

    if (latlngs.length > 1) {
      map.fitBounds(L.latLngBounds(latlngs), { padding: [30, 30] });
    }

    return () => {
      map.remove();
    };
  }, [post]);

  return <div ref={mapRef} className="w-full h-64 rounded-2xl overflow-hidden border border-slate-200" />;
};

const UI_MIN_MATCH_SCORE = 0.55;
const DEFAULT_VISIBLE_MATCHES = 5;
const MAX_VISIBLE_MATCHES = 10;

const getMatchConfidenceTier = (score) => {
  const s = Number(score || 0);
  if (s >= 0.8) {
    return { label: 'Khớp rất cao', className: 'bg-emerald-700 text-white' };
  }
  if (s >= 0.65) {
    return { label: 'Khả năng cao', className: 'bg-[#0f766e] text-white' };
  }
  if (s >= 0.55) {
    return {
      label: 'Cần kiểm tra thêm',
      className: 'bg-amber-100 text-amber-900 border border-amber-300',
    };
  }
  return { label: 'Đang xác minh', className: 'bg-slate-200 text-slate-800' };
};

const PostDetailPage = () => {
  const { postId } = useParams();
  const { user, loading: authLoading, isAuthenticated, isAdmin } = useAuth();
  const navigate = useNavigate();

  const [post, setPost] = useState(null);
  const [activeImage, setActiveImage] = useState(0);
  const [matches, setMatches] = useState([]);
  const [showAllMatches, setShowAllMatches] = useState(false);
  const [loading, setLoading] = useState(true);
  const [matchingBusy, setMatchingBusy] = useState(false);
  const [retryingAi, setRetryingAi] = useState(false);
  const [error, setError] = useState('');
  const pollAttemptsRef = useRef(0);

  // Confirmation modal/note state
  const [confirmTarget, setConfirmTarget] = useState(null);
  const [verificationNote, setVerificationNote] = useState('');
  const [actionBusyId, setActionBusyId] = useState(null);
  const [feedback, setFeedback] = useState('');

  // Report modal state
  const [reportOpen, setReportOpen] = useState(false);
  const [reportReason, setReportReason] = useState('pii_exposure');
  const [reportDetails, setReportDetails] = useState('');
  const [reportBusy, setReportBusy] = useState(false);

  const fetchMatchesForPost = useCallback(
    async (detailData) => {
      const isPostLost = detailData?.post_type === 'lost';
      const isPostOwner = Boolean(
        isAuthenticated &&
        user &&
        detailData?.user_id &&
        String(user.id) === String(detailData.user_id)
      );
      if (isPostOwner || isAdmin) {
        const matchData = await getPostMatches(postId, {
          min_score: isPostLost ? UI_MIN_MATCH_SCORE : 0,
          limit: MAX_VISIBLE_MATCHES,
        }).catch(() => ({ items: [] }));
        setMatches(matchData.items || []);
      } else {
        setMatches([]);
      }
    },
    [postId, isAuthenticated, user, isAdmin]
  );

  const loadAll = useCallback(async () => {
    if (authLoading) return;
    setLoading(true);
    setError('');
    setShowAllMatches(false);
    pollAttemptsRef.current = 0;
    try {
      const detailData = await getPostDetail(postId);
      setPost(detailData);
      await fetchMatchesForPost(detailData);
    } catch {
      setError('Không tìm thấy bài đăng hoặc bài đăng đã bị xóa.');
    } finally {
      setLoading(false);
    }
  }, [postId, authLoading, fetchMatchesForPost]);

  const refreshSilently = useCallback(async () => {
    try {
      const detailData = await getPostDetail(postId);
      setPost(detailData);
      const aiStatus = detailData?.ai_processing_status || 'completed';
      if (aiStatus === 'completed') {
        await fetchMatchesForPost(detailData);
      }
    } catch {
      // Ignore transient background polling errors
    }
  }, [postId, fetchMatchesForPost]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const aiProcessingStatus = post?.ai_processing_status || 'completed';
  const isAiRunning = aiProcessingStatus === 'pending' || aiProcessingStatus === 'processing';

  useEffect(() => {
    if (!isAiRunning) {
      pollAttemptsRef.current = 0;
      return undefined;
    }

    const timer = window.setInterval(() => {
      pollAttemptsRef.current += 1;
      if (pollAttemptsRef.current > 60) {
        window.clearInterval(timer);
        return;
      }
      refreshSilently();
    }, 2500);

    return () => window.clearInterval(timer);
  }, [isAiRunning, refreshSilently]);

  const handleRetryAiPipeline = async () => {
    setRetryingAi(true);
    setFeedback('');
    try {
      await triggerPostDetection(postId, { runAsync: true, forceReprocess: true });
      pollAttemptsRef.current = 0;
      setPost((prev) => (prev ? { ...prev, ai_processing_status: 'pending' } : prev));
      setFeedback('Đã đưa bài đăng vào hàng đợi xử lý AI lại.');
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể khởi động lại phân tích AI.');
    } finally {
      setRetryingAi(false);
    }
  };

  const handleRunMatching = async () => {
    setMatchingBusy(true);
    setFeedback('');
    try {
      await triggerPostMatching(postId);
      const matchData = await getPostMatches(postId, {
        min_score: UI_MIN_MATCH_SCORE,
        limit: MAX_VISIBLE_MATCHES,
      });
      setMatches(matchData.items || []);
      setFeedback('Đã cập nhật danh sách gợi ý khớp bằng AI.');
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể chạy quét khớp lúc này.');
    } finally {
      setMatchingBusy(false);
    }
  };

  const handleDirectApproveClaim = async (matchId) => {
    setActionBusyId(matchId);
    try {
      const res = await confirmMatch(matchId, null);
      setFeedback(
        res.contact_unlocked
          ? 'Đã xác nhận đúng chủ! Thông tin liên hệ đã được mở khóa cho hai bên.'
          : 'Đã xác nhận từ phía bạn.'
      );
      await loadAll();
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể xác nhận yêu cầu nhận đồ.');
    } finally {
      setActionBusyId(null);
    }
  };

  const handleConfirmMatch = async (e) => {
    e.preventDefault();
    if (!confirmTarget) return;
    setActionBusyId(confirmTarget.match_id);
    try {
      const res = await confirmMatch(confirmTarget.match_id, verificationNote.trim() || null);
      setConfirmTarget(null);
      setVerificationNote('');
      setFeedback(
        res.contact_unlocked
          ? 'Cả hai bên đã xác nhận khớp! Thông tin liên hệ đã được mở khóa.'
          : 'Đã gửi xác nhận & đặc điểm đối soát. Chờ phía còn lại xác nhận để mở khóa SĐT/Email.'
      );
      await loadAll();
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể gửi xác nhận khớp.');
    } finally {
      setActionBusyId(null);
    }
  };

  const handleReject = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await rejectMatch(matchId);
      setFeedback('Đã từ chối gợi ý ghép cặp này.');
      await loadAll();
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể từ chối gợi ý.');
    } finally {
      setActionBusyId(null);
    }
  };

  const handleResolve = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await resolveMatch(matchId);
      setFeedback('Chúc mừng! Đã hoàn tất bàn giao đồ và đóng cả hai bài đăng sang trạng thái Đã trao trả.');
      await loadAll();
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể hoàn tất bàn giao.');
    } finally {
      setActionBusyId(null);
    }
  };

  const handleSubmitReport = async (e) => {
    e.preventDefault();
    if (!isAuthenticated) {
      navigate('/login', { state: { from: `/posts/${postId}` } });
      return;
    }
    setReportBusy(true);
    try {
      await reportPost(postId, { reason: reportReason, details: reportDetails.trim() || null });
      setReportOpen(false);
      setReportDetails('');
      setFeedback('Đã gửi báo cáo vi phạm cho Quản trị viên kiểm duyệt. Cảm ơn bạn!');
    } catch (err) {
      setFeedback(err?.response?.data?.detail || 'Không thể gửi báo cáo vi phạm.');
    } finally {
      setReportBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="py-24 flex flex-col items-center justify-center gap-3 text-[#64748b]">
        <Loader2 size={28} className="animate-spin text-[#0f766e]" />
        <span className="text-sm font-medium">Đang tải chi tiết bài đăng...</span>
      </div>
    );
  }

  if (error || !post) {
    return (
      <div className="max-w-lg mx-auto px-4 py-16 text-center space-y-4">
        <p className="text-lg font-bold text-[#0d1c2e]">{error || 'Không tìm thấy bài đăng'}</p>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold"
        >
          <ArrowLeft size={16} /> Quay lại Bảng tin
        </Link>
      </div>
    );
  }

  const isLost = post.post_type === 'lost';
  const isOwner = Boolean(
    isAuthenticated && user && post.user_id && String(user.id) === String(post.user_id)
  );
  const canViewAiMatches = Boolean(isLost && (isOwner || isAdmin));
  const canViewFoundClaims = Boolean(!isLost && (isOwner || isAdmin));
  const canViewMatchSection = canViewAiMatches || canViewFoundClaims;
  const visibleMatches =
    canViewAiMatches && !showAllMatches ? matches.slice(0, DEFAULT_VISIBLE_MATCHES) : matches;
  const hasMoreMatches = canViewAiMatches && matches.length > DEFAULT_VISIBLE_MATCHES;
  const images = post.images || [];
  const currentImgUrl = images[activeImage]?.original_url || images[0]?.original_url || null;
  const hasGeo =
    (post.route_points && post.route_points.length > 0) ||
    (post.latitude != null && post.longitude != null);
  const canActOnMatch = (item) => {
    if (!isAuthenticated || !user) return false;
    if (isAdmin) return true;
    const myId = String(user.id);
    return myId === String(post.user_id) || myId === String(item.candidate_post?.author?.id);
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Top breadcrumb */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-bold text-[#3e4947] hover:text-[#0f766e]"
        >
          <ArrowLeft size={16} /> Quay lại Bảng tin
        </Link>
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-[#64748b]">{formatShortCode(post.id)}</span>
          <button
            type="button"
            onClick={() => setReportOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:border-red-300 hover:text-[#dc2626] text-xs font-bold text-[#475569] transition-colors cursor-pointer"
          >
            <Flag size={13} /> Báo cáo vi phạm
          </button>
        </div>
      </div>

      {feedback && (
        <div className="px-4 py-3 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-sm font-semibold text-[#0f766e] flex items-center justify-between gap-3">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback('')} className="cursor-pointer">
            <X size={16} />
          </button>
        </div>
      )}

      {isAiRunning && (
        <div className="px-4 py-3.5 rounded-2xl bg-sky-50 border border-sky-200 text-sm text-sky-900 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Loader2 size={18} className="animate-spin text-sky-600 shrink-0" />
            <div>
              <div className="font-bold">
                {aiProcessingStatus === 'pending'
                  ? 'Bài đăng đang trong hàng đợi xử lý AI...'
                  : 'AI Worker đang nhận diện vật thể, trích xuất OCR và tìm gợi ý khớp...'}
              </div>
              <div className="text-xs text-sky-700">
                Kết quả sẽ tự động cập nhật sau vài giây, bạn không cần tải lại trang.
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={refreshSilently}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-sky-200 text-xs font-bold text-sky-800 hover:bg-sky-100 cursor-pointer"
          >
            <RefreshCw size={13} /> Kiểm tra ngay
          </button>
        </div>
      )}

      {aiProcessingStatus === 'failed' && (isOwner || isAdmin) && (
        <div className="px-4 py-3.5 rounded-2xl bg-amber-50 border border-amber-200 text-sm text-amber-900 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <AlertTriangle size={18} className="text-amber-600 shrink-0" />
            <span>Quá trình phân tích AI cho bài đăng này gặp gián đoạn.</span>
          </div>
          <button
            type="button"
            onClick={handleRetryAiPipeline}
            disabled={retryingAi}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-amber-300 text-xs font-bold text-amber-900 hover:bg-amber-100 cursor-pointer disabled:opacity-60"
          >
            <RefreshCw size={13} className={retryingAi ? 'animate-spin' : ''} />
            {retryingAi ? 'Đang gửi lại...' : 'Chạy lại phân tích AI'}
          </button>
        </div>
      )}

      {/* Main 2-column Detail Layout matching Figma 1:823 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Images + Description + OCR + Route Map */}
        <div className="lg:col-span-8 space-y-5">
          {/* Image Showcase */}
          <div className="bg-white rounded-3xl border border-slate-200 p-4 space-y-3">
            <div className="relative aspect-[16/10] bg-slate-100 rounded-2xl overflow-hidden">
              {currentImgUrl ? (
                <img
                  src={currentImgUrl}
                  alt={post.title}
                  className="w-full h-full object-contain bg-slate-900/5"
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-slate-400 text-sm">
                  Không có ảnh
                </div>
              )}
              <span
                className={`absolute top-3 left-3 px-3 py-1 rounded-full text-xs font-extrabold uppercase text-white shadow ${
                  isLost ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                }`}
              >
                {isLost ? 'Báo mất' : 'Nhặt được'}
              </span>
            </div>

            {images.length > 1 && (
              <div className="flex items-center gap-2.5 overflow-x-auto pb-1">
                {images.map((img, idx) => (
                  <button
                    key={img.id}
                    type="button"
                    onClick={() => setActiveImage(idx)}
                    className={`w-20 h-16 rounded-xl overflow-hidden border-2 shrink-0 cursor-pointer ${
                      activeImage === idx ? 'border-[#0f766e]' : 'border-transparent opacity-70'
                    }`}
                  >
                    <img src={img.original_url} alt="" className="w-full h-full object-cover" />
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Description + AI Detected Objects + OCR Card PII-masked */}
          <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-5">
            <div>
              <h2 className="text-base font-extrabold text-[#0d1c2e] mb-2">
                Mô tả chi tiết đồ vật
              </h2>
              <p className="text-sm text-[#3e4947] leading-relaxed whitespace-pre-line">
                {post.description || 'Người đăng không nhập thêm mô tả chi tiết.'}
              </p>
            </div>

            {post.card_ocr_results && post.card_ocr_results.length > 0 && (
              <div className="p-4 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] space-y-2">
                <div className="flex items-center gap-2 text-xs font-extrabold text-[#0f766e] uppercase">
                  <CreditCard size={15} /> Thông tin thẻ trích xuất bằng AI OCR (đã che PII bảo mật)
                </div>
                {post.card_ocr_results.map((rec) => (
                  <div
                    key={rec.id}
                    className="grid sm:grid-cols-2 gap-1.5 text-xs text-[#0d1c2e] bg-white/80 rounded-xl p-3 border border-[#ccfbf1]"
                  >
                    <span>
                      <strong>Loại giấy tờ:</strong>{' '}
                      {CARD_TYPE_LABELS[rec.card_type] || rec.card_type}
                    </span>
                    {rec.holder_name && (
                      <span>
                        <strong>Chủ thẻ:</strong> {rec.holder_name}
                      </span>
                    )}
                    {rec.card_number_masked && (
                      <span>
                        <strong>Số định danh:</strong> {rec.card_number_masked}
                      </span>
                    )}
                    {rec.issuer_org && (
                      <span>
                        <strong>Đơn vị cấp:</strong> {rec.issuer_org}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}

            {post.detected_objects && post.detected_objects.length > 0 && (
              <div>
                <h3 className="text-xs font-extrabold uppercase tracking-wider text-[#64748b] mb-2.5">
                  Vật thể AI nhận diện ({post.detected_objects.length})
                </h3>
                <div className="flex flex-wrap gap-2.5">
                  {post.detected_objects.map((obj) => (
                    <div
                      key={obj.id}
                      className="flex items-center gap-2.5 p-2 pr-3 rounded-xl bg-slate-50 border border-slate-200"
                    >
                      {obj.crop_image_url && (
                        <img
                          src={obj.crop_image_url}
                          alt={obj.label}
                          className="w-10 h-10 rounded-lg object-cover border border-slate-200"
                        />
                      )}
                      <div className="text-xs">
                        <div className="font-bold text-[#0d1c2e] capitalize">
                          {obj.label || 'Vật thể'}
                        </div>
                        <div className="text-[11px] text-[#64748b]">
                          Tin cậy {formatPercent(obj.confidence)}
                          {obj.has_embedding ? ' • CLIP 512D' : ''}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Interactive Route Map */}
          {hasGeo && (
            <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-extrabold text-[#0d1c2e] flex items-center gap-2">
                  <Route size={18} className="text-[#0f766e]" />
                  Vị trí &amp; Lộ trình ({post.route_points?.length || 1} điểm • Bán kính{' '}
                  {Math.round(post.radius_meters || 300)}m)
                </h2>
                <Link
                  to={`/map?postId=${post.id}`}
                  className="text-xs font-bold text-[#0f766e] hover:underline"
                >
                  Mở trên bản đồ lớn →
                </Link>
              </div>
              <MiniRouteMap post={post} />
            </div>
          )}
        </div>

        {/* Right Sidebar: Metadata & Privacy-Protected Author Card */}
        <div className="lg:col-span-4 space-y-5">
          <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <span
                className={`px-2.5 py-1 rounded-full text-xs font-bold ${
                  post.status === 'resolved'
                    ? 'bg-emerald-50 text-emerald-700'
                    : post.status === 'closed'
                      ? 'bg-slate-100 text-slate-600'
                      : 'bg-[#f0fdfa] text-[#0f766e]'
                }`}
              >
                {POST_STATUS_LABELS[post.status] || post.status}
              </span>
              <span className="text-xs text-[#64748b]">
                Đăng {formatRelativeTime(post.created_at)}
              </span>
            </div>

            <h1 className="text-xl font-extrabold text-[#0d1c2e] leading-snug">{post.title}</h1>

            <div className="space-y-3 pt-3 border-t border-slate-100 text-sm">
              <div className="flex items-start gap-2.5">
                <Sparkles size={16} className="text-[#0f766e] shrink-0 mt-0.5" />
                <div>
                  <div className="text-[11px] font-bold uppercase text-[#64748b]">Danh mục</div>
                  <div className="font-semibold text-[#0d1c2e]">
                    {post.category?.name_vi || post.category?.name || 'Đồ vật khác'}
                  </div>
                </div>
              </div>

              <div className="flex items-start gap-2.5">
                <Calendar size={16} className="text-[#0f766e] shrink-0 mt-0.5" />
                <div>
                  <div className="text-[11px] font-bold uppercase text-[#64748b]">
                    Thời gian sự kiện
                  </div>
                  <div className="font-semibold text-[#0d1c2e]">
                    {formatDateTime(post.event_time)}
                  </div>
                </div>
              </div>

              <div className="flex items-start gap-2.5">
                <MapPin size={16} className="text-[#0f766e] shrink-0 mt-0.5" />
                <div>
                  <div className="text-[11px] font-bold uppercase text-[#64748b]">Địa điểm</div>
                  <div className="font-semibold text-[#0d1c2e]">
                    {post.location_name || 'Chưa cập nhật'}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Author + 2-Way Privacy Guarantee */}
          <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[#0f766e] font-extrabold flex items-center justify-center shrink-0">
                {post.author?.full_name ? (
                  post.author.full_name.slice(0, 1).toUpperCase()
                ) : (
                  <UserIcon size={18} />
                )}
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-extrabold text-[#0d1c2e]">
                    {post.author?.full_name || 'Thành viên cộng đồng TìmLại'}
                  </span>
                  {isOwner && (
                    <span className="px-2 py-0.5 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[10px] font-extrabold text-[#0f766e]">
                      Bài đăng của bạn
                    </span>
                  )}
                </div>
                <div className="text-xs text-[#64748b]">Thành viên xác thực qua tài khoản</div>
              </div>
            </div>

            {isOwner && user && (
              <div className="p-3.5 rounded-2xl bg-slate-50 border border-slate-200 space-y-1.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[#0d1c2e]">Thông tin liên hệ của bạn</span>
                  <span className="text-[10px] font-bold text-[#64748b] inline-flex items-center gap-1">
                    <Lock size={10} /> Chỉ mình bạn thấy
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[#3e4947]">
                  <span className="inline-flex items-center gap-1.5">
                    <Phone size={12} className="text-[#0f766e]" />
                    {user.phone || 'Chưa cập nhật SĐT'}
                  </span>
                  {user.email && (
                    <span className="inline-flex items-center gap-1.5">
                      <Mail size={12} className="text-[#0f766e]" />
                      {user.email}
                    </span>
                  )}
                </div>
              </div>
            )}

            <div className="p-3.5 rounded-2xl bg-[#eff4ff] border border-[#e6eeff] text-xs text-[#3e4947] leading-relaxed flex gap-2.5">
              <Lock size={16} className="text-[#0f766e] shrink-0 mt-0.5" />
              <span>
                {isOwner && isLost ? (
                  <>
                    SĐT và Email của bạn đang được <strong>ẩn với người lạ</strong>. Hãy kiểm tra
                    mục <strong>Gợi ý khớp AI</strong> bên dưới để gửi đặc điểm xác minh tới người
                    nhặt và mở khóa liên hệ 2 chiều.
                  </>
                ) : isOwner && !isLost ? (
                  <>
                    SĐT và Email của bạn đang được <strong>ẩn với người lạ</strong> để chống nhận
                    vơ. Yêu cầu nhận đồ từ chủ nhân (kèm đặc điểm xác minh) sẽ hiển thị ngay{' '}
                    <strong>bên dưới bài viết này</strong> và tại mục{' '}
                    <Link to="/my-posts" className="font-bold text-[#0f766e] underline">
                      Yêu cầu nhận / trả
                    </Link>{' '}
                    để bạn đối chiếu và duyệt.
                  </>
                ) : isAdmin ? (
                  <>
                    Chế độ quản trị: SĐT và Email của người đăng được{' '}
                    <strong>ẩn mặc định với cộng đồng</strong> và chỉ mở khóa khi cả hai bên xác
                    nhận đúng đồ.
                  </>
                ) : isLost ? (
                  <>
                    Số điện thoại và Email của chủ đồ được <strong>ẩn mặc định</strong>. Nếu bạn
                    nhặt được món đồ này, hãy{' '}
                    <Link to="/posts/new?type=found" className="font-bold text-[#0f766e] underline">
                      đăng tin Nhặt được
                    </Link>{' '}
                    để AI tự động ghép khớp và gửi thông báo tới chủ đồ.
                  </>
                ) : (
                  <>
                    Số điện thoại và Email của người nhặt được <strong>ẩn mặc định</strong> để chống
                    nhận vơ. Nếu đây là đồ bạn bị mất, hãy{' '}
                    <Link to="/posts/new?type=lost" className="font-bold text-[#0f766e] underline">
                      đăng tin Báo mất
                    </Link>{' '}
                    để AI tự động đối chiếu và gửi yêu cầu xác minh tới người nhặt.
                  </>
                )}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Matching Section:
          - Bài Báo mất (lost): Chủ bài / Admin xem Gợi ý khớp AI + nút Quét lại.
          - Bài Nhặt được (found): Chủ bài / Admin CHỈ xem Yêu cầu nhận đồ đã được người mất gửi xác minh.
          - Khách / người lạ: ẩn hoàn toàn. */}
      {canViewMatchSection && (
        <section className="bg-white rounded-3xl border border-slate-200 p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold text-[#0d1c2e] flex items-center gap-2">
              {canViewAiMatches ? (
                <Sparkles size={19} className="text-[#0f766e]" />
              ) : (
                <ShieldCheck size={19} className="text-[#0f766e]" />
              )}
              {canViewAiMatches
                ? `Gợi ý khớp thông minh bằng AI (${matches.length})`
                : `Yêu cầu nhận đồ gửi tới bài này (${matches.length})`}
            </h2>
            <p className="text-xs text-[#64748b] mt-0.5">
              {canViewAiMatches
                ? 'Thuật toán Greedy Bipartite + Đa tín hiệu (Ảnh 55% • Danh mục 25% • Vị trí 12% • Thời gian 8% • Semantic Gate & Card OCR)'
                : 'Chỉ hiển thị khi chủ đồ đã bấm xác minh đúng món đồ này kèm đặc điểm bí mật để bạn đối chiếu và mở khóa liên hệ.'}
            </p>
          </div>
          {canViewAiMatches && (
            <button
              type="button"
              onClick={handleRunMatching}
              disabled={matchingBusy}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#f0fdfa] hover:bg-[#ccfbf1] border border-[#99f6e4] text-[#0f766e] text-xs font-bold transition-colors cursor-pointer"
            >
              <RefreshCw size={14} className={matchingBusy ? 'animate-spin' : ''} />
              {matchingBusy ? 'Đang quét AI...' : 'Quét lại gợi ý khớp'}
            </button>
          )}
        </div>

        {matches.length === 0 ? (
          <div className="p-8 rounded-2xl bg-slate-50 border border-dashed border-slate-200 text-center text-sm text-[#64748b]">
            {canViewAiMatches ? (
              <>
                Chưa có gợi ý phù hợp (ngưỡng khớp ≥ 55%). Bấm{' '}
                <strong>“Quét lại gợi ý khớp”</strong> khi có thêm bài đăng mới.
              </>
            ) : (
              <>
                Chưa có chủ đồ nào gửi yêu cầu xác minh nhận món đồ này. Khi có người mất gửi đặc
                điểm đối soát, yêu cầu sẽ xuất hiện tại đây và ở tab{' '}
                <Link to="/my-posts" className="font-bold text-[#0f766e] underline">
                  Yêu cầu nhận / trả
                </Link>
                .
              </>
            )}
          </div>
        ) : (
          <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {visibleMatches.map((item) => {
              const cp = item.candidate_post;
              const sc = item.scores;
              const confidenceTier = getMatchConfidenceTier(sc.total_score);
              const isConfirmed = item.status === 'confirmed';
              const isHandoverResolved = Boolean(
                item.is_resolved ||
                  (isConfirmed && (post.status === 'resolved' || cp.status === 'resolved'))
              );
              const isRejected = item.status === 'rejected';
              const allowed = canActOnMatch(item);
              const myId = user ? String(user.id) : null;
              const iAmSourceOwner = myId && myId === String(post.user_id);
              const iAmCandidateOwner = myId && myId === String(cp.author?.id);
              const myAlreadyConfirmed =
                (iAmSourceOwner && (isLost ? item.lost_confirmed : item.found_confirmed)) ||
                (iAmCandidateOwner && (isLost ? item.found_confirmed : item.lost_confirmed));

              return (
                <div
                  key={item.match_id}
                  className={`rounded-2xl border p-4 space-y-3 transition-all ${
                    isConfirmed
                      ? 'border-emerald-300 bg-emerald-50/30'
                      : isRejected
                        ? 'border-slate-200 bg-slate-50 opacity-65'
                        : 'border-slate-200 bg-white hover:border-[#0f766e]/50'
                  }`}
                >
                  <div className="flex gap-3.5">
                    <Link
                      to={`/posts/${cp.id}`}
                      className="w-24 h-24 rounded-xl overflow-hidden bg-slate-100 shrink-0 border border-slate-200"
                    >
                      {cp.primary_image_url ? (
                        <img
                          src={cp.primary_image_url}
                          alt={cp.title}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center text-[11px] text-slate-400">
                          Không ảnh
                        </div>
                      )}
                    </Link>

                    <div className="flex-1 min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-xs font-extrabold ${confidenceTier.className}`}
                        >
                          {formatPercent(sc.total_score)} • {confidenceTier.label}
                        </span>
                        <span className="text-[11px] font-bold text-[#64748b]">
                          {isHandoverResolved
                            ? '✓ Đã bàn giao xong'
                            : isConfirmed
                              ? 'Đã xác nhận 2 chiều'
                              : isRejected
                                ? 'Đã từ chối'
                                : item.lost_confirmed || item.found_confirmed
                                  ? 'Chờ bên kia xác nhận'
                                  : 'Đang chờ xác minh'}
                        </span>
                      </div>

                      <Link
                        to={`/posts/${cp.id}`}
                        className="block text-sm font-bold text-[#0d1c2e] hover:text-[#0f766e] line-clamp-2"
                      >
                        {cp.title}
                      </Link>

                      <div className="text-xs text-[#64748b] line-clamp-1">
                        {cp.location_name || 'Chưa rõ địa điểm'}
                        {sc.distance_meters != null ? ` • Cách ${Math.round(sc.distance_meters)}m` : ''}
                      </div>
                    </div>
                  </div>

                  {/* Multi-modal score pills */}
                  <div className="flex flex-wrap gap-1.5 text-[11px] font-semibold">
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[#3e4947]">
                      Ảnh: {formatPercent(sc.image_score)}
                    </span>
                    {sc.category_score != null && (
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[#3e4947]">
                        Danh mục: {formatPercent(sc.category_score)}
                      </span>
                    )}
                    {sc.location_score != null && (
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[#3e4947]">
                        Vị trí: {formatPercent(sc.location_score)}
                      </span>
                    )}
                    {sc.time_score != null && (
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[#3e4947]">
                        Thời gian: {formatPercent(sc.time_score)}
                      </span>
                    )}
                    {sc.ocr_identity_status && sc.ocr_identity_status !== 'neutral' && (
                      <span
                        className={`px-2 py-0.5 rounded-md font-bold ${
                          sc.ocr_identity_status === 'identity_conflict'
                            ? 'bg-red-100 text-[#dc2626]'
                            : 'bg-teal-100 text-[#0f766e]'
                        }`}
                      >
                        OCR: {OCR_STATUS_LABELS[sc.ocr_identity_status] || sc.ocr_identity_status}
                      </span>
                    )}
                  </div>

                  {item.verification_note && (
                    <div className="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
                      <strong>Đặc điểm đối soát:</strong> {item.verification_note}
                    </div>
                  )}

                  {/* Unlocked Contact Box when BOTH confirmed */}
                  {item.contact_unlocked && item.counterpart_contact && (
                    <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 space-y-1.5 text-xs">
                      <div className="font-extrabold text-emerald-800 flex items-center gap-1.5">
                        <ShieldCheck size={14} /> Liên hệ đã mở khóa 2 chiều:
                      </div>
                      <div className="flex flex-wrap items-center gap-3 text-emerald-950">
                        <span className="font-bold">{item.counterpart_contact.full_name}</span>
                        {item.counterpart_contact.phone && (
                          <button
                            type="button"
                            onClick={() => navigator.clipboard?.writeText(item.counterpart_contact.phone)}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-emerald-300 font-bold cursor-pointer"
                          >
                            <Phone size={12} /> {item.counterpart_contact.phone} <Copy size={11} />
                          </button>
                        )}
                        {item.counterpart_contact.email && (
                          <a
                            href={`mailto:${item.counterpart_contact.email}`}
                            className="inline-flex items-center gap-1 underline font-semibold"
                          >
                            <Mail size={12} /> {item.counterpart_contact.email}
                          </a>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Action Buttons */}
                  {allowed &&
                    !isRejected &&
                    (isHandoverResolved ? (
                      <div className="pt-2 border-t border-emerald-200 flex items-center gap-1.5 text-xs font-bold text-emerald-800">
                        <CheckCircle2 size={14} className="text-emerald-600 shrink-0" />
                        Đã hoàn tất bàn giao đồ thành công.
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                        {!isConfirmed ? (
                          myAlreadyConfirmed ? (
                            <span className="flex-1 py-2 px-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs font-bold text-center">
                              Bạn đã xác nhận • Đang chờ đối phương xác nhận
                            </span>
                          ) : (
                            <button
                              type="button"
                              disabled={actionBusyId === item.match_id}
                              onClick={() =>
                                canViewFoundClaims
                                  ? handleDirectApproveClaim(item.match_id)
                                  : setConfirmTarget(item)
                              }
                              className="flex-1 py-2 px-3 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer"
                            >
                              <CheckCircle2 size={14} />{' '}
                              {canViewFoundClaims
                                ? 'Xác nhận đúng chủ — Mở khóa liên hệ'
                                : 'Đây là đồ của tôi — Gửi xác minh'}
                            </button>
                          )
                        ) : (
                          <button
                            type="button"
                            disabled={actionBusyId === item.match_id}
                            onClick={() => handleResolve(item.match_id)}
                            className="flex-1 py-2 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer"
                          >
                            <CheckCircle2 size={14} /> Xác nhận đã bàn giao xong
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={actionBusyId === item.match_id}
                          onClick={() => {
                            if (
                              isConfirmed &&
                              !window.confirm(
                                'Bạn chắc chắn muốn hủy ghép cặp này vì không đúng đồ?'
                              )
                            ) {
                              return;
                            }
                            handleReject(item.match_id);
                          }}
                          className="py-2 px-3 rounded-xl border border-slate-200 hover:border-red-300 hover:text-[#dc2626] text-xs font-bold text-[#475569] inline-flex items-center gap-1 cursor-pointer"
                        >
                          <XCircle size={14} /> {isConfirmed ? 'Hủy khớp' : 'Từ chối'}
                        </button>
                      </div>
                    ))}
                </div>
              );
            })}
          </div>
          {hasMoreMatches && (
            <div className="flex justify-center pt-1">
              <button
                type="button"
                onClick={() => setShowAllMatches((prev) => !prev)}
                className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:border-[#0f766e] text-[#0f766e] text-xs font-bold transition-colors cursor-pointer"
              >
                {showAllMatches
                  ? 'Thu gọn về Top 5 gợi ý tốt nhất'
                  : `Xem thêm ${matches.length - DEFAULT_VISIBLE_MATCHES} gợi ý khác (Top ${matches.length})`}
              </button>
            </div>
          )}
          </div>
        )}
        </section>
      )}

      {/* Confirm Match with Verification Note Modal */}
      {confirmTarget && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-extrabold text-[#0d1c2e]">
                Xác minh quyền sở hữu để mở khóa liên hệ
              </h3>
              <button
                type="button"
                onClick={() => setConfirmTarget(null)}
                className="text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                <X size={20} />
              </button>
            </div>
            <p className="text-xs text-[#64748b] leading-relaxed">
              Cung cấp 1–2 đặc điểm bí mật chỉ chủ nhân mới biết (VD: vật bên trong ví, hình nền
              điện thoại, 4 số cuối thẻ) để đối phương kiểm chứng và đồng ý mở khóa SĐT 2 chiều.
            </p>
            <form onSubmit={handleConfirmMatch} className="space-y-4">
              <textarea
                rows={3}
                value={verificationNote}
                onChange={(e) => setVerificationNote(e.target.value)}
                placeholder="VD: Bên trong có thẻ sinh viên Bách Khoa, móc khóa hình mèo..."
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-[#0f766e]"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setConfirmTarget(null)}
                  className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold text-[#475569] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={actionBusyId === confirmTarget.match_id}
                  className="px-5 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold cursor-pointer"
                >
                  Gửi xác nhận khớp
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Report Violation Modal */}
      {reportOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-extrabold text-[#0d1c2e] flex items-center gap-2">
                <AlertTriangle size={18} className="text-[#dc2626]" /> Báo cáo vi phạm bài đăng
              </h3>
              <button
                type="button"
                onClick={() => setReportOpen(false)}
                className="text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                <X size={20} />
              </button>
            </div>
            <form onSubmit={handleSubmitReport} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-[#3e4947] mb-1.5">
                  Lý do báo cáo
                </label>
                <select
                  value={reportReason}
                  onChange={(e) => setReportReason(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm bg-white"
                >
                  {Object.entries(REPORT_REASON_LABELS).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-[#3e4947] mb-1.5">
                  Mô tả chi tiết
                </label>
                <textarea
                  rows={3}
                  value={reportDetails}
                  onChange={(e) => setReportDetails(e.target.value)}
                  placeholder="VD: Ảnh chụp làm lộ rõ số CCCD và ngày sinh..."
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setReportOpen(false)}
                  className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold text-[#475569] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={reportBusy}
                  className="px-5 py-2 rounded-xl bg-[#dc2626] hover:bg-[#b91c1c] text-white text-xs font-bold cursor-pointer"
                >
                  {reportBusy ? 'Đang gửi...' : 'Gửi báo cáo'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default PostDetailPage;
