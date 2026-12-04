import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  CreditCard,
  HandHeart,
  ImagePlus,
  Loader2,
  MapPin,
  SearchAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { createPost, extractApiErrorMessage, extractCardOCR, getCategories } from '../api/client';
import MapPicker from '../components/MapPicker';
import { useAuth } from '../context/useAuth';
import { CARD_TYPE_LABELS } from '../utils/formatters';

const getCurrentDateTimeLocalMax = () => {
  const now = new Date();
  const offsetMs = now.getTimezoneOffset() * 60000;
  return new Date(now.getTime() - offsetMs).toISOString().slice(0, 16);
};

const CreatePostPage = () => {
  const { isAuthenticated, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialType = searchParams.get('type') === 'found' ? 'found' : 'lost';

  const [categories, setCategories] = useState([]);
  const [postType, setPostType] = useState(initialType);
  const [title, setTitle] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [description, setDescription] = useState('');
  const [locationName, setLocationName] = useState('');
  const [eventTime, setEventTime] = useState('');
  const [routePoints, setRoutePoints] = useState([]);
  const [radiusMeters, setRadiusMeters] = useState(300);

  const [files, setFiles] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const locationManualRef = useRef(false);
  const maxEventTime = useMemo(() => getCurrentDateTimeLocalMax(), []);

  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);

  const [ocrLoading, setOcrLoading] = useState(false);
  const [ocrResult, setOcrResult] = useState(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    getCategories()
      .then((data) => {
        if (cancelled) return;
        const list = Array.isArray(data) ? data : [];
        setCategories(list);
        if (list.length > 0) {
          setCategoryId((prev) => prev || list[0].id);
        }
      })
      .catch(() => {
        if (!cancelled) setCategories([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return () => {
      previews.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [previews]);

  const appendImageFiles = (incomingList) => {
    const selected = Array.from(incomingList || []).filter((f) =>
      String(f.type || '').startsWith('image/')
    );
    if (!selected.length) return;
    setFiles((prev) => [...prev, ...selected].slice(0, 5));
    setOcrResult(null);
  };

  const handleSelectFiles = (e) => {
    appendImageFiles(e.target.files);
    e.target.value = '';
  };

  const handleDropFiles = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    appendImageFiles(e.dataTransfer?.files);
  };

  const handleRemoveFile = (idx) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
    if (idx === 0) {
      setOcrResult(null);
    }
  };

  const handleScanCardOCR = async () => {
    if (files.length === 0) return;
    setOcrLoading(true);
    setError('');
    try {
      const res = await extractCardOCR(files[0], { title, description });
      setOcrResult(res);
      if (res.auto_description && !description.trim()) {
        setDescription(res.auto_description);
      }
      if (!title.trim() && res.card_type) {
        const typeLbl = CARD_TYPE_LABELS[res.card_type] || 'Thẻ / Giấy tờ';
        const prefix = postType === 'lost' ? 'Rơi' : 'Nhặt được';
        const namePart = res.holder_name ? ` mang tên ${res.holder_name}` : '';
        setTitle(`${prefix} ${typeLbl}${namePart}`);
      }
    } catch (err) {
      setError(
        extractApiErrorMessage(err, 'Không thể đọc OCR ảnh thẻ. Bạn vẫn có thể nhập thủ công.')
      );
    } finally {
      setOcrLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!isAuthenticated) {
      navigate('/login', { state: { from: '/posts/new' } });
      return;
    }
    if (files.length === 0) {
      setError('Vui lòng tải lên ít nhất 1 ảnh món đồ.');
      return;
    }
    if (!categoryId) {
      setError('Vui lòng chọn danh mục đồ vật.');
      return;
    }

    setSubmitting(true);
    setError('');
    try {
      const formData = new FormData();
      formData.append('post_type', postType);
      formData.append('title', title.trim());
      formData.append('category_id', categoryId);
      if (description.trim()) formData.append('description', description.trim());
      if (locationName.trim()) formData.append('location_name', locationName.trim());
      if (eventTime) formData.append('event_time', new Date(eventTime).toISOString());

      if (routePoints.length > 0) {
        formData.append('latitude', String(routePoints[0].latitude));
        formData.append('longitude', String(routePoints[0].longitude));
        formData.append('radius_meters', String(radiusMeters));
        formData.append('route_points', JSON.stringify(routePoints));
      }
      files.forEach((file) => formData.append('files', file));

      const created = await createPost(formData, { runAsync: true, runMatching: true });
      navigate(`/posts/${created.id}`);
    } catch (err) {
      setError(
        extractApiErrorMessage(err, 'Lỗi khi đăng tin. Vui lòng kiểm tra lại kết nối và thử lại.')
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (authLoading) {
    return (
      <div className="py-24 flex flex-col items-center justify-center gap-3 text-[#64748b]">
        <Loader2 size={28} className="animate-spin text-[#0f766e]" />
        <span className="text-sm font-medium">Đang kiểm tra phiên đăng nhập...</span>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="max-w-lg mx-auto px-4 py-16 text-center">
        <div className="bg-white rounded-3xl border border-slate-200 p-8 shadow-sm space-y-4">
          <div className="w-12 h-12 rounded-2xl bg-[#f0fdfa] text-[#0f766e] flex items-center justify-center mx-auto">
            <ShieldCheck size={24} />
          </div>
          <h2 className="text-xl font-extrabold text-[#0d1c2e]">Đăng nhập để đăng tin mới</h2>
          <p className="text-sm text-[#64748b]">
            Để bảo vệ quyền sở hữu và kích hoạt xác nhận trao trả 2 chiều, vui lòng đăng nhập tài
            khoản TìmLại trước khi đăng tin.
          </p>
          <div className="flex items-center justify-center gap-3 pt-2">
            <Link
              to="/login"
              state={{ from: '/posts/new' }}
              className="px-5 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold"
            >
              Đăng nhập ngay
            </Link>
            <Link
              to="/register"
              state={{ from: '/posts/new' }}
              className="px-5 py-2.5 rounded-xl border border-slate-200 text-sm font-bold text-[#3e4947]"
            >
              Tạo tài khoản
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-5">
      {/* Breadcrumb */}
      <div className="flex items-center justify-between">
        <div>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-bold text-[#64748b] hover:text-[#0f766e] mb-1"
          >
            <ArrowLeft size={14} /> Bảng tin / Đăng tin mới
          </Link>
          <h1 className="text-2xl font-extrabold text-[#0d1c2e]">Đăng tin đồ thất lạc</h1>
        </div>
      </div>

      {error && (
        <div className="px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-sm font-semibold text-[#dc2626]">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Post Info + Images + OCR */}
        <div className="lg:col-span-7 space-y-5">
          {/* Post Type Selection matching Figma 1:474 */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <h2 className="text-sm font-extrabold text-[#0d1c2e] uppercase tracking-wide">
              1. Bạn muốn đăng loại tin nào?
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setPostType('lost')}
                className={`p-4 rounded-2xl border-2 text-left transition-all cursor-pointer ${
                  postType === 'lost'
                    ? 'border-[#dc2626] bg-red-50/60'
                    : 'border-slate-200 hover:border-slate-300 bg-white'
                }`}
              >
                <div className="flex items-center gap-2.5 mb-1">
                  <div
                    className={`w-9 h-9 rounded-xl flex items-center justify-center ${
                      postType === 'lost'
                        ? 'bg-[#dc2626] text-white'
                        : 'bg-slate-100 text-[#64748b]'
                    }`}
                  >
                    <SearchAlert size={18} />
                  </div>
                  <span className="font-extrabold text-sm text-[#0d1c2e]">Tôi bị mất đồ</span>
                </div>
                <p className="text-xs text-[#64748b]">
                  Tìm lại món đồ bạn vừa vô tình đánh rơi (hỗ trợ vẽ lộ trình 2–5 điểm).
                </p>
              </button>

              <button
                type="button"
                onClick={() => {
                  setPostType('found');
                  if (routePoints.length > 1) setRoutePoints([routePoints[0]]);
                }}
                className={`p-4 rounded-2xl border-2 text-left transition-all cursor-pointer ${
                  postType === 'found'
                    ? 'border-[#0f766e] bg-[#f0fdfa]'
                    : 'border-slate-200 hover:border-slate-300 bg-white'
                }`}
              >
                <div className="flex items-center gap-2.5 mb-1">
                  <div
                    className={`w-9 h-9 rounded-xl flex items-center justify-center ${
                      postType === 'found'
                        ? 'bg-[#0f766e] text-white'
                        : 'bg-slate-100 text-[#64748b]'
                    }`}
                  >
                    <HandHeart size={18} />
                  </div>
                  <span className="font-extrabold text-sm text-[#0d1c2e]">Tôi nhặt được đồ</span>
                </div>
                <p className="text-xs text-[#64748b]">
                  Đăng tin hỗ trợ trao trả an toàn cho chủ nhân thực sự.
                </p>
              </button>
            </div>
          </div>

          {/* Core Details */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <h2 className="text-sm font-extrabold text-[#0d1c2e] uppercase tracking-wide">
              2. Thông tin chi tiết món đồ
            </h2>

            <div>
              <label htmlFor="post-title" className="block text-xs font-bold text-[#3e4947] mb-1.5">
                Tiêu đề bài đăng <span className="text-[#dc2626]">*</span>
              </label>
              <input
                id="post-title"
                type="text"
                required
                minLength={3}
                maxLength={255}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="VD: Rơi ví da bò màu nâu bên trong có thẻ sinh viên"
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/20 focus:border-[#0f766e]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="post-category"
                  className="block text-xs font-bold text-[#3e4947] mb-1.5"
                >
                  Danh mục đồ vật <span className="text-[#dc2626]">*</span>
                </label>
                <select
                  id="post-category"
                  required
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm bg-white focus:outline-none focus:border-[#0f766e]"
                >
                  {categories.map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.name_vi || cat.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="post-event-time"
                  className="block text-xs font-bold text-[#3e4947] mb-1.5"
                >
                  Thời gian {postType === 'lost' ? 'ước tính bị mất' : 'nhặt được'}
                </label>
                <div className="relative">
                  <Calendar
                    size={15}
                    className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
                  />
                  <input
                    id="post-event-time"
                    type="datetime-local"
                    max={maxEventTime}
                    value={eventTime}
                    onChange={(e) => setEventTime(e.target.value)}
                    className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-[#0f766e]"
                  />
                </div>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="post-description" className="text-xs font-bold text-[#3e4947]">
                  Mô tả đặc điểm
                </label>
                <span className="text-[11px] text-[#64748b]">{description.length} / 1.000 ký tự</span>
              </div>
              <textarea
                id="post-description"
                rows={4}
                maxLength={1000}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Mô tả màu sắc, thương hiệu, vết trầy xước hoặc tình trạng món đồ..."
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/20 focus:border-[#0f766e]"
              />
              <p className="text-[11px] text-[#64748b] mt-1">
                Gợi ý: Càng nêu rõ chi tiết đặc thù, thuật toán AI gợi ý trùng khớp càng chính xác.
              </p>
            </div>
          </div>

          {/* Image Upload & Card OCR Assistant */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-extrabold text-[#0d1c2e] uppercase tracking-wide">
                  3. Hình ảnh món đồ (1–5 ảnh) <span className="text-[#dc2626]">*</span>
                </h2>
                <p className="text-xs text-[#64748b] mt-0.5">
                  Đã tải lên {files.length}/5 ảnh • PNG, JPG, WEBP
                </p>
              </div>
              {files.length > 0 && (
                <button
                  type="button"
                  onClick={handleScanCardOCR}
                  disabled={ocrLoading}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#eff4ff] hover:bg-[#e6eeff] text-[#0d1c2e] text-xs font-bold transition-colors cursor-pointer"
                >
                  {ocrLoading ? (
                    <Loader2 size={14} className="animate-spin text-[#0f766e]" />
                  ) : (
                    <CreditCard size={14} className="text-[#0f766e]" />
                  )}
                  {ocrLoading ? 'Đang quét OCR...' : 'Quét OCR nếu là thẻ/giấy tờ'}
                </button>
              )}
            </div>

            <label
              onDragOver={(e) => {
                e.preventDefault();
                e.stopPropagation();
                setIsDragging(true);
              }}
              onDragLeave={(e) => {
                e.preventDefault();
                e.stopPropagation();
                setIsDragging(false);
              }}
              onDrop={handleDropFiles}
              className={`flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-6 cursor-pointer transition-colors ${
                isDragging
                  ? 'border-[#0f766e] bg-[#f0fdfa]'
                  : 'border-slate-300 hover:border-[#0f766e] hover:bg-[#f0fdfa]/40'
              }`}
            >
              <ImagePlus size={28} className="text-[#0f766e] mb-2" />
              <span className="text-sm font-bold text-[#0d1c2e]">
                {isDragging ? 'Thả ảnh vào đây để tải lên' : 'Chọn hoặc kéo thả ảnh vào đây'}
              </span>
              <span className="text-xs text-[#64748b] mt-0.5 text-center">
                AI sẽ tự động nhận diện đồ vật, che thông tin thẻ nhạy cảm và gợi ý bài trùng khớp
              </span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                onChange={handleSelectFiles}
                className="hidden"
              />
            </label>

            {previews.length > 0 && (
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-3">
                {previews.map((src, idx) => (
                  <div
                    key={src}
                    className="relative aspect-square rounded-xl overflow-hidden border border-slate-200 group"
                  >
                    <img src={src} alt={`Ảnh xem trước ${idx + 1}`} className="w-full h-full object-cover" />
                    {idx === 0 && (
                      <span className="absolute bottom-1 left-1 px-1.5 py-0.5 rounded bg-[#0f766e] text-white text-[9px] font-bold">
                        ẢNH CHÍNH
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => handleRemoveFile(idx)}
                      aria-label={`Xóa ảnh ${idx + 1}`}
                      className="absolute top-1 right-1 p-1 rounded-lg bg-black/65 text-white opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition-opacity cursor-pointer"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {ocrResult && (
              <div className="p-4 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] space-y-1.5 text-xs">
                <div className="font-bold text-[#0f766e] flex items-center gap-1.5">
                  <Sparkles size={14} /> Kết quả AI OCR thẻ (đã tự động che số nhạy cảm PII):
                </div>
                <div className="text-[#0d1c2e] grid sm:grid-cols-2 gap-1">
                  <span>
                    <strong>Loại thẻ:</strong> {CARD_TYPE_LABELS[ocrResult.card_type] || ocrResult.card_type}
                  </span>
                  {ocrResult.holder_name && (
                    <span>
                      <strong>Chủ thẻ:</strong> {ocrResult.holder_name}
                    </span>
                  )}
                  {ocrResult.card_number_masked && (
                    <span>
                      <strong>Số thẻ (đã che):</strong> {ocrResult.card_number_masked}
                    </span>
                  )}
                  {ocrResult.issuer_org && (
                    <span>
                      <strong>Đơn vị:</strong> {ocrResult.issuer_org}
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Interactive MapPicker & Submit */}
        <div className="lg:col-span-5 space-y-5">
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <h2 className="text-sm font-extrabold text-[#0d1c2e] uppercase tracking-wide flex items-center gap-1.5">
              <MapPin size={16} className="text-[#0f766e]" /> 4. Vị trí / Lộ trình thất lạc
            </h2>

            <div>
              <label htmlFor="post-location" className="block text-xs font-bold text-[#3e4947] mb-1.5">
                Địa chỉ / Khu vực cụ thể
              </label>
              <input
                id="post-location"
                type="text"
                maxLength={255}
                value={locationName}
                onChange={(e) => {
                  const val = e.target.value;
                  setLocationName(val);
                  locationManualRef.current = val.trim().length > 0;
                }}
                placeholder="VD: Cổng Parabol, ĐH Bách Khoa, Hai Bà Trưng, Hà Nội"
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-[#0f766e]"
              />
            </div>

            <MapPicker
              postType={postType}
              routePoints={routePoints}
              radiusMeters={radiusMeters}
              onChangeRoutePoints={setRoutePoints}
              onChangeRadiusMeters={setRadiusMeters}
              onAddressResolved={(addr) => {
                if (!locationManualRef.current) {
                  setLocationName(addr);
                }
              }}
            />
          </div>

          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-start gap-2.5 text-xs text-[#475569] leading-relaxed">
              <ShieldCheck size={18} className="text-[#0f766e] shrink-0 mt-0.5" />
              <span>
                Số điện thoại của bạn luôn <strong>ẩn mặc định</strong>. Hệ thống sẽ tự động phân
                tích ảnh AI, bảo vệ dữ liệu thẻ giấy tờ và gợi ý ghép cặp ngay sau khi đăng.
              </span>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-3.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white font-extrabold text-sm shadow-md transition-colors flex items-center justify-center gap-2 cursor-pointer"
            >
              {submitting ? (
                <>
                  <Loader2 size={17} className="animate-spin" /> Đang tải ảnh lên...
                </>
              ) : (
                <>
                  <Sparkles size={17} /> Đăng tin &amp; Tự động tìm khớp AI
                </>
              )}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};

export default CreatePostPage;
