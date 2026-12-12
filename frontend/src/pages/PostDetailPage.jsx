import React, { useCallback, useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Copy,
  Flag,
  Loader2,
  Lock,
  Mail,
  MapPin,
  Pencil,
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
  extractApiErrorMessage,
  getPostDetail,
  getPostMatches,
  rejectMatch,
  reportPost,
  resolveMatch,
  triggerPostDetection,
  triggerPostMatching,
  updatePostCardOCR,
} from '../api/client';
import Modal from '../components/Modal';
import SafeImage from '../components/SafeImage';
import { useAuth } from '../context/useAuth';
import { copyTextToClipboard } from '../utils/clipboard';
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
  const postId = post?.id;
  const postType = post?.post_type;
  const lat = post?.latitude ?? null;
  const lng = post?.longitude ?? null;
  const radius = Number(post?.radius_meters || 300);
  const routePointsKey = JSON.stringify(Array.isArray(post?.route_points) ? post.route_points : []);

  useEffect(() => {
    if (!mapRef.current || !postId) return undefined;
    let parsedRoute = [];
    try {
      parsedRoute = JSON.parse(routePointsKey);
    } catch {
      parsedRoute = [];
    }
    const pts =
      Array.isArray(parsedRoute) && parsedRoute.length > 0
        ? parsedRoute
        : lat != null && lng != null
          ? [{ order: 1, latitude: lat, longitude: lng }]
          : [];
    if (pts.length === 0) return undefined;

    const map = L.map(mapRef.current, {
      center: [pts[0].latitude, pts[0].longitude],
      zoom: 15,
      scrollWheelZoom: false,
    });
    setupVietnamMapLayers(map);

    const color = postType === 'found' ? '#0f766e' : '#dc2626';
    const latlngs = pts.map((p) => [p.latitude, p.longitude]);

    if (latlngs.length === 1) {
      if (postType === 'lost') {
        L.circle(latlngs[0], {
          radius,
          color,
          fillColor: color,
          fillOpacity: 0.14,
          weight: 2,
        }).addTo(map);
      }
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
  }, [postId, postType, lat, lng, radius, routePointsKey]);

  return <div ref={mapRef} className="w-full h-64 rounded-2xl overflow-hidden border border-slate-200" />;
};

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
  const [loadedKey, setLoadedKey] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [matchingBusy, setMatchingBusy] = useState(false);
  const [retryingAi, setRetryingAi] = useState(false);
  const [pollTimedOut, setPollTimedOut] = useState(false);
  const [copiedKey, setCopiedKey] = useState(null);
  const [error, setError] = useState('');
  const pollAttemptsRef = useRef(0);

  // Confirmation modal/note state
  const [confirmTarget, setConfirmTarget] = useState(null);
  const [verificationNote, setVerificationNote] = useState('');
  const [confirmModalError, setConfirmModalError] = useState('');
  const [actionBusyId, setActionBusyId] = useState(null);
  const [feedback, setFeedback] = useState('');

  // Report modal state
  const [reportOpen, setReportOpen] = useState(false);
  const [reportReason, setReportReason] = useState('pii_exposure');
  const [reportDetails, setReportDetails] = useState('');
  const [reportModalError, setReportModalError] = useState('');
  const [reportBusy, setReportBusy] = useState(false);

  // Inline Card OCR edit state
  const [editingOcrId, setEditingOcrId] = useState(null);
  const [ocrForm, setOcrForm] = useState({
    card_type: 'other_card',
    holder_name: '',
    issuer_org: '',
    birth_or_expiry: '',
    card_number: '',
  });
  const [ocrSaving, setOcrSaving] = useState(false);
  const [ocrEditError, setOcrEditError] = useState('');
  const autoOpenedOcrIdsRef = useRef(new Set());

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
          min_score: isPostLost ? undefined : 0,
          limit: MAX_VISIBLE_MATCHES,
        }).catch(() => ({ items: [] }));
        return matchData.items || [];
      }
      return [];
    },
    [postId, isAuthenticated, user, isAdmin]
  );

  const requestKey = `${postId}|${user?.id || ''}|${isAdmin ? '1' : '0'}|${reloadTick}`;

  useEffect(() => {
    if (authLoading) return undefined;
    let cancelled = false;
    pollAttemptsRef.current = 0;

    getPostDetail(postId)
      .then(async (detailData) => {
        if (cancelled) return;
        setPost(detailData);
        setActiveImage(0);
        setShowAllMatches(false);
        setConfirmTarget(null);
        setVerificationNote('');
        setReportOpen(false);
        setReportDetails('');
        setEditingOcrId(null);
        setOcrEditError('');
        autoOpenedOcrIdsRef.current.clear();
        setPollTimedOut(false);
        setError('');
        const matchItems = await fetchMatchesForPost(detailData);
        if (cancelled) return;
        setMatches(matchItems);
        setLoadedKey(requestKey);
      })
      .catch(() => {
        if (cancelled) return;
        setPost(null);
        setMatches([]);
        setError('Không tìm thấy bài đăng hoặc bài đăng đã bị xóa.');
        setLoadedKey(requestKey);
      });

    return () => {
      cancelled = true;
    };
  }, [postId, authLoading, fetchMatchesForPost, requestKey]);

  const loading = authLoading || loadedKey !== requestKey;
  const reloadDetail = useCallback(() => setReloadTick((t) => t + 1), []);

  const refreshSilently = useCallback(async () => {
    try {
      const detailData = await getPostDetail(postId);
      setPost(detailData);
      const aiStatus = detailData?.ai_processing_status || 'completed';
      if (aiStatus === 'completed') {
        setPollTimedOut(false);
        const matchItems = await fetchMatchesForPost(detailData);
        setMatches(matchItems);
      }
    } catch {
      // Ignore transient background polling errors
    }
  }, [postId, fetchMatchesForPost]);

  const handleCopyPhone = async (matchId, phone) => {
    const ok = await copyTextToClipboard(phone);
    if (ok) {
      setCopiedKey(matchId);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === matchId ? null : prev));
      }, 2000);
    }
  };

  const aiProcessingStatus = post?.ai_processing_status || 'completed';
  const isAiRunning = aiProcessingStatus === 'pending' || aiProcessingStatus === 'processing';

  useEffect(() => {
    if (!isAiRunning) {
      pollAttemptsRef.current = 0;
      return undefined;
    }

    let cancelled = false;
    let timerId = null;

    const scheduleNext = () => {
      timerId = window.setTimeout(async () => {
        if (cancelled) return;
        pollAttemptsRef.current += 1;
        if (pollAttemptsRef.current > 60) {
          setPollTimedOut(true);
          return;
        }
        await refreshSilently();
        if (!cancelled) {
          scheduleNext();
        }
      }, 2500);
    };

    scheduleNext();

    return () => {
      cancelled = true;
      if (timerId !== null) {
        window.clearTimeout(timerId);
      }
    };
  }, [isAiRunning, refreshSilently]);

  const postOwnerFlag = Boolean(
    isAuthenticated && user && post?.user_id && String(user.id) === String(post.user_id)
  );
  const canEditOcrFlag = Boolean(post && (isAdmin || (postOwnerFlag && post.status === 'active')));
  const firstPendingOcr = (Array.isArray(post?.card_ocr_results) ? post.card_ocr_results : []).find(
    (item) => Boolean(item?.id && item?.extracted_metadata?.needs_manual_update)
  );

  const startEditOcr = useCallback((ocr) => {
    if (!ocr?.id) return;
    autoOpenedOcrIdsRef.current.add(ocr.id);
    setEditingOcrId(ocr.id);
    setOcrEditError('');
    setOcrForm({
      card_type: ocr.card_type || 'other_card',
      holder_name: ocr.holder_name || '',
      issuer_org: ocr.issuer_org || '',
      birth_or_expiry: ocr.card_type === 'bank_card' ? '' : ocr.birth_or_expiry || '',
      card_number: '',
    });
  }, []);

  useEffect(() => {
    if (!canEditOcrFlag || !firstPendingOcr?.id || editingOcrId !== null) {
      return;
    }
    if (autoOpenedOcrIdsRef.current.has(firstPendingOcr.id)) {
      return;
    }
    startEditOcr(firstPendingOcr);
  }, [canEditOcrFlag, firstPendingOcr, editingOcrId, startEditOcr]);

  const handleManualPollCheck = async () => {
    pollAttemptsRef.current = 0;
    setPollTimedOut(false);
    await refreshSilently();
  };

  const handleRetryAiPipeline = async () => {
    setRetryingAi(true);
    setFeedback('');
    try {
      await triggerPostDetection(postId, { runAsync: true, forceReprocess: true });
      pollAttemptsRef.current = 0;
      setPost((prev) => (prev ? { ...prev, ai_processing_status: 'pending' } : prev));
      setFeedback('Đã đưa bài đăng vào hàng đợi xử lý AI lại.');
    } catch (err) {
      setFeedback(extractApiErrorMessage(err, 'Không thể khởi động lại phân tích AI.'));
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
        limit: MAX_VISIBLE_MATCHES,
      });
      setMatches(matchData.items || []);
      setFeedback('Đã cập nhật danh sách gợi ý khớp bằng AI.');
    } catch (err) {
      setFeedback(extractApiErrorMessage(err, 'Không thể chạy quét khớp lúc này.'));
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
      reloadDetail();
    } catch (err) {
      setFeedback(extractApiErrorMessage(err, 'Không thể xác nhận yêu cầu nhận đồ.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleConfirmMatch = async (e) => {
    e.preventDefault();
    if (!confirmTarget) return;
    setActionBusyId(confirmTarget.match_id);
    setConfirmModalError('');
    try {
      const res = await confirmMatch(confirmTarget.match_id, verificationNote.trim() || null);
      setConfirmTarget(null);
      setVerificationNote('');
      setConfirmModalError('');
      setFeedback(
        res.contact_unlocked
          ? 'Cả hai bên đã xác nhận khớp! Thông tin liên hệ đã được mở khóa.'
          : 'Đã gửi xác nhận & đặc điểm đối soát. Chờ phía còn lại xác nhận để mở khóa SĐT/Email.'
      );
      reloadDetail();
    } catch (err) {
      setConfirmModalError(extractApiErrorMessage(err, 'Không thể gửi xác nhận khớp.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleReject = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await rejectMatch(matchId);
      setFeedback('Đã từ chối gợi ý ghép cặp này.');
      reloadDetail();
    } catch (err) {
      setFeedback(extractApiErrorMessage(err, 'Không thể từ chối gợi ý.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleResolve = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await resolveMatch(matchId);
      setFeedback('Chúc mừng! Đã hoàn tất bàn giao đồ và đóng cả hai bài đăng sang trạng thái Đã trao trả.');
      reloadDetail();
    } catch (err) {
      setFeedback(extractApiErrorMessage(err, 'Không thể hoàn tất bàn giao.'));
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
    setReportModalError('');
    try {
      await reportPost(postId, { reason: reportReason, details: reportDetails.trim() || null });
      setReportOpen(false);
      setReportDetails('');
      setReportModalError('');
      setFeedback('Đã gửi báo cáo vi phạm cho Quản trị viên kiểm duyệt. Cảm ơn bạn!');
    } catch (err) {
      setReportModalError(extractApiErrorMessage(err, 'Không thể gửi báo cáo vi phạm.'));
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
          to="/feed"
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
  const currentImage = images[activeImage] || images[0] || null;
  const currentImgUrl = currentImage?.original_url || null;
  const hasGeo =
    (post.route_points && post.route_points.length > 0) ||
    (post.latitude != null && post.longitude != null);
  const canConfirmMatch = (item) => {
    if (!isAuthenticated || !user) return false;
    const myId = String(user.id);
    return myId === String(post.user_id) || myId === String(item.candidate_post?.author?.id);
  };
  const canActOnMatch = (item) => {
    if (!isAuthenticated || !user) return false;
    if (isAdmin) return true;
    return canConfirmMatch(item);
  };
  const cardOcrResults = Array.isArray(post.card_ocr_results) ? post.card_ocr_results : [];
  const canEditOcr = canEditOcrFlag;
  const pendingManualOcrResults = cardOcrResults.filter((item) =>
    Boolean(item?.extracted_metadata?.needs_manual_update)
  );

  const cancelEditOcr = () => {
    setEditingOcrId(null);
    setOcrEditError('');
  };

  const handleSaveOcr = async (e, ocr) => {
    e.preventDefault();
    if (!ocr?.id) return;
    const isPendingManual = Boolean(ocr.extracted_metadata?.needs_manual_update);
    const hasIdentityInput = Boolean(
      ocrForm.holder_name.trim() || ocrForm.card_number.trim() || ocr.card_number_masked
    );
    if (isPendingManual && !hasIdentityInput) {
      setOcrEditError(
        'Vui lòng nhập ít nhất Họ tên chủ thẻ hoặc Mã / Số thẻ để hoàn tất cập nhật.'
      );
      return;
    }
    setOcrSaving(true);
    setOcrEditError('');
    try {
      const payload = {
        card_type: ocrForm.card_type,
        holder_name: ocrForm.holder_name,
        issuer_org: ocrForm.issuer_org,
        birth_or_expiry: ocrForm.card_type === 'bank_card' ? null : ocrForm.birth_or_expiry,
      };
      if (ocrForm.card_number.trim()) {
        payload.card_number = ocrForm.card_number.trim();
      }
      const updated = await updatePostCardOCR(postId, ocr.id, payload);
      const nextPost = {
        ...post,
        card_ocr_results: cardOcrResults.map((item) => (item.id === updated.id ? updated : item)),
      };
      setPost(nextPost);
      setEditingOcrId(null);
      setFeedback('Đã cập nhật thông tin giấy tờ / thẻ và làm mới gợi ý AI.');
      const nextMatches = await fetchMatchesForPost(nextPost);
      setMatches(nextMatches);
    } catch (err) {
      setOcrEditError(extractApiErrorMessage(err, 'Không thể cập nhật thông tin thẻ OCR.'));
    } finally {
      setOcrSaving(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Top breadcrumb */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/feed"
          className="inline-flex items-center gap-1.5 text-sm font-bold text-[#3e4947] hover:text-[#0f766e]"
        >
          <ArrowLeft size={16} /> Quay lại Bảng tin
        </Link>
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-[#64748b]">{formatShortCode(post.id)}</span>
          {!isOwner && post.status !== 'closed' && (
            <button
              type="button"
              onClick={() => {
                if (!isAuthenticated) {
                  navigate('/login', { state: { from: `/posts/${postId}` } });
                  return;
                }
                setReportModalError('');
                setReportOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:border-red-300 hover:text-[#dc2626] text-xs font-bold text-[#475569] transition-colors cursor-pointer"
            >
              <Flag size={13} /> Báo cáo vi phạm
            </button>
          )}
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

      {isAiRunning && isOwner && (
        <div
          className={`px-4 py-3.5 rounded-2xl border text-sm flex flex-wrap items-center justify-between gap-3 ${
            pollTimedOut
              ? 'bg-amber-50 border-amber-200 text-amber-900'
              : 'bg-sky-50 border-sky-200 text-sky-900'
          }`}
        >
          <div className="flex items-center gap-2.5">
            {pollTimedOut ? (
              <AlertTriangle size={18} className="text-amber-600 shrink-0" />
            ) : (
              <Loader2 size={18} className="animate-spin text-sky-600 shrink-0" />
            )}
            <div>
              <div className="font-bold">
                {pollTimedOut
                  ? 'AI đang mất thời gian xử lý lâu hơn bình thường.'
                  : aiProcessingStatus === 'pending'
                    ? 'Bài đăng đang trong hàng đợi xử lý AI...'
                    : 'AI Worker đang nhận diện vật thể, trích xuất OCR và tìm gợi ý khớp...'}
              </div>
              <div className={`text-xs ${pollTimedOut ? 'text-amber-800' : 'text-sky-700'}`}>
                {pollTimedOut
                  ? 'Hệ thống đã tạm dừng tự động kiểm tra. Bạn có thể bấm "Kiểm tra ngay" để cập nhật trạng thái.'
                  : 'Kết quả sẽ tự động cập nhật sau vài giây, bạn không cần tải lại trang.'}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={handleManualPollCheck}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border text-xs font-bold cursor-pointer ${
              pollTimedOut
                ? 'border-amber-300 text-amber-900 hover:bg-amber-100'
                : 'border-sky-200 text-sky-800 hover:bg-sky-100'
            }`}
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
                <SafeImage
                  src={currentImgUrl}
                  alt={post.title}
                  className="w-full h-full object-contain bg-slate-900/5"
                />
              ) : (
                <div className="w-full h-full flex flex-col items-center justify-center gap-1.5 px-4 text-center text-slate-400 text-sm">
                  <ShieldCheck size={24} className="text-[#0f766e]/70" />
                  <span>
                    {images.length > 0
                      ? isAiRunning
                        ? 'Ảnh đang được AI kiểm tra & che thông tin bảo mật...'
                        : 'Ảnh đang được giữ kín trong kho riêng tư để bảo vệ thông tin nhạy cảm.'
                      : 'Không có ảnh'}
                  </span>
                </div>
              )}
              <span
                className={`absolute top-3 left-3 px-3 py-1 rounded-full text-xs font-extrabold uppercase text-white shadow ${
                  isLost ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                }`}
              >
                {isLost ? 'Báo mất' : 'Nhặt được'}
              </span>
              {currentImage?.is_blurred && (
                <span className="absolute top-3 right-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#0d1c2e]/75 text-white backdrop-blur-sm shadow">
                  <ShieldCheck size={13} className="text-[#5eead4]" />
                  Đã làm mờ mã bảo mật
                </span>
              )}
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
                    {img.original_url ? (
                      <SafeImage
                        src={img.original_url}
                        alt=""
                        className="w-full h-full object-cover"
                        fallbackText=""
                        iconSize={14}
                      />
                    ) : (
                      <div className="w-full h-full bg-slate-100 flex items-center justify-center text-slate-400">
                        <ShieldCheck size={16} />
                      </div>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Card OCR Summary: Only owner & admin see extracted fields; others see privacy protection notice */}
          {cardOcrResults.length > 0 ? (
            <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-extrabold text-[#0d1c2e] flex items-center gap-2">
                  <ShieldCheck size={18} className="text-[#0f766e]" />
                  Thông tin giấy tờ / thẻ đã trích xuất (AI OCR)
                </h2>
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[11px] font-bold text-[#0f766e]">
                  <Lock size={11} /> Chỉ chủ bài đăng &amp; Admin thấy
                </span>
              </div>
              {pendingManualOcrResults.length > 0 && (
                <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <AlertTriangle size={16} className="shrink-0 mt-0.5 text-amber-600" />
                    <div className="space-y-0.5">
                      <div className="font-extrabold text-amber-950">
                        Ảnh thẻ hơi mờ — AI chưa đọc đủ thông tin OCR
                      </div>
                      <p className="font-medium text-amber-800 leading-relaxed">
                        {pendingManualOcrResults[0]?.extracted_metadata?.quality_message ||
                          'Vui lòng bổ sung Họ tên chủ thẻ hoặc Mã / Số thẻ để hệ thống đối chiếu & tìm kiếm chính xác hơn.'}
                      </p>
                    </div>
                  </div>
                  {canEditOcr &&
                    pendingManualOcrResults[0]?.id &&
                    editingOcrId !== pendingManualOcrResults[0].id && (
                      <button
                        type="button"
                        onClick={() => startEditOcr(pendingManualOcrResults[0])}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold shrink-0 cursor-pointer"
                      >
                        <Pencil size={12} /> Bổ sung thông tin OCR ngay
                      </button>
                    )}
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {cardOcrResults.map((ocr, idx) => {
                  const isEditingThis = Boolean(ocr.id && editingOcrId === ocr.id);
                  const isManuallyEdited = Boolean(ocr.extracted_metadata?.manually_edited);
                  const needsManualUpdate = Boolean(ocr.extracted_metadata?.needs_manual_update);

                  if (isEditingThis) {
                    return (
                      <form
                        key={ocr.id || idx}
                        onSubmit={(e) => handleSaveOcr(e, ocr)}
                        className="sm:col-span-2 p-4 rounded-2xl bg-[#f0fdfa]/60 border border-[#99f6e4] space-y-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-extrabold text-[#0f766e]">
                            Chỉnh sửa thông tin thẻ / giấy tờ
                          </span>
                          <button
                            type="button"
                            onClick={cancelEditOcr}
                            disabled={ocrSaving}
                            className="text-[#64748b] hover:text-[#0d1c2e] cursor-pointer"
                            aria-label="Đóng chỉnh sửa"
                          >
                            <X size={15} />
                          </button>
                        </div>

                        {ocrEditError && (
                          <div className="px-3 py-2 rounded-xl bg-red-50 border border-red-200 text-red-700 font-semibold">
                            {ocrEditError}
                          </div>
                        )}

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <label className="block space-y-1">
                            <span className="font-bold text-[#334155]">Loại giấy tờ / thẻ</span>
                            <select
                              value={ocrForm.card_type}
                              onChange={(e) =>
                                setOcrForm((prev) => ({
                                  ...prev,
                                  card_type: e.target.value,
                                  birth_or_expiry:
                                    e.target.value === 'bank_card' ? '' : prev.birth_or_expiry,
                                }))
                              }
                              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-[#0d1c2e] font-semibold focus:outline-none focus:border-[#0f766e]"
                            >
                              {Object.entries(CARD_TYPE_LABELS).map(([val, label]) => (
                                <option key={val} value={val}>
                                  {label}
                                </option>
                              ))}
                            </select>
                          </label>

                          <label className="block space-y-1">
                            <span className="font-bold text-[#334155]">Chủ thẻ (Họ và tên)</span>
                            <input
                              type="text"
                              value={ocrForm.holder_name}
                              onChange={(e) =>
                                setOcrForm((prev) => ({ ...prev, holder_name: e.target.value }))
                              }
                              placeholder="VD: NGUYỄN VĂN AN"
                              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-[#0d1c2e] font-semibold focus:outline-none focus:border-[#0f766e]"
                            />
                          </label>

                          <label className="block space-y-1">
                            <span className="font-bold text-[#334155]">
                              Đơn vị cấp (Trường / Ngân hàng)
                            </span>
                            <input
                              type="text"
                              value={ocrForm.issuer_org}
                              onChange={(e) =>
                                setOcrForm((prev) => ({ ...prev, issuer_org: e.target.value }))
                              }
                              placeholder="VD: Trường Đại học Văn Lang"
                              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-[#0d1c2e] font-semibold focus:outline-none focus:border-[#0f766e]"
                            />
                          </label>

                          {ocrForm.card_type !== 'bank_card' && (
                            <label className="block space-y-1">
                              <span className="font-bold text-[#334155]">Ngày sinh</span>
                              <input
                                type="text"
                                value={ocrForm.birth_or_expiry}
                                onChange={(e) =>
                                  setOcrForm((prev) => ({
                                    ...prev,
                                    birth_or_expiry: e.target.value,
                                  }))
                                }
                                placeholder="VD: 02/09/1997"
                                className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 text-[#0d1c2e] font-semibold focus:outline-none focus:border-[#0f766e]"
                              />
                            </label>
                          )}

                          <label className="block space-y-1 sm:col-span-2">
                            <span className="font-bold text-[#334155]">
                              Cập nhật Mã / Số thẻ mới{' '}
                              <span className="font-normal text-[#64748b]">
                                (để trống nếu giữ nguyên{' '}
                                {ocr.card_number_masked ? `«${ocr.card_number_masked}»` : 'giá trị cũ'}
                                ; số CCCD/thẻ ngân hàng sẽ tự động che mờ &amp; mã hóa)
                              </span>
                            </span>
                            <input
                              type="text"
                              value={ocrForm.card_number}
                              onChange={(e) =>
                                setOcrForm((prev) => ({ ...prev, card_number: e.target.value }))
                              }
                              placeholder="Nhập lại nếu AI đọc sai số thẻ / MSSV..."
                              className="w-full px-3 py-2 rounded-xl bg-white border border-slate-200 font-mono text-[#0d1c2e] font-semibold focus:outline-none focus:border-[#0f766e]"
                            />
                          </label>
                        </div>

                        <div className="flex items-center justify-end gap-2 pt-1">
                          <button
                            type="button"
                            onClick={cancelEditOcr}
                            disabled={ocrSaving}
                            className="px-3.5 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-[#475569] font-bold cursor-pointer"
                          >
                            Hủy
                          </button>
                          <button
                            type="submit"
                            disabled={ocrSaving}
                            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-[#0f766e] hover:bg-[#115e59] text-white font-bold disabled:opacity-60 cursor-pointer"
                          >
                            {ocrSaving && <Loader2 size={13} className="animate-spin" />}
                            Lưu thay đổi
                          </button>
                        </div>
                      </form>
                    );
                  }

                  return (
                    <div
                      key={ocr.id || idx}
                      className={`p-4 rounded-2xl border space-y-1.5 text-xs ${
                        needsManualUpdate
                          ? 'bg-amber-50/40 border-amber-300'
                          : 'bg-slate-50 border-slate-200'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-extrabold text-[#0f766e]">
                            {CARD_TYPE_LABELS[ocr.card_type] || ocr.card_type || 'Thẻ / Giấy tờ'}
                          </span>
                          {needsManualUpdate && (
                            <span className="px-2 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-[10px] font-bold text-amber-900">
                              Cần bổ sung thông tin
                            </span>
                          )}
                          {isManuallyEdited && !needsManualUpdate && (
                            <span className="px-2 py-0.5 rounded-full bg-teal-50 border border-teal-200 text-[10px] font-bold text-[#0f766e]">
                              Đã chỉnh sửa
                            </span>
                          )}
                        </div>
                        {canEditOcr && ocr.id && (
                          <button
                            type="button"
                            onClick={() => startEditOcr(ocr)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:border-[#0f766e] hover:text-[#0f766e] text-[11px] font-bold text-[#475569] transition-colors cursor-pointer"
                          >
                            <Pencil size={11} />{' '}
                            {needsManualUpdate ? 'Bổ sung thông tin' : 'Chỉnh sửa'}
                          </button>
                        )}
                      </div>
                      {needsManualUpdate &&
                        !ocr.holder_name &&
                        !ocr.card_number_masked &&
                        !ocr.issuer_org && (
                          <p className="text-amber-800 font-medium">
                            AI chưa đọc được chữ rõ nét từ ảnh thẻ. Vui lòng bấm bổ sung để nhập
                            thông tin.
                          </p>
                        )}
                      {ocr.holder_name && (
                        <div className="text-[#0d1c2e]">
                          <span className="text-[#64748b] font-semibold">Chủ thẻ: </span>
                          <span className="font-bold">{ocr.holder_name}</span>
                        </div>
                      )}
                      {ocr.card_number_masked && (
                        <div className="text-[#0d1c2e]">
                          <span className="text-[#64748b] font-semibold">Mã / Số thẻ: </span>
                          <span className="font-mono font-bold">{ocr.card_number_masked}</span>
                        </div>
                      )}
                      {ocr.issuer_org && (
                        <div className="text-[#0d1c2e]">
                          <span className="text-[#64748b] font-semibold">Đơn vị cấp: </span>
                          <span className="font-semibold">{ocr.issuer_org}</span>
                        </div>
                      )}
                      {ocr.birth_or_expiry && ocr.card_type !== 'bank_card' && (
                        <div className="text-[#0d1c2e]">
                          <span className="text-[#64748b] font-semibold">Ngày sinh: </span>
                          <span className="font-semibold">{ocr.birth_or_expiry}</span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            post.has_card_ocr && (
              <div className="bg-white rounded-3xl border border-slate-200 px-6 py-4 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-[#0d1c2e] font-semibold">
                  <ShieldCheck size={17} className="text-[#0f766e] shrink-0" />
                  <span>
                    Thông tin giấy tờ / thẻ (AI OCR) đang được bảo mật — chỉ chủ bài đăng mới xem
                    được để chống mạo nhận.
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[11px] font-bold text-[#0f766e]">
                  <Lock size={11} /> Đã ẩn dữ liệu định danh
                </span>
              </div>
            )
          )}

          {/* Interactive Route Map */}
          {hasGeo && (
            <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-extrabold text-[#0d1c2e] flex items-center gap-2">
                  <Route size={18} className="text-[#0f766e]" />
                  Vị trí &amp; Lộ trình ({post.route_points?.length || 1} điểm
                  {isLost ? ` • Bán kính ${Math.round(post.radius_meters || 300)}m` : ''})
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

              <div className="pt-3 border-t border-slate-100">
                <div className="text-[11px] font-bold uppercase text-[#64748b] mb-1">
                  Mô tả chi tiết đồ vật
                </div>
                <p className="text-sm text-[#3e4947] leading-relaxed whitespace-pre-line">
                  {post.description || 'Người đăng không nhập thêm mô tả chi tiết.'}
                </p>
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
                    <Link to="/my-posts?tab=matches" className="font-bold text-[#0f766e] underline">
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
                ? 'Greedy Bipartite kết hợp ảnh (45%), danh mục (25%), địa điểm (20%) và thời gian (10%), có điều chỉnh theo cổng ngữ nghĩa và Card OCR.'
                : 'Chỉ hiển thị khi chủ đồ đã bấm xác minh đúng món đồ này kèm đặc điểm bí mật để bạn đối chiếu và mở khóa liên hệ.'}
            </p>
          </div>
          {canViewAiMatches && post.status === 'active' && (
            <button
              type="button"
              onClick={handleRunMatching}
              disabled={matchingBusy || isAiRunning}
              title={isAiRunning ? 'Đang chờ AI xử lý ảnh xong...' : undefined}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#f0fdfa] hover:bg-[#ccfbf1] disabled:opacity-50 disabled:cursor-not-allowed border border-[#99f6e4] text-[#0f766e] text-xs font-bold transition-colors cursor-pointer"
            >
              <RefreshCw size={14} className={matchingBusy || isAiRunning ? 'animate-spin' : ''} />
              {isAiRunning
                ? 'AI đang phân tích...'
                : matchingBusy
                  ? 'Đang quét AI...'
                  : 'Quét lại gợi ý khớp'}
            </button>
          )}
        </div>

        {matches.length === 0 ? (
          <div className="p-8 rounded-2xl bg-slate-50 border border-dashed border-slate-200 text-center text-sm text-[#64748b]">
            {canViewAiMatches ? (
              <>
                Chưa có gợi ý đạt ngưỡng hiển thị. Bấm{' '}
                <strong>“Quét lại gợi ý khớp”</strong> khi có thêm bài đăng mới.
              </>
            ) : (
              <>
                Chưa có chủ đồ nào gửi yêu cầu xác minh nhận món đồ này. Khi có người mất gửi đặc
                điểm đối soát, yêu cầu sẽ xuất hiện tại đây và ở tab{' '}
                <Link to="/my-posts?tab=matches" className="font-bold text-[#0f766e] underline">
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
                        <SafeImage
                          src={cp.primary_image_url}
                          alt={cp.title}
                          className="w-full h-full object-cover"
                          fallbackText="Không ảnh"
                          iconSize={14}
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
                            onClick={() =>
                              handleCopyPhone(item.match_id, item.counterpart_contact.phone)
                            }
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-emerald-300 font-bold cursor-pointer"
                          >
                            <Phone size={12} /> {item.counterpart_contact.phone}{' '}
                            {copiedKey === item.match_id ? (
                              <span className="text-emerald-700">✓ Đã sao chép</span>
                            ) : (
                              <Copy size={11} />
                            )}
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
                    ) : post.status !== 'active' || cp.status !== 'active' ? (
                      <div className="pt-2 border-t border-slate-100 flex items-center gap-1.5 text-xs font-semibold text-[#64748b]">
                        <Lock size={13} className="shrink-0" />
                        Một trong hai bài đăng không còn hoạt động nên không thể tiếp tục xác nhận.
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                        {!isConfirmed ? (
                          myAlreadyConfirmed ? (
                            <span className="flex-1 py-2 px-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs font-bold text-center">
                              Bạn đã xác nhận • Đang chờ đối phương xác nhận
                            </span>
                          ) : canConfirmMatch(item) ? (
                            <button
                              type="button"
                              disabled={actionBusyId === item.match_id}
                              onClick={() => {
                                if (canViewFoundClaims) {
                                  handleDirectApproveClaim(item.match_id);
                                } else {
                                  setConfirmModalError('');
                                  setConfirmTarget(item);
                                }
                              }}
                              className="flex-1 py-2 px-3 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer"
                            >
                              <CheckCircle2 size={14} />{' '}
                              {canViewFoundClaims
                                ? 'Xác nhận đúng chủ — Mở khóa liên hệ'
                                : 'Đây là đồ của tôi — Gửi xác minh'}
                            </button>
                          ) : (
                            <span className="flex-1 py-2 px-3 rounded-xl bg-slate-100 text-slate-600 text-xs font-semibold text-center">
                              Chờ chủ bài xác nhận 2 chiều
                            </span>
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
      <Modal
        open={Boolean(confirmTarget)}
        onClose={() => {
          setConfirmTarget(null);
          setConfirmModalError('');
        }}
        title="Xác minh quyền sở hữu để mở khóa liên hệ"
      >
        <p className="text-xs text-[#64748b] leading-relaxed">
          Cung cấp 1–2 đặc điểm bí mật chỉ chủ nhân mới biết (VD: vật bên trong ví, hình nền điện
          thoại, 4 số cuối thẻ) để đối phương kiểm chứng và đồng ý mở khóa SĐT 2 chiều.
        </p>
        {confirmModalError && (
          <div className="px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
            {confirmModalError}
          </div>
        )}
        <form onSubmit={handleConfirmMatch} className="space-y-4">
          <textarea
            rows={3}
            maxLength={1000}
            value={verificationNote}
            onChange={(e) => setVerificationNote(e.target.value)}
            placeholder="VD: Bên trong có thẻ sinh viên Bách Khoa, móc khóa hình mèo..."
            className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-[#0f766e]"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setConfirmTarget(null);
                setConfirmModalError('');
              }}
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold text-[#475569] cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={actionBusyId === confirmTarget?.match_id}
              className="px-5 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white text-xs font-bold cursor-pointer"
            >
              Gửi xác nhận khớp
            </button>
          </div>
        </form>
      </Modal>

      {/* Report Violation Modal */}
      <Modal
        open={reportOpen}
        onClose={() => {
          setReportOpen(false);
          setReportModalError('');
        }}
        title="Báo cáo vi phạm bài đăng"
        titleIcon={<AlertTriangle size={18} className="text-[#dc2626]" />}
      >
        {reportModalError && (
          <div className="px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
            {reportModalError}
          </div>
        )}
        <form onSubmit={handleSubmitReport} className="space-y-4">
          <div>
            <label className="block text-xs font-bold text-[#3e4947] mb-1.5">Lý do báo cáo</label>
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
            <label className="block text-xs font-bold text-[#3e4947] mb-1.5">Mô tả chi tiết</label>
            <textarea
              rows={3}
              maxLength={1000}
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
              className="px-5 py-2 rounded-xl bg-[#dc2626] hover:bg-[#b91c1c] disabled:opacity-60 text-white text-xs font-bold cursor-pointer"
            >
              {reportBusy ? 'Đang gửi...' : 'Gửi báo cáo'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

export default PostDetailPage;
